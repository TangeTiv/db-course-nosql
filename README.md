# db-course-nosql

《数据库系统原理》课程设计 **第二段（NoSQL / 40 分）** —— 游戏角色装备系统 · MongoDB

> 场景：MMORPG 角色资产系统。玩家背包里是**装备实例**（强化等级 / 耐久 / 随机词条），
> 装备定义来自共享的**模板库**，另有**副本结算**与**战斗日志**。
> 核心论证：装备面板是"整体读、整体写"的聚合根，这正是文档模型的形状。

## 快速开始（Docker，组员本机不用虚拟机）

需要 Docker Desktop（或 Docker Engine + compose）。**不装 Python / MongoDB / 虚拟机**：

```bash
docker compose up -d --build      # 首次约 1–3 分钟：拉 mongo:8.0 + 构建镜像 + 自动导入 500/50/50000 数据 + 建 5 个索引
```

浏览器打开 **http://127.0.0.1:8080**（顶部绿色「实时数据 · MongoDB」即 live 模式）。
自检：`python tests/test_e2e.py`（或没 Python 时 `docker compose exec app python3 tests/test_e2e.py`）→ 期望 `48 项，通过 48，失败 0`。
**测完要复位**：`docker compose exec app python3 data/load_pymongo.py --drop && docker compose exec app python3 db/indexes.py`。

完整的部署、测试、复位、排查见 **`deploy/Docker说明.md`**。
正式答辩仍用 VM 那套（`192.168.174.130`，客户端与服务端独立 IP），代码/端口/契约 v1.1 完全一致。

## 三个人与各自的地盘

| 人 | 账号 | 模块 | 目录 |
| :--- | :--- | :--- | :--- |
| 谭威 | `TangeTiv` | M1 文档模型 / 数据生成 / 索引 / 写入路径 | `docs/` `data/` `db/` |
| 乙 | `y-huang-88` | M2 查询 / 聚合 / 接口封装 | `query/` `server/` `db/F1,F3,F4` |
| 丙 | `sa2360` | M3 B/S 客户端 / 演示台 | `web/` |

**动手前先读根目录的 `00_选题与分工_两周计划.md`**，尤其是 §4.5「各自的编程 Agent 同步提示词」——
每次开新会话先把公共上下文块发给你自己的 Agent，收工前发同步指令。这不是形式，是防止三个人各自发明一套字段名。

## 目录

```
docs/    接口契约.md（第 1 天定死，改动三人当面）  数据模型.md
data/    gen_chars.py（数据生成，产出物不进库）
db/      F1..F6 特色操作脚本   indexes.py   settle_core.py   关系库对照.md
deploy/  Docker说明.md · 客户端说明.md · Docker 启动引导 bootstrap.py
query/   explain_report.md（建索引前后 executionStats 对照）
server/  api_query.py（M2 写的查询接口层）
web/     server.py index.html app.js style.css（M3 写的 B/S 客户端）
report/  最终报告.md  答辩20问.md
SYNC/    每日收工同步记录（Agent 输出 5 段，贴这里一份）
```

## 分支

- `main` 只在三人当面验收后合，**不要直接 push**
- 各人推自己的：`dev/TangeTiv` / `dev/y-huang-88` / `dev/sa2360`
- commit message：`<模块> <做了什么>`，例如 `db F2 arrayFilters 定位更新跑通`

## 硬约束（违反即白做）

1. 只用 **MongoDB** 一款 NoSQL，不加第二个
2. 不用开源项目代码；官方 Driver + 自建数据集可以，业务代码自己写
3. 服务端 **Linux**（Ubuntu VM `192.168.174.130`），客户端与服务端**独立 IP**，**B/S** 访问
4. 必须体现 **NoSQL 特色操作**（F1–F6），只做 CRUD = 没做
5. 三个人都要能讲，禁止一人全包
