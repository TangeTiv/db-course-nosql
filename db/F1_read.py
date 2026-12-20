#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
db/F1_read.py —— M2（y-huang-88）｜F1：一次读全角色装备面板

运行（VM 上）：
    python3 db/F1_read.py
运行（宿主机，可选）：
    MONGO_URI="mongodb://192.168.174.130:27017" python3 db/F1_read.py

证明什么：关系库要 4 表 JOIN + 行转列才拼得出来的面板，这里一次 findOne 就拿到。
依赖：python3 + pymongo（VM 上为 pymongo 3.11，不要用 4.x 才有的参数 / mongosh）。
"""

import json
import os
import sys

from pymongo import MongoClient

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
DB_NAME = os.environ.get("MONGO_DB", "game")
NAME = os.environ.get("CHAR_NAME", "影歌")   # 想换角色：CHAR_NAME=xxx python3 db/F1_read.py


def _safe_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def main():
    _safe_stdout()
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=4000)
    db = client[DB_NAME]

    # 50 条模板一次性读进内存字典（与 server/api_query.py 的模板缓存同一思路：
    # 引用 + 应用层缓存 —— 既不内嵌 500 份副本，也不为每件装备做一次 $lookup）
    tpl_map = {}
    for t in db.item_templates.find({}, {"_id": 0, "template_id": 1, "name": 1}):
        tpl_map[t.get("template_id")] = t.get("name", "(无 name)")

    doc = db.characters.find_one({"name": NAME})
    if not doc:
        print("未找到角色 %s，请确认已导入数据（data/load_pymongo.py）" % NAME, file=sys.stderr)
        return 1

    inv = doc.get("inventory") or []
    stats = doc.get("stats") or {}
    print("角色：%s（%s）Lv.%s  金币 %s  战力 %s  version %s"
          % (doc.get("name"), doc.get("class"), doc.get("level"),
             doc.get("gold"), stats.get("power"), doc.get("version")))
    print("背包：%d / 24 件 —— 以下全部来自同一次 findOne" % len(inv))

    for i, it in enumerate(inv):
        item_name = tpl_map.get(it.get("template_id"), "(模板缺失)")
        affixes = it.get("affixes") or []
        if affixes:
            affix_text = ", ".join("%s=%s" % (a.get("key"), a.get("value")) for a in affixes)
        else:
            affix_text = "（0 条词条）"
        print("  [%d] %s  %s(%s)  强化+%s  耐久%s  槽位:%s  词条:[%s]"
              % (i, it.get("instance_id"), item_name, it.get("template_id"),
                 it.get("enhance"), it.get("durability"), it.get("slot"), affix_text))

    print("\n--- 原始文档（一次 findOne 的返回体）---")
    print(json.dumps(doc, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
