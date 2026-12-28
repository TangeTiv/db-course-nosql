# Docker 运行与测试说明（组员版）

> 目标：**不装虚拟机、不装 MongoDB、不装 Python**，只要 Docker 就能在本机把整个系统跑起来（MongoDB 8.0 + B/S 网关 + 演示页面）。
> 适用：组员自测、改代码、答辩前演练。正式答辩仍可用 VM 那套（同一份代码、同一端口、同一契约 v1.1），两者等价。
> 维护：TangeTiv · 2026-12-25

---

## 0. 前置条件

1. 安装并**启动 Docker Desktop**（Windows / macOS）或 Docker Engine（Linux）。看到右下角小鲸鱼变绿即可。
2. 不需要 Python、不需要 `pip install`、不需要本机有 MongoDB。
3. 确认命令行里 `docker compose version` 有输出（Docker Desktop 自带）。
4. 8080 端口空闲（如果开着答辩 VM 的网关，先把 VM 的网关停掉，或见 §6 改端口）。

---

## 1. 三条命令跑起来

仓库根目录（有 `docker-compose.yml` 的那层）：

```bash
git clone https://github.com/TangeTiv/db-course-nosql.git
cd db-course-nosql
docker compose up -d --build
```

首次启动会做这几件事，**约 1–3 分钟**（取决于拉镜像速度）：

| 步骤 | 做什么 | 看哪 |
| :--- | :--- | :--- |
| 1 | 拉 `mongo:8.0`、构建 `python:3.12-slim` 应用镜像（装 `pymongo`） | `docker compose ps` 里 `game-app` 先 `created` |
| 2 | `mongo` 健康检查通过（`mongosh` ping） | `game-mongo` 变 `healthy` |
| 3 | `app` 启动引导 `deploy/bootstrap.py`：等 MongoDB → 发现空库 → 导入 `data/*.jsonl`（500 角色 / 50 模板 / 50,000 日志）→ 建 5 个索引 | `docker compose logs app` 看到 `[bootstrap] database game is empty -> import dataset + build indexes` |
| 4 | 起网关 `web/server.py`（**live 模式**，不带 `--mock`） | 日志 `[entry]` 之后监听 8080 |

然后浏览器打开：**http://127.0.0.1:8080**（不要写 `localhost`，契约红线）。
顶部徽章应为绿色 **「实时数据 · MongoDB」**；默认角色「影歌」应为 **战力 7,308 / 金币 12,800 / 12 件 / version 12**。

> 数据存在 Docker 卷 `game-console_mongo_data` 里。**第二次启动不会重新导入**（日志会写 `already has 500 characters -> skip import`），改过的数据会保留。

---

## 2. 确认服务正常（30 秒）

```bash
docker compose ps
```

期望两行都是 `Up ... (healthy)`：`game-mongo`、`game-app`。

```bash
docker compose logs --tail=25 app
```

期望包含：

```
[bootstrap] MongoDB ready at 172.x.x.x:27017
[bootstrap] database game is empty -> import dataset + build indexes
[bootstrap] 影歌 version=12 power=7308 gold=12800
[bootstrap] counts characters=500 item_templates=50 battle_logs=50000
```

（`battle_logs` 过一分钟会被 TTL 索引删掉 30 天前的日志，数字变小是正常的，不是 bug。）

健康检查：

```bash
curl -s http://127.0.0.1:8080/api/health
```

期望 `"mode":"live"`、`"contract":"v1.1"`、`"mock":false`、`"backend":"真实后端：进程内调用 server/api_query.py"`。

---

## 3. 自动测试：一条命令 48 项

**方式 A（本机有 Python 3，任意终端）：**

```bash
python tests/test_e2e.py
```

现在默认打 `http://127.0.0.1:8080`（Docker 用法）。
**方式 B（本机没装 Python，进容器跑）：**

```bash
docker compose exec app python3 tests/test_e2e.py
```

期望最后一行：

```
===== 汇总：48 项，通过 48，失败 0 =====
```

（「小七金币足够，跳过 GOLD_NOT_ENOUGH 分支」是条件跳过，不算失败。）

脚本会覆盖：服务健康 / F1 面板 / F2 `arrayFilters` 定位更新 / 4 类错误码 / discard 删除 / F5 单文档原子 + F6 乐观锁 409 / F3 聚合 / F7 日志 / 满仓 409 / 目录穿越防护。
**⚠️ 它会真的改库**（影歌的 version、耐久、金币、背包会变）。**跑完看 §5 复位**，否则别人再跑 T2 会对不上。

> 只读核对数据/索引（不改库），用容器里的 pymongo：

