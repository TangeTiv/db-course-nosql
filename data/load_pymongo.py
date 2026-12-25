#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把 data/*.jsonl 导入 MongoDB（在虚拟机上跑）。
用法：
    python3 load_pymongo.py                 # 默认连 127.0.0.1:27017，库 game
    python3 load_pymongo.py --drop          # 先清空三个集合再导（重跑用）
    python3 load_pymongo.py --uri mongodb://192.168.174.130:27017 --db game
只依赖 pymongo（Ubuntu 上 apt install python3-pymongo 即可）。
"""
import argparse
import json
import os
import sys
from datetime import datetime

from pymongo import MongoClient

FILES = [
    ("item_templates", "item_templates.jsonl"),
    ("characters", "characters.jsonl"),
    ("battle_logs", "battle_logs.jsonl"),
]


def load_jsonl(path):
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uri", default=os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017"))
    ap.add_argument("--db", default=os.environ.get("MONGO_DB", "game"))
    ap.add_argument("--drop", action="store_true")
    ap.add_argument("--data-dir", default=os.path.dirname(os.path.abspath(__file__)))
    a = ap.parse_args()

    cli = MongoClient(a.uri, serverSelectionTimeoutMS=5000)
    cli.admin.command("ping")
    print("connected:", cli.address)
    db = cli[a.db]

    for coll, fn in FILES:
        path = os.path.join(a.data_dir, fn)
        if not os.path.exists(path):
            print("missing:", path, file=sys.stderr)
            sys.exit(1)
        if a.drop:
            db[coll].drop()
        docs = list(load_jsonl(path))
        if coll == "battle_logs":
            # ts 必须存成 BSON Date，字符串上挂 TTL 索引不生效（TTL 监视器只看 Date/时间戳字段）
            for d in docs:
                d["ts"] = datetime.fromisoformat(d["ts"])
        if docs:
            db[coll].insert_many(docs, ordered=False)
        print("%-14s %6d 条  ->  %s.%s" % (fn, len(docs), a.db, coll))

    print("--- 核对 ---")
    for coll, _ in FILES:
        print("  db.%-14s countDocuments = %d" % (coll, db[coll].count_documents({})))
    yg = db.characters.find_one({"name": "影歌"})
    if yg:
        print("  影歌 inventory=%d version=%d power=%d" % (
            len(yg["inventory"]), yg["version"], yg["stats"]["power"]))
    print("indexes:")
    for coll, _ in FILES:
        print("  %-14s %s" % (coll, [i["name"] for i in db[coll].list_indexes()]))
    cli.close()


if __name__ == "__main__":
    main()
