#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
F2 · 数组元素定位更新（M1 · 头号卖点）
用 arrayFilters 按「数组元素自己的条件」改背包里那一件，而不是按下标硬指。

用法：
    python3 db/F2_arrayFilters.py                                  # 默认：影歌 it_70251 耐久 -1
    python3 db/F2_arrayFilters.py --name 影歌 --instance it_70251 --delta -1
"""
import argparse
import os

from pymongo import MongoClient


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uri", default=os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017"))
    ap.add_argument("--db", default=os.environ.get("MONGO_DB", "game"))
    ap.add_argument("--name", default="影歌")
    ap.add_argument("--instance", default="it_70251")
    ap.add_argument("--delta", type=int, default=-1)
    a = ap.parse_args()

    db = MongoClient(a.uri, serverSelectionTimeoutMS=5000)[a.db]

    doc = db.characters.find_one({"name": a.name}, {"_id": 0})
    if not doc:
        print("404 CHAR_NOT_FOUND:", a.name)
        return
    pos = [i for i, it in enumerate(doc["inventory"]) if it["instance_id"] == a.instance]
    if not pos:
        print("404 ITEM_NOT_FOUND:", a.instance)
        return
    idx = pos[0]
    it = doc["inventory"][idx]
    old_dur, old_ver, old_power = it["durability"], doc["version"], doc["stats"]["power"]

    print("== 改之前 ==")
    print("  角色 %s  version=%d  power=%d  背包 %d 件" % (a.name, old_ver, old_power, len(doc["inventory"])))
    print("  目标 %s 在 inventory[%d]（enhance=%d durability=%d）" % (a.instance, idx, it["enhance"], old_dur))
    print("  对照：inventory[2] 是 %s —— 如果写 $set:{\"inventory.2.durability\":...} 改的是它，不是目标"
          % doc["inventory"][2]["instance_id"])

    new_dur = old_dur + a.delta
    print("\n== update_one + arrayFilters ==")
    print("  filter   : {\"name\": %r, \"inventory.instance_id\": %r}" % (a.name, a.instance))
    print("  update   : {\"$set\": {\"inventory.$[e].durability\": %d}, \"$inc\": {\"version\": 1}}" % new_dur)
    print("  arrayFilters: [{\"e.instance_id\": %r}]" % a.instance)

    res = db.characters.update_one(
        {"name": a.name, "inventory.instance_id": a.instance},
        {"$set": {"inventory.$[e].durability": new_dur}, "$inc": {"version": 1}},
        array_filters=[{"e.instance_id": a.instance}],
    )

    after = db.characters.find_one({"name": a.name}, {"_id": 0})
    it2 = [x for x in after["inventory"] if x["instance_id"] == a.instance][0]
    print("\n== 结果 ==")
    print("  matched_count=%d modified_count=%d" % (res.matched_count, res.modified_count))
    print("  %s durability %d -> %d | version %d -> %d | power %d -> %d（耐久不改战力）"
          % (a.instance, old_dur, it2["durability"], old_ver, after["version"],
             old_power, after["stats"]["power"]))
    print("  其余 %d 件装备的 durability 一个都没动（只有 instance_id 命中的那件被改）" % (len(after["inventory"]) - 1))
    print("\n关系库等价（要两条语句、先定位再改）:")
    print("  SELECT instance_id FROM inventory_item WHERE owner_id = (SELECT id FROM characters WHERE name = ...) OFFSET %d LIMIT 1;" % idx)
    print("  UPDATE inventory_item SET durability = durability + (%d) WHERE instance_id = '%s';" % (a.delta, a.instance))
    print("  文档库：一条 update_one，按元素自身条件命中，背包重排也不用改代码。")


if __name__ == "__main__":
    main()
