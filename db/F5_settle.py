#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
F5 · 单文档原子结算：扣金币 + 推入新装备 + 重算 stats + version+1，一条 find_one_and_update 完成。

用法：
    python3 db/F5_settle.py                              # 影歌 兑换 T_MAGE_WEAPON_03
    python3 db/F5_settle.py --name 影歌 --template T_MAGE_WEAPON_03
    python3 db/F5_settle.py --name 影歌 --template T_MAGE_WEAPON_03 --seed 7
"""
import argparse
import json
import os
import random

from pymongo import MongoClient

import settle_core


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uri", default=os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017"))
    ap.add_argument("--db", default=os.environ.get("MONGO_DB", "game"))
    ap.add_argument("--name", default="影歌")
    ap.add_argument("--template", default="T_MAGE_WEAPON_03")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--auto-version", action="store_true",
                    help="不等 --version，直接取当前读到的 version（方便演示）")
    ap.add_argument("--version", type=int, default=None)
    a = ap.parse_args()

    db = MongoClient(a.uri, serverSelectionTimeoutMS=5000)[a.db]
    doc = db.characters.find_one({"name": a.name}, {"_id": 0})
    if not doc:
        print("404 CHAR_NOT_FOUND:", a.name)
        return
    tpl = db.item_templates.find_one({"template_id": a.template}, {"_id": 0})
    ver = a.version if a.version is not None else doc["version"]

    print("== 改之前 ==")
    print("  %s  gold=%d  power=%d  inventory=%d  version=%d"
          % (a.name, doc["gold"], doc["stats"]["power"], len(doc["inventory"]), doc["version"]))
    print("  模板 %s %s  price=%s  base_power=%s  class_tag=%s"
          % (a.template, tpl["name"] if tpl else "?",
             tpl["price"] if tpl else "?", tpl["base_power"] if tpl else "?",
             tpl["class_tag"] if tpl else "?"))

    rng = random.Random(a.seed if a.seed is not None else 20261215)
    st, payload = settle_core.settle(db, a.name, a.template, ver, rng=rng)
    print("\n== 一条 find_one_and_update({name, version:%d}, ...) 的结果 ==" % ver)
    print("  HTTP %d  %s" % (st, json.dumps(payload, ensure_ascii=False)))

    after = db.characters.find_one({"name": a.name}, {"_id": 0})
    print("\n== 改之后 ==")
    print("  %s  gold=%d  power=%d  inventory=%d  version=%d"
          % (a.name, after["gold"], after["stats"]["power"], len(after["inventory"]), after["version"]))
    if st == 200:
        ni = after["inventory"][-1]
        print("  新装备: %s  模板=%s  enhance=%d durability=%d 词条=%s"
              % (ni["instance_id"], ni["template_id"], ni["enhance"], ni["durability"],
                 [(x["key"], x["value"]) for x in ni["affixes"]]))
        print("  金币 %d -> %d（-%d）  战力 +%d  条数 %d -> %d  version +1"
              % (doc["gold"], after["gold"], doc["gold"] - after["gold"],
                 after["stats"]["power"] - doc["stats"]["power"],
                 len(doc["inventory"]), len(after["inventory"])))
        print("\n关系库等价：BEGIN;  UPDATE char SET gold=gold-价格 WHERE id=? AND version=?;")
        print("             INSERT INTO inventory_item ...; UPDATE char_stats SET power=...; COMMIT;")
        print("             —— 四条语句 + 事务 + 行锁；文档库：一条语句，靠单文档原子性。")


if __name__ == "__main__":
    main()
