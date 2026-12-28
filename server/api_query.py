#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
server/api_query.py  ——  M2（y-huang-88）查询 / 聚合 / 接口封装层

定位（详见 docs/接口契约.md v1.1）
--------------------------------
本文件是 M2 的「接口层 / 应用服务层」，由 M3 的 web/server.py（HTTP 路由层）调用：

    from api_query import dispatch          # 或 handle_api（同一函数）
    status, payload = dispatch(method, path, query, body)

- 本文件 **不监听端口、不服务静态文件**（那是 web/server.py 的活）。
- 本文件负责：
    1) /api/* 的分发与参数校验（6 个契约接口：get_char / enhance / settle / discard / class_stats / logs）
    2) F2 arrayFilters 定位更新、F5 单文档原子结算、F6 version 乐观锁、
       discard 删除（$pull + 重算 stats + version 乐观锁）
    3) 严格按契约组装 {"ok": true, "data": ...} 或 {"ok": false, "code": "...", "msg": "..."}，
       且 HTTP 状态码正确（404/409/400/500）
- 单件战力/属性口径与 docs/数据模型.md §3、db/settle_core.py 完全一致：
    item_power   = round(base_power   * (1 + 0.12*enhance)) + Σ(value * 权重)
    stats.power  = Σ item_power
    stats.attack = Σ round(base_attack  * (1 + 0.12*enhance))
    stats.defense= Σ round(base_defense * (1 + 0.12*enhance))
    权重：crit 1500 · haste 1200 · int/str/agi 6 · atk/def 8 · hp 0.5
    （durability 不进战力公式，改耐久不改战力）

运行模式
--------
    python server/api_query.py            # 自检：连真实 MongoDB，打印 6 个接口的返回摘要
    MOCK=1 python server/api_query.py     # 不连库：返回契约 v1.1 的示例 JSON，供 M3 前端并行开发

依赖：Python 3 标准库 + 官方 pymongo（不用 Flask / FastAPI / motor / faker）。
连接：默认 mongodb://127.0.0.1:27017，库 game。永远不写 localhost（本机会先试 IPv6）。
"""

import copy
import json
import os
import random
import re
import sys
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

# pymongo 延迟导入：MOCK=1 时允许机器上没装 pymongo
try:
    from pymongo import MongoClient, ReturnDocument
    from pymongo.errors import PyMongoError
except ImportError:  # pragma: no cover
    MongoClient = None
    ReturnDocument = None

    class PyMongoError(Exception):
        pass


# ---------------------------------------------------------------------------
# 配置（与 docs/接口契约.md v1.1、docs/数据模型.md、db/settle_core.py 对齐）
# ---------------------------------------------------------------------------
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
DB_NAME = os.environ.get("MONGO_DB", "game")
MOCK = os.environ.get("MOCK", "0") == "1"

TZ_CN = timezone(timedelta(hours=8))
MAX_INVENTORY = 24           # 背包格上限（内嵌「有界」的边界）
ENHANCE_STEP = 0.12          # 每级强化 +12% 基础属性
AFFIX_WEIGHT = {
    "crit": 1500, "haste": 1200,
    "int": 6, "str": 6, "agi": 6,
    "atk": 8, "def": 8, "hp": 0.5,
}
PCT_KEYS = {"crit", "haste"}  # 百分比类词条：value 是小数（保留 2 位）
DEFAULT_PRICE = 3000          # 兜底价（正常每条模板都有 price）

# 契约错误码 → HTTP 状态码（docs/接口契约.md §三）
ERROR_STATUS = {
    "BAD_PARAM": 400,
    "CHAR_NOT_FOUND": 404,
    "ITEM_NOT_FOUND": 404,
    "NOT_FOUND": 404,
    "INVENTORY_FULL": 409,
    "VERSION_CONFLICT": 409,
    "GOLD_NOT_ENOUGH": 409,
    "INTERNAL": 500,
}


class ApiError(Exception):
    """业务/参数错误：由 dispatch 统一转成 (status, {"ok": false, ...})。"""

    def __init__(self, code, msg, status=None):
        super().__init__(msg)
        self.code = code
        self.msg = msg
        self.status = status if status is not None else ERROR_STATUS.get(code, 500)


# ---------------------------------------------------------------------------
# 数据库与模板内存缓存
# ---------------------------------------------------------------------------
_client = None
_client_lock = threading.Lock()
_tpl_cache = None
_tpl_lock = threading.Lock()


def _get_db():
    """返回 game 库句柄（进程内单例）。"""
    global _client
    if MOCK:
        raise RuntimeError("MOCK 模式下不应访问数据库")
    if MongoClient is None:
        raise RuntimeError("未安装 pymongo：请 pip install pymongo，或设置 MOCK=1")
    with _client_lock:
        if _client is None:
            _client = MongoClient(
                MONGO_URI,
                serverSelectionTimeoutMS=3000,
                tz_aware=True,           # 读出的 datetime 带 UTC 时区，输出统一转 +08:00
            )
    return _client[DB_NAME]


def _load_templates(force=False):
    """
    启动时把 50 条模板读进内存字典 {template_id: template_doc}。
    契约 §二.1：inventory[].name 由接口层回填，不做每条 $lookup。
    """
    global _tpl_cache
    if MOCK:
        return MOCK_TEMPLATES
    if _tpl_cache is None or force:
        with _tpl_lock:
            if _tpl_cache is None or force:
                _tpl_cache = {
                    d["template_id"]: d
                    for d in _get_db()["item_templates"].find({}, {"_id": 0})
                }
    return _tpl_cache


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------
def _now():
    return datetime.now(timezone.utc)


def _now_iso():
    """与库内 updated_at 同类型：ISO 8601 +08:00 字符串（gen_chars.py 写入的就是字符串）。"""
    return _now().astimezone(TZ_CN).isoformat(timespec="seconds")


def _iso(value):
    """datetime → ISO 8601 +08:00；已经是字符串则原样返回。"""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(TZ_CN).isoformat(timespec="seconds")
    return value


def _ok(data):
    return 200, {"ok": True, "data": data}


def _require_str(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ApiError("BAD_PARAM", "%s 必填且必须是非空字符串" % field)
    return value.strip()


def _require_int(value, field, minimum=None, maximum=None):
    # 注意：bool 是 int 的子类，要单独排除
    if isinstance(value, bool) or not isinstance(value, int):
        raise ApiError("BAD_PARAM", "%s 必须是整数" % field)
    if minimum is not None and value < minimum:
        raise ApiError("BAD_PARAM", "%s 不能小于 %d" % (field, minimum))
    if maximum is not None and value > maximum:
        raise ApiError("BAD_PARAM", "%s 不能大于 %d" % (field, maximum))
    return value


# ---------------------------------------------------------------------------
# 派生属性计算（与 db/settle_core.py、docs/数据模型.md §3 同一口径）
# ---------------------------------------------------------------------------
def _item_power(tpl, enhance, affixes=None):
    """
    单件装备战力 = round(base_power × (1 + 0.12 × enhance)) + Σ(value × 权重)
    与 db/F3_power.py 的聚合管道、db/settle_core.py 的 item_power 严格一致；
    模板缺失时按 0 计。耐久 durability 不进公式。
    """
    if not tpl:
        return 0
    p = round(float(tpl.get("base_power", 0)) * (1 + ENHANCE_STEP * int(enhance)))
    for a in affixes or []:
        p += float(a.get("value", 0)) * AFFIX_WEIGHT.get(a.get("key"), 0)
    return int(round(p))


def _item_attack(tpl, enhance):
    if not tpl:
        return 0
    return int(round(float(tpl.get("base_attack", 0)) * (1 + ENHANCE_STEP * int(enhance))))


def _item_defense(tpl, enhance):
    if not tpl:
        return 0
    return int(round(float(tpl.get("base_defense", 0)) * (1 + ENHANCE_STEP * int(enhance))))


def _stats_from_inventory(templates, inventory):
    """
    stats = 整套装备的派生值：
        power   = Σ item_power
        attack  = Σ round(base_attack  × (1 + 0.12 × enhance))
        defense = Σ round(base_defense × (1 + 0.12 × enhance))
    新增/删除装备后统一用它重算，避免"件数变了但 stats 没跟着变"。
    """
    power = attack = defense = 0
    for it in inventory or []:
        tpl = templates.get(it.get("template_id"))
        if not tpl:
            continue
        enh = int(it.get("enhance", 0))
        power += _item_power(tpl, enh, it.get("affixes") or [])
        attack += _item_attack(tpl, enh)
        defense += _item_defense(tpl, enh)
    return {"attack": attack, "defense": defense, "power": power}


def _roll_affix_value(rng, key):
    """新词条数值（与 db/settle_core.py roll_affixes、gen_chars.py make_affixes 同区间）。"""
    if key in PCT_KEYS:
        if key == "crit":
            return round(rng.uniform(0.03, 0.15), 2)
        return round(rng.uniform(0.02, 0.10), 2)
    if key == "hp":
        return rng.randint(50, 300)
    return rng.randint(8, 40)


def _roll_affixes(rng, tpl):
    """随机 0..max_affix 条词条，从模板 affix_pool（字符串数组）抽 key。"""
    pool = tpl.get("affix_pool") or []
    max_affix = int(tpl.get("max_affix", 3))
    n = rng.randint(0, len(pool)) if max_affix > 0 else 0
    n = min(n, max_affix, len(pool))
    keys = rng.sample(pool, n)
    return [{"key": k, "value": _roll_affix_value(rng, k)} for k in keys]


def _new_instance_id(db, rng):
    """it_xxxxx 全局唯一（与 db/settle_core.py 的 _new_iid 同一规则）。"""
    for _ in range(1000):
        iid = "it_%05d" % rng.randint(10000, 99999)
        if db["characters"].find_one({"inventory.instance_id": iid}, {"_id": 1}) is None:
            return iid
    raise ApiError("INTERNAL", "instance_id 分配失败")


def _make_instance(db, tpl, rng):
    """按模板生成一件新装备实例：enhance 0、durability 100、affixes = []（裸装，不带词条）。

    口径定稿（2026-12-20，D-1）：结算产出的新装备**不滚词条**，这样 MOCK（丙）、
    真库（本文件）、契约 v1.1 示例（7308 + 386 = 7694）三处逐位一致、演示数字可复现。
    词条多态（0–3 条不定）由已有 5817 件装备数据体现（F4），不靠每次结算随机。
    """
    return {
        "instance_id": _new_instance_id(db, rng),
        "template_id": tpl["template_id"],
        "enhance": 0,
        "durability": 100,
        "slot": tpl.get("slot", "misc"),
        "affixes": [],
    }


def _append_log(name, action, detail):
    """写一条战斗日志；日志失败不影响主流程（best-effort）。字段：ts(BSON Date)/player/action/detail。"""
    if MOCK:
        return
    try:
        _get_db()["battle_logs"].insert_one({
            "player": name,          # 契约 v1.1：日志字段是 player（不是 name）
            "ts": _now(),
            "action": action,
            "detail": detail,
        })
    except Exception as exc:  # noqa: BLE001 —— 日志不是主链路
        sys.stderr.write("[api_query] append_log failed: %r\n" % (exc,))


# ---------------------------------------------------------------------------
# F1  GET /api/char/<name>  —— 一次读全角色面板
# ---------------------------------------------------------------------------
def list_characters():
    if MOCK:
        return _ok([{key: MOCK_CHAR[key] for key in ("name", "class", "level")}])

    rows = _get_db()["characters"].find(
        {}, {"_id": 0, "name": 1, "class": 1, "level": 1}
    ).sort("name", 1)
    return _ok(list(rows))


def get_char(name):
    if MOCK:
        return _ok(copy.deepcopy(MOCK_CHAR))

    doc = _get_db()["characters"].find_one({"name": name}, {"_id": 0})
    if not doc:
        raise ApiError("CHAR_NOT_FOUND", "角色不存在：%s" % name)

    # 接口层回填 inventory[].name：引用 + 应用层缓存，不牺牲一次读性能
    templates = _load_templates()
    inventory = []
    for raw in doc.get("inventory", []):
        item = dict(raw)
        tpl = templates.get(item.get("template_id"))
        item["name"] = tpl.get("name", "") if tpl else ""
        inventory.append(item)
    doc["inventory"] = inventory
    doc["updated_at"] = _iso(doc.get("updated_at"))
    return _ok(doc)


# ---------------------------------------------------------------------------
# F2  POST /api/char/<name>/enhance  —— arrayFilters 按元素条件定位更新
# ---------------------------------------------------------------------------
def enhance_char(name, body):
    body = body or {}
    instance_id = _require_str(body.get("instance_id"), "instance_id")
    delta = _require_int(body.get("delta"), "delta", -10, 10)
    if delta == 0:
        raise ApiError("BAD_PARAM", "delta 不能为 0")

    if MOCK:
        return _ok(copy.deepcopy(MOCK_ENHANCE_RESULT))

    db = _get_db()
    char = db["characters"].find_one(
        {"name": name},
        {"_id": 0, "inventory": 1, "stats.power": 1, "version": 1},
    )
    if not char:
        raise ApiError("CHAR_NOT_FOUND", "角色不存在：%s" % name)

    target = next(
        (it for it in char.get("inventory", []) if it.get("instance_id") == instance_id),
        None,
    )
    if target is None:
        raise ApiError("ITEM_NOT_FOUND", "背包里没有该装备实例：%s" % instance_id)

    templates = _load_templates()
    tpl = templates.get(target.get("template_id"))
    if tpl is None:
        raise ApiError("ITEM_NOT_FOUND", "装备模板不存在：%s" % target.get("template_id"))

    enhance = int(target.get("enhance", 0))
    old_dur = int(target.get("durability", 0))
    new_dur = max(0, min(100, old_dur + delta))
    now_iso = _now_iso()

    # ★ 头号卖点：按数组元素自己的条件定位（arrayFilters + $[e]），
    #   不是 $set:{"inventory.2.durability": ...} 那种按下标硬指。
    #   契约 v1.1：delta 只作用于 durability → 战力不变，但 version 仍要 +1。
    doc = db["characters"].find_one_and_update(
        {"name": name, "inventory.instance_id": instance_id},
        {
            "$set": {
                "inventory.$[e].durability": new_dur,
                "updated_at": now_iso,
            },
            "$inc": {"version": 1},
        },
        array_filters=[{"e.instance_id": instance_id}],
        projection={"_id": 0, "stats.power": 1, "version": 1},
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        # 极小概率：定位后、更新前角色被删
        raise ApiError("CHAR_NOT_FOUND", "角色不存在：%s" % name)

    _append_log(
        name,
        "enhance",
        "%s 耐久 %d → %d" % (tpl.get("name", "装备"), old_dur, new_dur),
    )
    return _ok({
        "instance_id": instance_id,
        "enhance": enhance,
        "durability": new_dur,
        "power": int(doc.get("stats", {}).get("power", 0)),
        "version": int(doc.get("version", 0)),
    })


# ---------------------------------------------------------------------------
# F5 + F6  POST /api/char/<name>/settle  —— 单文档原子结算 + version 乐观锁
# ---------------------------------------------------------------------------
def settle_char(name, body):
    body = body or {}
    # 契约：这里的 instance_id 字段传的是「模板 id」（结算产出新装备）
    template_id = _require_str(body.get("instance_id"), "instance_id")
    version = _require_int(body.get("version"), "version", 0)

    if MOCK:
        return _ok(copy.deepcopy(MOCK_SETTLE_RESULT))

    db = _get_db()
    templates = _load_templates()
    tpl = templates.get(template_id)
    if tpl is None:
        tpl = db["item_templates"].find_one({"template_id": template_id}, {"_id": 0})
    if tpl is None:
        raise ApiError("ITEM_NOT_FOUND", "模板不存在：%s" % template_id)

    cur = db["characters"].find_one(
        {"name": name},
        {"_id": 0, "class": 1, "gold": 1, "inventory": 1, "stats": 1, "version": 1},
    )
    if cur is None:
        raise ApiError("CHAR_NOT_FOUND", "角色不存在：%s" % name)
    if tpl.get("class_tag") not in (cur.get("class"), "any"):
        # 契约 v1.1：模板职业不匹配 → 400 BAD_PARAM
        raise ApiError("BAD_PARAM", "模板 %s 属于 %s，与角色职业 %s 不匹配"
                       % (template_id, tpl.get("class_tag"), cur.get("class")))
    if len(cur.get("inventory", [])) >= MAX_INVENTORY:
        raise ApiError("INVENTORY_FULL", "背包已满（%d 格），无法再放入新装备" % MAX_INVENTORY)
    cost = int(tpl.get("price", DEFAULT_PRICE))
    if int(cur.get("gold", 0)) < cost:
        raise ApiError("GOLD_NOT_ENOUGH", "金币不足：需要 %d，当前 %d" % (cost, cur.get("gold", 0)))

    rng = random.Random()
    new_item = _make_instance(db, tpl, rng)
    new_inventory = list(cur.get("inventory", [])) + [new_item]
    new_stats = _stats_from_inventory(templates, new_inventory)   # 重算 power/attack/defense
    now_iso = _now_iso()

    # ★ 一条 findOneAndUpdate = 扣金币 + 塞新装备 + 重算 stats + version +1，单文档原子
    doc = db["characters"].find_one_and_update(
        {"name": name, "version": version},      # F6：版本必须还是客户端读到的那一版
        {
            "$inc": {"gold": -cost, "version": 1},
            "$push": {"inventory": new_item},
            "$set": {"stats": new_stats, "updated_at": now_iso},
        },
        projection={"_id": 0, "gold": 1, "stats": 1, "inventory": 1, "version": 1},
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        cur2 = db["characters"].find_one({"name": name}, {"_id": 0, "version": 1})
        if cur2 is None:
            raise ApiError("CHAR_NOT_FOUND", "角色不存在：%s" % name)
        raise ApiError("VERSION_CONFLICT", "版本冲突：面板已被其他操作更新（当前 version=%s，请求 version=%s），请重新读取后再结算"
                       % (cur2.get("version"), version))

    _append_log(
        name,
        "settle",
        "兑换 %s（%s）消耗 %d 金币" % (tpl.get("name", template_id), new_item["instance_id"], cost),
    )
    return _ok({
        "gold": int(doc.get("gold", 0)),
        "power": int(doc.get("stats", {}).get("power", 0)),
        "inventory_count": len(doc.get("inventory", [])),
        "version": int(doc.get("version", version + 1)),
    })


# ---------------------------------------------------------------------------
# 删除  POST /api/char/<name>/discard  —— $pull 移除装备实例 + 重算 stats + version 乐观锁
# ---------------------------------------------------------------------------
def discard_char(name, body):
    body = body or {}
    instance_id = _require_str(body.get("instance_id"), "instance_id")
    version = _require_int(body.get("version"), "version", 0)

    if MOCK:
        return _ok(copy.deepcopy(MOCK_DISCARD_RESULT))

    db = _get_db()
    char = db["characters"].find_one(
        {"name": name},
        {"_id": 0, "inventory": 1, "stats.power": 1, "version": 1},
    )
    if not char:
        raise ApiError("CHAR_NOT_FOUND", "角色不存在：%s" % name)
    target = next(
        (it for it in char.get("inventory", []) if it.get("instance_id") == instance_id),
        None,
    )
    if target is None:
        raise ApiError("ITEM_NOT_FOUND", "背包里没有该装备实例：%s" % instance_id)

    templates = _load_templates()
    remaining = [it for it in char.get("inventory", []) if it.get("instance_id") != instance_id]
    new_stats = _stats_from_inventory(templates, remaining)
    lost_power = int(char.get("stats", {}).get("power", 0)) - new_stats["power"]
    now_iso = _now_iso()

    # ★ 删除也走单文档条件更新：version 对得上才 $pull，并同步重算 stats（契约 v1.1）
    doc = db["characters"].find_one_and_update(
        {"name": name, "version": version, "inventory.instance_id": instance_id},
        {
            "$pull": {"inventory": {"instance_id": instance_id}},
            "$set": {"stats": new_stats, "updated_at": now_iso},
            "$inc": {"version": 1},
        },
        projection={"_id": 0, "stats": 1, "inventory": 1, "version": 1},
        return_document=ReturnDocument.AFTER,
    )
    if doc is None:
        cur = db["characters"].find_one(
            {"name": name},
            {"_id": 0, "version": 1, "inventory.instance_id": 1},
        )
        if cur is None:
            raise ApiError("CHAR_NOT_FOUND", "角色不存在：%s" % name)
        if cur.get("version") != version:
            raise ApiError("VERSION_CONFLICT", "版本冲突：面板已被其他操作更新，请重新读取后再删除")
        raise ApiError("ITEM_NOT_FOUND", "背包里没有该装备实例：%s" % instance_id)

    tpl = templates.get(target.get("template_id"))
    _append_log(
        name,
        "discard",
        "分解 %s（%s）战力 -%d" % (tpl.get("name", "装备") if tpl else "装备", instance_id, lost_power),
    )
    return _ok({
        "instance_id": instance_id,
        "power": int(doc.get("stats", {}).get("power", 0)),
        "inventory_count": len(doc.get("inventory", [])),
        "version": int(doc.get("version", version + 1)),
    })


# ---------------------------------------------------------------------------
# F3  GET /api/class/stats  —— 内嵌聚合：按职业统计战力
# ---------------------------------------------------------------------------
# 聚合里的词条权重查找表（与 AFFIX_WEIGHT、db/F3_power.py 的 _affix_weight_expr 一致）
AFFIX_WEIGHT_EXPR = {
    "$switch": {
        "branches": [
            {"case": {"$eq": ["$$a.key", k]}, "then": w}
            for k, w in AFFIX_WEIGHT.items()
        ],
        "default": 0,
    }
}

# 先 $match 压掉空背包，再 $unwind；items × 模板 $lookup 只为取 base_power 等模板字段。
CLASS_STATS_PIPELINE = [
    {"$match": {"inventory.0": {"$exists": True}}},
    {"$unwind": "$inventory"},
    {
        "$lookup": {
            "from": "item_templates",
            "localField": "inventory.template_id",
            "foreignField": "template_id",
            "as": "tpl",
        }
    },
    {"$unwind": "$tpl"},
    {
        "$project": {
            "class": 1,
            "item_power": {
                "$round": [
                    {
                        "$add": [
                            {"$round": [
                                {"$multiply": [
                                    "$tpl.base_power",
                                    {"$add": [1, {"$multiply": [ENHANCE_STEP, "$inventory.enhance"]}]},
                                ]},
                                0,
                            ]},
                            {"$sum": {"$map": {
                                "input": {"$ifNull": ["$inventory.affixes", []]},
                                "as": "a",
                                "in": {"$multiply": ["$$a.value", AFFIX_WEIGHT_EXPR]},
                            }}},
                        ]
                    },
                    0,
                ]
            },
        }
    },
    {
        "$group": {
            "_id": {"char_id": "$_id", "cls": "$class"},
            "power": {"$sum": "$item_power"},
        }
    },
    {
        "$group": {
            "_id": "$_id.cls",
            "player_count": {"$sum": 1},
            "avg_power": {"$avg": "$power"},
            "max_power": {"$max": "$power"},
        }
    },
    {
        "$project": {
            "_id": 0,
            "class": "$_id",
            "player_count": 1,
            "avg_power": {"$round": ["$avg_power", 1]},
            "max_power": {"$toInt": "$max_power"},
        }
    },
    {"$sort": {"class": 1}},
]


def class_stats():
    if MOCK:
        return _ok(copy.deepcopy(MOCK_STATS))
    rows = list(_get_db()["characters"].aggregate(CLASS_STATS_PIPELINE))
    return _ok(rows)


# ---------------------------------------------------------------------------
# F7  GET /api/logs/<name>?limit=50  —— 战斗日志（TTL 由 battle_logs.ts 索引负责）
# ---------------------------------------------------------------------------
def get_logs(name, limit_raw=None):
    limit = 50
    if limit_raw not in (None, ""):
        try:
            limit = int(limit_raw)
        except (TypeError, ValueError):
            raise ApiError("BAD_PARAM", "limit 必须是整数")
        if limit < 1:
            raise ApiError("BAD_PARAM", "limit 必须不小于 1")
        limit = min(limit, 200)  # 超过 200 按 200 处理，不报错

    if MOCK:
        return _ok(copy.deepcopy(MOCK_LOGS[:limit]))

    rows = list(
        _get_db()["battle_logs"]
        .find({"player": name}, {"_id": 0, "ts": 1, "action": 1, "detail": 1})
        .sort([("ts", -1)])
        .limit(limit)
    )
    for row in rows:
        row["ts"] = _iso(row.get("ts"))
    return _ok(rows)


# ---------------------------------------------------------------------------
# 分发入口：M3 的 web/server.py 只认这一个函数
# ---------------------------------------------------------------------------
_ROUTE_CHAR = re.compile(r"^/api/char/([^/]+)$")
_ROUTE_ENHANCE = re.compile(r"^/api/char/([^/]+)/enhance$")
_ROUTE_SETTLE = re.compile(r"^/api/char/([^/]+)/settle$")
_ROUTE_DISCARD = re.compile(r"^/api/char/([^/]+)/discard$")
_ROUTE_STATS = re.compile(r"^/api/class/stats$")
_ROUTE_LOGS = re.compile(r"^/api/logs/([^/]+)$")


def dispatch(method, path, query=None, body=None):
    """
    M2 对 M3 的唯一入口。

    参数：
        method : "GET" / "POST"
        path   : URL 路径，可含 %XX 编码（内部会 unquote）
        query  : dict，如 {"limit": "50"}（值可为 str 或 list）
        body   : dict（已由 HTTP 层 json.loads 的请求体），可为 None
    返回：
        (http_status: int, payload: dict) —— 永远不抛异常
    """
    method = (method or "GET").upper()
    path = unquote(path or "")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    query = query or {}

    try:
        if method == "GET":
            if path == "/api/characters":
                return list_characters()
            m = _ROUTE_CHAR.match(path)
            if m:
                return get_char(m.group(1))
            m = _ROUTE_LOGS.match(path)
            if m:
                limit = query.get("limit")
                if isinstance(limit, (list, tuple)):
                    limit = limit[0] if limit else None
                return get_logs(m.group(1), limit)
            if _ROUTE_STATS.match(path):
                return class_stats()
        elif method == "POST":
            m = _ROUTE_ENHANCE.match(path)
            if m:
                return enhance_char(m.group(1), body)
            m = _ROUTE_SETTLE.match(path)
            if m:
                return settle_char(m.group(1), body)
            m = _ROUTE_DISCARD.match(path)
            if m:
                return discard_char(m.group(1), body)

        return 404, {"ok": False, "code": "NOT_FOUND", "msg": "未知接口：%s %s" % (method, path)}
    except ApiError as exc:
        return exc.status, {"ok": False, "code": exc.code, "msg": exc.msg}
    except Exception as exc:  # noqa: BLE001 —— 兜底：不把堆栈吐给前端
        sys.stderr.write("[api_query] INTERNAL %s %s: %r\n" % (method, path, exc))
        return 500, {"ok": False, "code": "INTERNAL", "msg": "服务器内部错误"}


# 与 M3（丙）的对接别名：web 说明 §4 约定入口可叫 handle_api
handle_api = dispatch


# ---------------------------------------------------------------------------
# MOCK=1 时返回的契约 v1.1 示例数据（数字取自 docs/接口契约.md 原文）
# ---------------------------------------------------------------------------
MOCK_TEMPLATES = {
    "T_MAGE_WEAPON_02": {
        "template_id": "T_MAGE_WEAPON_02", "name": "秘银法杖", "slot": "weapon",
        "class_tag": "mage", "price": 900, "base_power": 291,
        "base_attack": 28, "base_defense": 0, "max_affix": 2,
        "affix_pool": ["int", "crit", "haste", "hp"],
    },
    "T_MAGE_WEAPON_03": {
        "template_id": "T_MAGE_WEAPON_03", "name": "星辉权杖", "slot": "weapon",
        "class_tag": "mage", "price": 2600, "base_power": 386,
        "base_attack": 36, "base_defense": 0, "max_affix": 3,
        "affix_pool": ["int", "crit", "haste", "hp"],
    },
}

MOCK_CHAR = {
    "player_id": 1001, "name": "影歌", "class": "mage", "level": 47,
    "gold": 12800,
    "stats": {"attack": 590, "defense": 584, "power": 7308},
    "inventory": [
        {
            "instance_id": "it_70251", "template_id": "T_MAGE_WEAPON_02", "name": "秘银法杖",
            "enhance": 6, "durability": 87, "slot": "weapon",
            "affixes": [{"key": "haste", "value": 0.07}, {"key": "hp", "value": 215}],
        }
    ],
    "version": 12, "updated_at": "2026-12-14T09:00:00+08:00",
}

MOCK_ENHANCE_RESULT = {
    "instance_id": "it_70251", "enhance": 6, "durability": 86, "power": 7308, "version": 13,
}

MOCK_SETTLE_RESULT = {
    "gold": 10200, "power": 7694, "inventory_count": 13, "version": 13,
}

MOCK_DISCARD_RESULT = {
    "instance_id": "it_45625", "power": 6752, "inventory_count": 11, "version": 13,
}

MOCK_STATS = [
    {"class": "mage", "player_count": 168, "avg_power": 5980.4, "max_power": 8412},
    {"class": "warrior", "player_count": 170, "avg_power": 6240.8, "max_power": 9021},
    {"class": "rogue", "player_count": 162, "avg_power": 5610.2, "max_power": 7890},
]

MOCK_LOGS = [
    {"ts": "2026-12-14T13:59:00+08:00", "action": "enhance", "detail": "铁剑 耐久 87 → 86"},
    {"ts": "2026-12-14T13:40:00+08:00", "action": "settle", "detail": "兑换 秘银法杖 消耗 3000 金币"},
]


# ---------------------------------------------------------------------------
# 自检入口
# ---------------------------------------------------------------------------
def _self_test():
    cases = [
        ("GET", "/api/char/%E5%BD%B1%E6%AD%8C", {}, None),
        ("POST", "/api/char/%E5%BD%B1%E6%AD%8C/enhance", {}, {"instance_id": "it_70251", "delta": -1}),
        ("POST", "/api/char/%E5%BD%B1%E6%AD%8C/settle", {}, {"instance_id": "T_MAGE_WEAPON_03", "version": 12}),
        ("POST", "/api/char/%E5%BD%B1%E6%AD%8C/discard", {}, {"instance_id": "it_45625", "version": 12}),
        ("GET", "/api/class/stats", {}, None),
        ("GET", "/api/logs/%E5%BD%B1%E6%AD%8C", {"limit": "50"}, None),
        # 错误分支自检（MOCK 模式只会命中路由/校验错误）
        ("POST", "/api/char/%E5%BD%B1%E6%AD%8C/enhance", {}, {"instance_id": "it_70251", "delta": 0}),
        ("GET", "/api/unknown", {}, None),
    ]
    print("MOCK =", MOCK, "| MONGO_URI =", MONGO_URI, "| DB =", DB_NAME)
    for method, path, query, body in cases:
        status, payload = dispatch(method, path, query, body)
        text = json.dumps(payload, ensure_ascii=False)
        if len(text) > 220:
            text = text[:220] + " ..."
        print("\n[%d] %s %s\n    %s" % (status, method, path, text))


if __name__ == "__main__":
    _self_test()
