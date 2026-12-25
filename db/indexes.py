#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
建 5 个索引（M1 · 2026-12-15 D-5）。幂等，可反复跑。
顺序与清单（M2 的 explain 前后对照按这套）：

  1 characters.name                   唯一       F1 定位角色 / 防重名
  2 characters.inventory.instance_id  普通       F2 arrayFilters 定位（数组字段自动 multikey）
  3 characters.inventory.affixes.key  多键       F4 多态词条查询（$exists / $type 那条路）
  4 battle_logs.ts                    TTL 30 天  F7 自动过期（ts 必须是 BSON Date）
  5 battle_logs {player:1, ts:-1}     复合       F7 按角色倒序取日志

用法：python3 db/indexes.py [--uri mongodb://127.0.0.1:27017] [--db game]
"""
import argparse
import os

from pymongo import ASCENDING, DESCENDING, MongoClient

SPECS = [
    ("characters", [("name", ASCENDING)], dict(unique=True, name="u_name")),
    ("characters", [("inventory.instance_id", ASCENDING)], dict(name="ix_inv_instance")),
    ("characters", [("inventory.affixes.key", ASCENDING)], dict(name="ix_inv_affix_key")),
    ("battle_logs", [("ts", ASCENDING)], dict(name="ttl_ts_30d", expireAfterSeconds=2592000)),
    ("battle_logs", [("player", ASCENDING), ("ts", DESCENDING)], dict(name="ix_player_ts")),
]


def dump_indexes(db, tag):
    print("-- %s --" % tag)
    for coll in ("characters", "item_templates", "battle_logs"):
        for ix in sorted(db[coll].list_indexes(), key=lambda x: x["name"]):
            print("  %-14s %-18s keys=%s %s" % (
                coll, ix["name"], ix["key"],
                ("unique " if ix.get("unique") else "") +
                ("ttl=%s" % ix["expireAfterSeconds"] if "expireAfterSeconds" in ix else "")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uri", default=os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017"))
    ap.add_argument("--db", default=os.environ.get("MONGO_DB", "game"))
    a = ap.parse_args()

    cli = MongoClient(a.uri, serverSelectionTimeoutMS=5000)
    db = cli[a.db]
    dump_indexes(db, "建索引前")

    for coll, keys, opts in SPECS:
        name = db[coll].create_index(keys, **opts)
        print("create_index ok  %-14s %-18s %s %s" % (coll, name, keys, opts))

    dump_indexes(db, "建索引后")

    for coll in ("characters", "battle_logs"):
        print("count %-14s %d" % (coll, db[coll].count_documents({})))
    print("提示：TTL 监视器约 60s 跑一次；30 天前的日志会被自动删掉，过一分钟再数一次 battle_logs。")
    cli.close()


if __name__ == "__main__":
    main()
