#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MOCK 后端（M3 自用，只在 MOCK=1 / 未接入真实接口时生效）。

它是什么：一个纯内存的"假 M1+M2"，把《接口契约 v1.1》的 6 个接口在内存里按契约语义跑一遍，让前端不必等后端。
它不是什么：真实模式不 import 这个文件；真实数据在 MongoDB（VM 192.168.174.130:27017, 库 game）。

为什么 MOCK 也要把 404 / 409 做对：
  双窗口结算（F6 乐观锁）是必演项。MOCK 如果永远返回 200，前端就没法提前把
  "一个成功、一个 409 VERSION_CONFLICT" 的交互调好，到了答辩现场才第一次见 409 就晚了。

数据来源：web/mock_data.json —— 由 web/build_mock_data.py 从 M1 的 data/gen_chars.py
真实输出里抽取，影歌 = 法师/Lv47/gold 12800/12 件/version 12/power 7308，与库里一致。

v1.1 对齐（2026-12-15）：
  - 所有写操作（enhance / settle / discard）成功都 version+1，响应必须回新的 version；
  - 背包满 24 格 → 409 INVENTORY_FULL（不再是 400 BAD_PARAM）；
  - 新增 discard：删掉一件装备（$pull inventory），必须重算 stats（战力会掉）。
