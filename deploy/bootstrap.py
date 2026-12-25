#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Docker 容器启动引导（deploy/bootstrap.py）

做三件事，全部幂等：
  1) 等 MongoDB 就绪（容器编排里 depends_on 健康检查之外再加一道保险，最多等 90s）
  2) 库为空（characters 0 条）或 FORCE_REINIT=1 时：
        data/load_pymongo.py --drop  ->  db/indexes.py
     否则跳过导入，只补建缺失索引（create_index 幂等）
  3) 打印库内摘要供 docker compose logs 查看

环境变量（docker-compose.yml 已写好默认值）：
  MONGO_URI      默认 mongodb://mongo:27017
  MONGO_DB       默认 game
  FORCE_REINIT   默认 0；设为 1 时每次启动都重新导入全部数据
  MONGO_WAIT_SEC 默认 90
"""
import os
import subprocess
import sys
import time

from pymongo import MongoClient
from pymongo.errors import PyMongoError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URI = os.environ.get("MONGO_URI", "mongodb://mongo:27017")
DB_NAME = os.environ.get("MONGO_DB", "game")
FORCE = os.environ.get("FORCE_REINIT", "0") == "1"
WAIT_SEC = int(os.environ.get("MONGO_WAIT_SEC", "90"))


def wait_for_mongo():
    deadline = time.time() + WAIT_SEC
    last = None
    while time.time() < deadline:
        try:
            client = MongoClient(URI, serverSelectionTimeoutMS=2000)
            client.admin.command("ping")
            print("[bootstrap] MongoDB ready at %s" % (client.address,), flush=True)
            return client
        except PyMongoError as exc:
            last = exc
            time.sleep(1)
    print("[bootstrap] MongoDB not reachable (%s) after %ss: %r" % (URI, WAIT_SEC, last),
          file=sys.stderr, flush=True)
    sys.exit(1)


def run(script, *args):
    cmd = [sys.executable, os.path.join(ROOT, script)] + list(args)
    print("[bootstrap] $ python3 %s %s" % (script, " ".join(args)), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT)


def main():
    client = wait_for_mongo()
    db = client[DB_NAME]
    n_char = db.characters.count_documents({})

    if n_char == 0 or FORCE:
        if FORCE:
            print("[bootstrap] FORCE_REINIT=1 -> re-import dataset", flush=True)
        else:
            print("[bootstrap] database %s is empty -> import dataset + build indexes" % DB_NAME, flush=True)
        run("data/load_pymongo.py", "--drop", "--uri", URI, "--db", DB_NAME)
        run("db/indexes.py", "--uri", URI, "--db", DB_NAME)
    else:
        print("[bootstrap] database %s already has %d characters -> skip import" % (DB_NAME, n_char), flush=True)
        print("[bootstrap] (reset: docker compose down -v, or docker compose up -d with FORCE_REINIT=1)", flush=True)
        # 幂等补建索引（万一有人删了某个索引）
        run("db/indexes.py", "--uri", URI, "--db", DB_NAME)

    yg = db.characters.find_one({"name": "影歌"}, {"_id": 0, "version": 1, "stats": 1, "gold": 1})
    if yg:
        print("[bootstrap] 影歌 version=%s power=%s gold=%s"
              % (yg.get("version"), (yg.get("stats") or {}).get("power"), yg.get("gold")), flush=True)
    print("[bootstrap] counts characters=%d item_templates=%d battle_logs=%d"
          % (db.characters.count_documents({}),
             db.item_templates.count_documents({}),
             db.battle_logs.count_documents({})), flush=True)
    client.close()


if __name__ == "__main__":
    main()