```bash
docker compose exec app python3 -c "
import os
from pymongo import MongoClient
d = MongoClient(os.environ['MONGO_URI'])[os.environ['MONGO_DB']]
y = d.characters.find_one({'name':'影歌'})
print('影歌', y['version'], y['stats']['power'], y['gold'], len(y['inventory']))
print('counts', d.characters.count_documents({}), d.item_templates.count_documents({}), d.battle_logs.count_documents({}))
print('idx', [i['name'] for i in d.characters.list_indexes()], [i['name'] for i in d.battle_logs.list_indexes()])
"
```

期望：`影歌 12 7308 12800 12`；`counts 500 50 N`；`idx` 含 `u_name / ix_inv_instance / ix_inv_affix_key` 与 `ttl_ts_30d / ix_player_ts`。

---

## 4. 页面手工验收（90 秒，复制 `web/demo.md` 的流程）

打开 http://127.0.0.1:8080 （从干净态开始）：

| # | 操作 | 应看到 |
| :- | :--- | :--- |
| 1 | 看右上角徽章 | 绿色「实时数据 · MongoDB」 |
| 2 | 默认「影歌」 | 战力 **7,308**，金币 12,800，攻 590 防 584，背包 **12/24**，version 12 |
| 3 | 先开验收模式（页脚「验收模式 · 关」→「开」或 `?qa=1`），在「验收工具」卡「耐久调整（F2 验收）」选 `it_70251` 点 `−1` | 耐久 87→**86**，战力仍 7,308，version **13**（玩家视图里耐久只读） |
| 4 | 点 `it_45625` 的「删除」→ 变「确认删除？」→ 再点一次 | 背包 **11 件**，战力 **6,752**，version **14** |
| 5 | 点「验收工具」卡「并发结算 ×2（验收）」 | 一条 **200**（金币 10,200 / 战力 **7,138** / 12 件 / version 15）、一条 **409 VERSION_CONFLICT** |
| 6 | 滚到「职业战力统计」 | 三职业人数 170/168/162；mage 均值变成约 **6,771.6**（影歌被改过，证明是实时聚合） |
| 7 | 滚到「战斗日志」 | 最新三条倒序：结算 / 删除 / 强化 |
| 8 | 切「冰痕」点结算 | **409 INVENTORY_FULL**（24/24 满仓） |
| 9 | 切「阿-木」；再输入「不存在的人」读取 | 阿-木 1 件正常；不存在的角色 404 错误态 + 可重试 |

每个数字都能对应右下角「接口调用流水」里的一条请求 —— 前端不连库、不编数。

也可以只跑特色操作脚本（都在 app 容器里，环境变量已指向 `mongo:27017`）：

```bash
docker compose exec app python3 db/F1_read.py
docker compose exec app python3 db/F2_arrayFilters.py
docker compose exec app python3 db/F3_power.py
docker compose exec app python3 db/F4_polymorphic.py
docker compose exec app python3 db/F5_settle.py
docker compose exec app python3 db/F6_optimistic.py
```

（F2/F4/F5/F6 会改库，跑完记得 §5 复位。）

---

## 5. 复位到干净初态（测完/演示前必做）

任选一种：

```bash
# 方式一：容器内重导 + 重建索引（约 10 秒，再等 60~75 秒 TTL 生效）
docker compose exec app python3 data/load_pymongo.py --drop
docker compose exec app python3 db/indexes.py

# 方式二：删数据卷，让下次启动自动重导（更彻底）
docker compose down -v
docker compose up -d --build
```

复位后确认（只读）：影歌 `version=12 / power=7308 / gold=12800 / inventory=12`，`it_70251` 耐久 87；5 个索引 + 2 个 `_id_` 全在。
`battle_logs` 数量不是 50,000 是正常现象（TTL 在删 30 天前的日志）。

---

## 6. 常用命令与排查

| 需求 | 命令 |
| :--- | :--- |
| 看服务状态 | `docker compose ps` |
| 看应用日志（跟实时） | `docker compose logs -f app` |
| 看 MongoDB 日志 | `docker compose logs --tail=50 mongo` |
| 停掉（保留数据） | `docker compose down` |
| 停掉并清空数据 | `docker compose down -v` |
| 强制重新导入一次 | `docker compose down` 后 `FORCE_REINIT=1 docker compose up -d --build`（或直接 `docker compose exec app python3 data/load_pymongo.py --drop && docker compose exec app python3 db/indexes.py`） |
| 进容器 | `docker compose exec app sh` |
| 改端口（8080 被占） | 编辑 `docker-compose.yml` 的 `ports`：`"8081:8080"`，然后 `docker compose up -d`，页面改开 `http://127.0.0.1:8081` |

