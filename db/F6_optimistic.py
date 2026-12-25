#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
F6 · 唯一索引 + version 乐观锁：两个「窗口」用同一个 version 同时结算，
     必须一个 200、一个 409 VERSION_CONFLICT，库里只扣一次钱。

用法：
    python3 db/F6_optimistic.py                       # 默认：影歌 兑换 T_MAGE_WEAPON_03
    python3 db/F6_optimistic.py --name 影歌 --template T_MAGE_WEAPON_03
"""
import argparse
import json
import os
import random
import threading

from pymongo import MongoClient

import settle_core

URI = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
DBNAME = os.environ.get("MONGO_DB", "game")


def worker(name, template, version, seed, barrier, out, idx, uri, dbname):
    cli = MongoClient(uri, serverSelectionTimeoutMS=5000)
    db = cli[dbname]
    rng = random.Random(seed)
    try:
        barrier.wait(timeout=10)          # 两个线程对齐到同一时刻再发
        out[idx] = settle_core.settle(db, name, template, version, rng=rng)
    except Exception as e:                 # noqa: BLE001
        out[idx] = (500, {"ok": False, "code": "INTERNAL", "msg": repr(e)})
    finally:
        cli.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uri", default=URI)
    ap.add_argument("--db", default=DBNAME)
    ap.add_argument("--name", default="影歌")
    ap.add_argument("--template", default="T_MAGE_WEAPON_03")
    a = ap.parse_args()

    cli = MongoClient(a.uri, serverSelectionTimeoutMS=5000)
    db = cli[a.db]
    doc = db.characters.find_one({"name": a.name}, {"_id": 0})
    if not doc:
        print("404 CHAR_NOT_FOUND:", a.name)
        return
    v, gold0, power0, inv0 = doc["version"], doc["gold"], doc["stats"]["power"], len(doc["inventory"])
    print("== 改之前 ==")
    print("  %s  gold=%d power=%d inventory=%d version=%d" % (a.name, gold0, power0, inv0, v))

    barrier = threading.Barrier(2)
    out = [None, None]
    th = [threading.Thread(target=worker, args=(a.name, a.template, v, 100 + i, barrier, out, i, a.uri, a.db))
          for i in range(2)]
    for t in th:
        t.start()
    for t in th:
        t.join(15)

    print("\n== 两个「浏览器窗口」用同一个 version=%d 同时结算 ==" % v)
    for tag, (st, payload) in zip(("窗口A", "窗口B"), out):
        print("  %s  HTTP %d  %s" % (tag, st, json.dumps(payload, ensure_ascii=False)))
    codes = sorted(st for st, _ in out)
    ok_ = codes == [200, 409]
    print("  => %s" % ("通过：一个 200、一个 409 VERSION_CONFLICT，只有一笔成功"
                       if ok_ else "!!! 未通过：结果 = %s" % codes))

    after = db.characters.find_one({"name": a.name}, {"_id": 0})
    print("\n== 改之后 ==")
    print("  %s  gold=%d（-%d） power=%d inventory=%d version=%d（+%d）"
          % (a.name, after["gold"], gold0 - after["gold"], after["stats"]["power"],
             len(after["inventory"]), after["version"], after["version"] - v))
    only_one = (after["version"] - v == 1 and len(after["inventory"]) - inv0 == 1
                and gold0 - after["gold"] > 0)
    print("  => %s" % ("只扣了一次钱、只多了一件、version 只 +1" if only_one else "!!! 状态不对，检查"))

    # 对照：不用 version 条件的写法（失败的那一方如果直接 update 会怎样）
    stale = db.characters.update_one({"name": a.name, "version": v}, {"$set": {"_stale_probe": 1}})
    print("\n== 对照：拿着过期 version=%d 直接 update_one（没有 version 条件会覆盖别人）==" % v)
    print("  matched_count=%d  —— 版本不匹配时 0 命中，写不进去；这就是乐观锁" % stale.matched_count)
    cli.close()


if __name__ == "__main__":
    main()
