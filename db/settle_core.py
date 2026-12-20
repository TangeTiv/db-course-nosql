#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
结算核心逻辑（供 F5_settle.py / F6_optimistic.py 共用）。
口径与 docs/数据模型.md §3、docs/接口契约.md v1.1 完全一致：
  price       = item_templates.price
  新装备      = enhance 0、durability 100、affixes = []（裸装 0 词条；2026-12-20 口径 —
                让 MOCK / 真库接口 / 契约示例 7694 三处一致，词条多态由已有数据体现）
  item_power  = round(base_power * (1 + 0.12 * enhance)) + Σ(value * AFFIX_WEIGHT[key])
  stats.power = 原 power + 新装备 item_power
  所有写操作成功 version + 1
  校验：CHAR_NOT_FOUND(404) / ITEM_NOT_FOUND(404) / BAD_PARAM(400 职业不匹配)
        / INVENTORY_FULL(409) / GOLD_NOT_ENOUGH(409) / VERSION_CONFLICT(409)
"""
import random

from pymongo import ReturnDocument

AFFIX_WEIGHT = {"crit": 1500, "haste": 1200, "int": 6, "str": 6, "agi": 6,
                "atk": 8, "def": 8, "hp": 0.5}
PCT_KEYS = {"crit", "haste"}
MAX_INVENTORY = 24


def item_power(tpl, enhance, affixes):
    p = round(tpl["base_power"] * (1 + 0.12 * enhance))
    for a in affixes:
        p += a["value"] * AFFIX_WEIGHT[a["key"]]
    return int(round(p))


def roll_affixes(rng, tpl):
    n = rng.randint(0, len(tpl["affix_pool"])) if tpl["max_affix"] > 0 else 0
    n = min(n, tpl["max_affix"], len(tpl["affix_pool"]))
    keys = rng.sample(tpl["affix_pool"], n)
    out = []
    for k in keys:
        if k in PCT_KEYS:
            v = round(rng.uniform(0.03, 0.15), 2) if k == "crit" else round(rng.uniform(0.02, 0.10), 2)
        elif k == "hp":
            v = rng.randint(50, 300)
        else:
            v = rng.randint(8, 40)
        out.append({"key": k, "value": v})
    return out


def _new_iid(db, rng):
    for _ in range(1000):
        iid = "it_%05d" % rng.randint(10000, 99999)
        if db.characters.find_one({"inventory.instance_id": iid}, {"_id": 1}) is None:
            return iid
    raise RuntimeError("instance_id 分配失败")


def err(code, msg, http):
    return http, {"ok": False, "code": code, "msg": msg}


def settle(db, name, template_id, version, rng=None):
    """返回 (http_status, payload)。成功 payload 即契约的成功体。"""
    rng = rng or random.Random()
    doc = db.characters.find_one({"name": name})
    if not doc:
        return err("CHAR_NOT_FOUND", "角色不存在：%s" % name, 404)
    tpl = db.item_templates.find_one({"template_id": template_id})
    if not tpl:
        return err("ITEM_NOT_FOUND", "模板不存在：%s" % template_id, 404)
    if tpl["class_tag"] not in (doc["class"], "any"):
        return err("BAD_PARAM", "模板 %s 属于 %s，与角色职业 %s 不匹配" % (template_id, tpl["class_tag"], doc["class"]), 400)
    if len(doc["inventory"]) >= MAX_INVENTORY:
        return err("INVENTORY_FULL", "背包已满 %d 格" % MAX_INVENTORY, 409)
    if doc["gold"] < tpl["price"]:
        return err("GOLD_NOT_ENOUGH", "金币不足：需要 %d，当前 %d" % (tpl["price"], doc["gold"]), 409)

    affixes = []  # 2026-12-20 口径：结算产出裸装（0 词条），与 MOCK / api_query 一致
    new_item = {"instance_id": _new_iid(db, rng), "template_id": template_id,
                "enhance": 0, "durability": 100, "slot": tpl["slot"], "affixes": affixes}
    add = item_power(tpl, 0, affixes)
    stats = dict(doc["stats"])
    stats["power"] = doc["stats"]["power"] + add

    res = db.characters.find_one_and_update(
        {"name": name, "version": version},
        {"$inc": {"gold": -tpl["price"], "version": 1},
         "$push": {"inventory": new_item},
         "$set": {"stats": stats}},
        return_document=ReturnDocument.AFTER,
    )
    if res is None:
        cur = db.characters.find_one({"name": name}, {"version": 1})
        return err("VERSION_CONFLICT", "乐观锁冲突：当前 version=%s，请求 version=%s，请重新读取面板"
                   % (cur["version"] if cur else "?", version), 409)
    return 200, {"ok": True, "data": {
        "gold": res["gold"], "power": res["stats"]["power"],
        "inventory_count": len(res["inventory"]), "version": res["version"]}}
