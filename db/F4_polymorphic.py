#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
db/F4_polymorphic.py —— M2（y-huang-88）｜F4：多态词条字段查询

运行（VM 上）：
    python3 db/F4_polymorphic.py
运行（宿主机，可选）：
    MONGO_URI="mongodb://192.168.174.130:27017" python3 db/F4_polymorphic.py
    CHAR_NAME=影歌 ITEM_ID=it_70251 python3 db/F4_polymorphic.py

证明什么：三职业词条字段不同、每件装备词条 0–3 条不定；
          文档里就是 affixes[] 子文档数组，用 $exists / $size / $type 直接查，
          不需要加列、不用 EAV 表、也不用 JSONB 列。

注意：
- 本脚本只做「幂等」的演示写入（$addToSet 同一条不会重复），会改库（version+1）；
  演示前要恢复干净数据就 `python3 load_pymongo.py --drop` 再 `indexes.py`。
- VM 上没有 mongosh，用 python3 + pymongo 3.11 写。
- 演示目标默认取「影歌」背包里的 T_MAGE_WEAPON_02（契约 v1.1 锚点：T_STAFF_07/it_88213 已不存在）；
  找不到就退化为该角色第一件装备，
  不写死 instance_id，避免真实数据与旧示例不一致时跑空。
"""

import os
import sys

from pymongo import MongoClient

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
DB_NAME = os.environ.get("MONGO_DB", "game")
NAME = os.environ.get("CHAR_NAME", "影歌")
ITEM_ID = os.environ.get("ITEM_ID") or ""
NEW_AFFIX = {"key": "lifesteal", "value": 0.03}


def _safe_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def _pick_target(doc):
    inv = doc.get("inventory") or []
    if ITEM_ID:
        for it in inv:
            if it.get("instance_id") == ITEM_ID:
                return it
        return None
    for it in inv:                       # 优先演示锚点 T_MAGE_WEAPON_02
        if it.get("template_id") == "T_MAGE_WEAPON_02":
            return it
    return inv[0] if inv else None


def main():
    _safe_stdout()
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=4000)
    game = client[DB_NAME]
    characters = game.characters

    # ① 0 词条装备（边界数据）：用数组字段的 $size 直接查，不需要判断空值列
    zero = list(characters.aggregate([
        {"$unwind": "$inventory"},
        {"$match": {"$expr": {"$eq": [
            {"$size": {"$ifNull": ["$inventory.affixes", []]}}, 0]}}},
        {"$count": "zero_affix_items"},
    ]))
    print("① 0 词条的装备件数 =", zero[0]["zero_affix_items"] if zero else 0)

    # ② 按「词条 key + 值类型」查：crit 且值为 double（$elemMatch 精确到同一元素）
    crit_double = {
        "inventory": {"$elemMatch": {
            "affixes": {"$elemMatch": {"key": "crit", "value": {"$type": "double"}}}
        }}
    }
    print("\n② 带 crit(double) 词条的角色数 =", characters.count_documents(crit_double))
    sample = characters.find_one(crit_double, {"_id": 0, "name": 1, "class": 1})
    print("   例：", sample)

    # ③ 不同职业的词条字段分布（多态证据）：按 class + affix.key 统计出现次数
    print("\n③ 职业 × 词条 key 分布：")
    dist = list(characters.aggregate([
        {"$match": {"inventory.0": {"$exists": True}}},
        {"$unwind": "$inventory"},
        {"$unwind": {"path": "$inventory.affixes", "preserveNullAndEmptyArrays": False}},
        {
            "$group": {
                "_id": {"cls": "$class", "key": "$inventory.affixes.key"},
                "cnt": {"$sum": 1},
                "types": {"$addToSet": {"$type": "$inventory.affixes.value"}},
            }
        },
        {"$sort": {"_id.cls": 1, "cnt": -1}},
    ]))
    for d in dist:
        print("  %s  %s: %s 条  类型=%s"
              % (d["_id"].get("cls"), d["_id"].get("key"), d["cnt"],
                 "/".join(str(t) for t in d.get("types", []))))

    # ④ 现场多态写入演示：只给目标装备追加一个新词条 key=lifesteal
    #    —— 不改集合结构、不动其他 499 个角色、不需要 ALTER TABLE。
    doc = characters.find_one({"name": NAME}, {"inventory": 1})
    if not doc:
        print("\n未找到角色 %s，④⑤ 跳过" % NAME, file=sys.stderr)
        return 1
    target = _pick_target(doc)
    if target is None:
        print("\n角色 %s 的背包里没有可演示的装备（ITEM_ID=%s），④⑤ 跳过" % (NAME, ITEM_ID),
              file=sys.stderr)
        return 1
    iid = target["instance_id"]

    # $addToSet 保证重复执行不会产生重复词条（幂等）；arrayFilters 按元素自身条件定位
    # 契约 v1.1：任何写操作 version+1（lifesteal 不在权重表里 → 战力不变，无需重算 stats）
    res = characters.update_one(
        {"name": NAME, "inventory.instance_id": iid},
        {"$addToSet": {"inventory.$[e].affixes": NEW_AFFIX}, "$inc": {"version": 1}},
        array_filters=[{"e.instance_id": iid}],
    )
    print("\n④ 为 %s 的 %s 追加词条 %s：matched=%s modified=%s"
          % (NAME, iid, NEW_AFFIX["key"], res.matched_count, res.modified_count))
    print("   带 lifesteal 的角色数 =",
          characters.count_documents({"inventory.affixes.key": "lifesteal"}))

    # ⑤ 查询新字段：只有加了该词条的装备命中；其他装备/角色完全不受影响
    hit = list(characters.aggregate([
        {"$match": {"name": NAME, "inventory.affixes.key": "lifesteal"}},
        {
            "$project": {
                "_id": 0,
                "name": 1,
                "inventory": {
                    "$filter": {
                        "input": "$inventory",
                        "as": "it",
                        "cond": {"$in": ["lifesteal", {"$ifNull": ["$$it.affixes.key", []]}]},
                    }
                },
            }
        },
    ]))
    print("\n⑤ 命中新词条的装备：")
    import json
    print(json.dumps(hit, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