| 现象 | 原因 | 处理 |
| :--- | :--- | :--- |
| `Cannot connect to the Docker daemon` | Docker Desktop 没启动 | 打开 Docker Desktop，等鲸鱼变绿再重试 |
| 构建报 `docker-credential-desktop: executable file not found` | Git Bash 的 PATH 没带 Docker Desktop 的 bin | 换 PowerShell / Docker Desktop 终端执行；或把 `C:\Users\<你>\AppData\Local\Programs\DockerDesktop\resources\bin` 加进 PATH |
| 拉镜像超时 / `TLS handshake` | 网络到 Docker Hub 不稳 | 重试 `docker compose pull`；或在 Docker Desktop 配国内镜像源 |
| 页面打不开 / 8080 无响应 | `app` 还在初始化，或端口冲突 | `docker compose ps` 看 `game-app` 是否 healthy；`docker compose logs app`；端口冲突见上面改 8081 |
| 徽章是金色「MOCK 演示数据」 | 有人改成 `--mock` 启动或没加载 `server/api_query.py` | 正常 compose 不该出现；看 `/api/health` 的 `mode/backend`，`docker compose logs app` 里应有 `live` |
| 跑完测试后影歌 version 不是 12 | 之前有人跑过测试没复位 | 按 §5 复位 |
| `battle_logs` 不是 50000 | TTL 自动删 30 天前日志 | 正常；报告写「导入 50,000，TTL 后现存 N」 |
| 改了代码页面没变化 | 镜像里的代码是构建时拷进去的 | 重新 `docker compose up -d --build` |

---

## 7. 它是怎么搭的（答辩/老师问起可讲）

```
浏览器（宿主机: 任意浏览器）
   │  HTTP :8080
   ▼
[ container: game-app ]  python:3.12-slim (Linux)
   ├─ deploy/docker-entrypoint.sh → deploy/bootstrap.py（等库 / 首次导入 / 建索引）
   └─ web/server.py :8080（静态页面 + 6 个业务接口，进程内调用 server/api_query.py）
   │  mongodb://mongo:27017（Docker 内部网络，不对宿主机暴露 27017）
   ▼
[ container: game-mongo ]  mongo:8.0
   └─ /data/db ← 命名卷 game-console_mongo_data
```

- 服务端是 **Linux 容器**（`python:3.12-slim`），客户端是宿主机浏览器，B/S 架构、代码与 VM 部署完全同一套。
- 只有 8080 映射到宿主机；MongoDB 只在 compose 内部网络可达（想在本机连 27017 调试，取消 `docker-compose.yml` 里 `ports` 那两行注释）。
- 镜像构建上下文由 `.dockerignore` 过滤掉 `.git`、`.workbuddy`、`report/`、`SYNC/` 等，不进镜像。
- **与 VM 的关系**：VM（`192.168.174.130`）那套用来演示"客户端与服务端独立 IP"（浏览器在宿主机、服务端在 VM）；Docker 这套是给组员**本机开发/自测**用的，数据、接口、前端、契约 v1.1 完全相同。如果要用 Docker 演示"独立 IP"，把 compose 跑在另一台 Linux 机器/服务器上，用那台机器的 `IP:8080` 访问即可。

---

## 8. 组员最小验收清单（贴群里）

1. `git pull`
2. `docker compose up -d --build`
3. `docker compose ps` → 两个容器都 `healthy`
4. 浏览器开 `http://127.0.0.1:8080` → 绿徽、影歌 7,308 / 12 件 / v12
5. `python tests/test_e2e.py` 或 `docker compose exec app python3 tests/test_e2e.py` → `48 项，通过 48，失败 0`
6. 复位：`docker compose exec app python3 data/load_pymongo.py --drop && docker compose exec app python3 db/indexes.py`
7. 把第 5 步的最后一行截图发群里（证明你跑通了）

---

## 9. 实测记录（2026-12-25）

Windows 11 + Docker Desktop（Engine 29.9.3）实测：

- `docker compose up -d --build`：拉取 `mongo:8.0` + 构建 `game-console-app` 成功，`game-mongo` / `game-app` 均 `healthy`。
- 首次启动日志：导入 500 角色 / 50 模板 / 50,000 日志 → 建 5 个索引 → `[bootstrap] 影歌 version=12 power=7308 gold=12800`。
- `curl http://127.0.0.1:8080/api/health` → `mode=live`、`contract=v1.1`。
- `docker compose exec app python3 tests/test_e2e.py` → `48 项，通过 48，失败 0`。
- 复位后核对：影歌 `v12 / 7308 / 12800 / 12 件 / it_70251 耐久 87`；索引 7 条（含 `_id_`）。
- `docker compose restart app`：日志显示跳过导入（已有 500 角色），数秒内恢复 live。