"""
import copy
import json
import os
import threading
from datetime import datetime, timedelta, timezone

TZ = timezone(timedelta(hours=8))
MAX_INVENTORY = 24  # 背包 24 格上限（数据模型 §2）
MAX_ENHANCE_DELTA = 10

# 战力公式（契约 v1.1 §4 唯一口径，与 data/gen_chars.py 完全一致）：
#   item_power = round(base_power * (1 + 0.12 * enhance)) + Σ(value * AFFIX_WEIGHT[key])
#   stats.power = Σ 各件 item_power（逐件 round 后再求和）
# 删装备后用它从剩余背包重算 stats（不能只做减法：要跟 M1 的口径逐位对齐）。
AFFIX_WEIGHT = {
    "crit": 1500, "haste": 1200,
    "int": 6, "str": 6, "agi": 6,
    "atk": 8, "def": 8,
    "hp": 0.5,
}


def item_power(tpl, enhance, affixes):
    """单件装备战力：与 data/gen_chars.py 的 item_power() 同式同舍入。"""
    p = round(tpl["base_power"] * (1 + 0.12 * enhance))
    for a in affixes:
        p += a["value"] * AFFIX_WEIGHT.get(a["key"], 0)
    return round(p)


def now_iso():
    """ISO 8601 带 +08:00，如 2026-12-15T20:01:02+08:00（契约通用约定）。"""
    return datetime.now(TZ).isoformat(timespec="seconds")


def _err(status, code, msg):
    return status, {"ok": False, "code": code, "msg": msg}


class MockBackend:
    """内存后端：实现与接口契约 v1.1 相同的 6 个操作，返回 (http_status, payload_dict)。"""

    mode = "mock"

    def __init__(self, data_path=None, fallback_reason=None):
        self.data_path = data_path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "mock_data.json")
        with open(self.data_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self._lock = threading.RLock()
        self._templates = {t["template_id"]: t for t in raw["templates"]}
        self._chars = {c["name"]: c for c in raw["characters"]}
        self._logs = {name: list(rows) for name, rows in raw["logs"].items()}
        self._class_stats = copy.deepcopy(raw["class_stats"])
        self._used_ids = {it["instance_id"] for c in raw["characters"] for it in c["inventory"]}
        self._id_seq = 90000
        self.fallback_reason = fallback_reason  # 非 None 表示"没设 MOCK 但也没探测到真实后端，自动降级"

    # ---------- 内部工具 ----------
    def _new_instance_id(self):
        while True:
            self._id_seq += 1
            iid = "it_%05d" % self._id_seq
            if iid not in self._used_ids:
                self._used_ids.add(iid)
                return iid

    def _name_of(self, template_id):
        tpl = self._templates.get(template_id)
        return tpl["name"] if tpl else template_id

    def _decorate_item(self, it):
        """inventory[].name 不在库文档里 -> 接口层用模板字典回填（契约 §2.1 的 ⚠️）。"""
        return {
            "instance_id": it["instance_id"],
            "template_id": it["template_id"],
            "name": self._name_of(it["template_id"]),
            "enhance": it["enhance"],
            "durability": it["durability"],
            "slot": it["slot"],
            "affixes": copy.deepcopy(it["affixes"]),
        }

    def _add_log(self, name, action, detail):
        self._logs.setdefault(name, []).insert(0, {"ts": now_iso(), "action": action, "detail": detail})

    def _recompute_stats(self, c):
        """从 inventory 重算 stats（契约 v1.1 §4 公式）；discard 后用。"""
        power = attack = defense = 0
        for it in c["inventory"]:
            tpl = self._templates[it["template_id"]]
            enh = it["enhance"]
            attack += round(tpl["base_attack"] * (1 + 0.12 * enh))
            defense += round(tpl["base_defense"] * (1 + 0.12 * enh))
            power += item_power(tpl, enh, it["affixes"])
        return {"attack": attack, "defense": defense, "power": power}

    # ---------- 6 个接口 ----------
    def list_characters(self):
        with self._lock:
            return 200, {"ok": True, "data": [
                {key: c[key] for key in ("name", "class", "level")}
                for c in sorted(self._chars.values(), key=lambda c: c["name"])
            ]}

    def get_char(self, name):
        with self._lock:
            c = self._chars.get(name)
            if not c:
                return _err(404, "CHAR_NOT_FOUND", "角色不存在：%s" % name)
            data = {
                "player_id": c["player_id"], "name": c["name"], "class": c["class"],
                "level": c["level"], "gold": c["gold"], "stats": dict(c["stats"]),
                "inventory": [self._decorate_item(it) for it in c["inventory"]],
                "version": c["version"], "updated_at": c["updated_at"],
            }
            return 200, {"ok": True, "data": data}

    def enhance(self, name, instance_id, delta):
        """F2：只改目标 instance_id 那件的 durability；改了耐久不改战力。"""
        with self._lock:
            c = self._chars.get(name)
            if not c:
                return _err(404, "CHAR_NOT_FOUND", "角色不存在：%s" % name)
            item = next((it for it in c["inventory"] if it["instance_id"] == instance_id), None)
            if not item:
                return _err(404, "ITEM_NOT_FOUND", "背包里没有装备实例：%s" % instance_id)
            old = item["durability"]
            new = max(0, min(100, old + delta))
            item["durability"] = new
            # v1.1：所有写操作 version +1，且响应必须回新的 version（前端靠它做下一次乐观锁）
            c["version"] += 1
            c["updated_at"] = now_iso()
            self._add_log(name, "enhance", "%s 耐久 %d → %d" % (self._name_of(item["template_id"]), old, new))
            return 200, {"ok": True, "data": {
                "instance_id": instance_id,
                "enhance": item["enhance"],
                "durability": new,
                "power": c["stats"]["power"],  # 改耐久不改战力（契约 §2.2）
                "version": c["version"],       # v1.1 新增
            }}

    def settle(self, name, template_id, version):
        """F5 单文档原子 + F6 version 乐观锁。整段在锁内，保证并发下只有一个成功。"""
        with self._lock:
            c = self._chars.get(name)
            if not c:
                return _err(404, "CHAR_NOT_FOUND", "角色不存在：%s" % name)
            tpl = self._templates.get(template_id)
            if not tpl:
                return _err(404, "ITEM_NOT_FOUND", "模板不存在：%s" % template_id)
            if tpl["class_tag"] not in (c["class"], "any"):
                return _err(400, "BAD_PARAM", "模板 %s 属于 %s，与角色职业 %s 不匹配" % (
                    template_id, tpl["class_tag"], c["class"]))
            if c["version"] != version:
                return _err(409, "VERSION_CONFLICT",
                            "乐观锁冲突：当前 version=%d，请求 version=%d，请重新读取面板" % (c["version"], version))
            if c["gold"] < tpl["price"]:
                return _err(409, "GOLD_NOT_ENOUGH",
                            "金币不足：%s 需要 %d 金币，当前只有 %d" % (tpl["name"], tpl["price"], c["gold"]))
            if len(c["inventory"]) >= MAX_INVENTORY:
                # v1.1：背包满 24 格有正式错误码 409 INVENTORY_FULL（不再是 400 BAD_PARAM）
                return _err(409, "INVENTORY_FULL", "背包已满（%d 格上限），无法再获得装备；先删除一件再结算" % MAX_INVENTORY)

            new_item = {
                "instance_id": self._new_instance_id(),
                "template_id": template_id,
                "enhance": 0,          # 契约 §2.3 示例：0 强化、0 词条
                "durability": 100,
                "slot": tpl["slot"],
                "affixes": [],
            }
            c["inventory"].append(new_item)
            c["gold"] -= tpl["price"]
            c["stats"]["power"] += tpl["base_power"]      # enhance=0 且 0 词条 -> item_power = base_power
            c["stats"]["attack"] += tpl["base_attack"]
            c["stats"]["defense"] += tpl["base_defense"]
            c["version"] += 1
            c["updated_at"] = now_iso()
            self._add_log(name, "settle", "副本结算获得 1 件装备：%s" % tpl["name"])
            return 200, {"ok": True, "data": {
                "gold": c["gold"],
                "power": c["stats"]["power"],
                "inventory_count": len(c["inventory"]),
                "version": c["version"],
            }}

    def discard(self, name, instance_id, version):
        """v1.1 新增：删除一件装备（$pull inventory + 重算 stats + version+1）。

        契约 §2.6：删装备会掉战力，stats 必须一起重算（否则面板 11 件却还是 12 件的战力）。
        乐观锁与 settle 同款：version 不一致先 409 VERSION_CONFLICT。
        真实库的写法是 findOneAndUpdate({name, version: v}, {$pull: ..., $set: {stats, version: v+1}})。
        """
        with self._lock:
            c = self._chars.get(name)
            if not c:
                return _err(404, "CHAR_NOT_FOUND", "角色不存在：%s" % name)
            item = next((it for it in c["inventory"] if it["instance_id"] == instance_id), None)
            if not item:
                return _err(404, "ITEM_NOT_FOUND", "背包里没有装备实例：%s" % instance_id)
            if c["version"] != version:
                return _err(409, "VERSION_CONFLICT",
                            "乐观锁冲突：当前 version=%d，请求 version=%d，请重新读取面板" % (c["version"], version))

            old_power = c["stats"]["power"]
            item_name = self._name_of(item["template_id"])
            c["inventory"].remove(item)
            c["stats"] = self._recompute_stats(c)   # 必须重算：战力会掉
            c["version"] += 1
            c["updated_at"] = now_iso()
            self._add_log(name, "discard", "删除装备 %s（%s），战力 %d → %d" % (
                item_name, instance_id, old_power, c["stats"]["power"]))
            return 200, {"ok": True, "data": {
                "instance_id": instance_id,
                "power": c["stats"]["power"],
                "inventory_count": len(c["inventory"]),
                "version": c["version"],
            }}

    def class_stats(self):
        with self._lock:
            return 200, {"ok": True, "data": copy.deepcopy(self._class_stats)}

    def logs(self, name, limit):
        with self._lock:
            if name not in self._chars:
                return _err(404, "CHAR_NOT_FOUND", "角色不存在：%s" % name)
            rows = self._logs.get(name, [])[:limit]
            return 200, {"ok": True, "data": [dict(r) for r in rows]}
