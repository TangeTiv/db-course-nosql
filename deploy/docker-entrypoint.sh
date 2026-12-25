#!/bin/sh
# 容器入口：先做数据引导（等库 / 空库初始化 / 建索引），再起 B/S 网关。
# 必须用 exec，让 server.py 成为 PID 1 的前台进程，docker stop 才能收到信号正常退出。
set -eu

echo "[entry] MONGO_URI=${MONGO_URI:-mongodb://mongo:27017} MONGO_DB=${MONGO_DB:-game}"
python3 deploy/bootstrap.py

exec python3 web/server.py --host 0.0.0.0 --port "${PORT:-8080}"
