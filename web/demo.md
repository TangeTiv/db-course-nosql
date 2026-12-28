# M3 演示与答辩手册（B/S 客户端 · `web/`）

> 归属：**sa2360（丙）· M3**｜更新：2026-12-28（画风 B「像素行囊」上线）｜接口契约 **v1.1（6 个接口）**
> 这个目录只做一件事：**让浏览器把 `/api/*` 返回的数据看得懂、演得出**。页面不连 MongoDB。
> v1.1 变更：新增「删除」→ `POST /api/char/<name>/discard`；`enhance` 响应带回 `version`（所有写操作 +1）；满仓改 `409 INVENTORY_FULL`。
> 12-28 晚 · **画风 B「像素行囊」（16-bit JRPG）**：页面整套换皮——梅紫格纹底 + 奶油窗格 + 硬投影 + 宋体点阵字，行囊是 **24 格像素背包**（32×32 像素装备图标、像素职业头像），按钮是方块键。同时修掉三个「不像游戏」的点：**耐久只读**（每张卡片的 ±1 按钮取消，F2 改到验收模式的「耐久调整（F2 验收）」）、**战力去掉进度条**（战力没上限，只留大数字 + 攻/防分项）、**头像换成像素职业头像**（法师紫尖帽 / 战士红缨盔 / 刺客绿兜帽）。
> 更早的 12-28 回归仍保留：「并发结算 ×2（验收）」默认隐藏、放进虚线「验收工具」卡（页脚「验收模式 · 关」或 `?qa=1` 才显示）；`v12` 版本徽章；角色下拉默认展开当前职业组；满仓 / 金币不足警示态；并发结果单列两行；按钮统一叫「确认结算」。

---

## 1. 启动（30 秒能跑起来）

所有命令都在**仓库根目录**执行。只依赖 Python 3 标准库——**不用 pip、不用装框架**。

| 场景 | 命令 | 说明 |
| :--- | :--- | :--- |
| **MOCK 模式**（今天/不等 M2） | `python3 web/server.py --mock` | 不连库，内存假后端；页面顶部会显示「MOCK 演示数据」 |
| 同上（契约 §5 写法） | `MOCK=1 python3 web/server.py` | Git Bash / Linux 可用；Windows cmd 用 `--mock` 更稳 |
| **真实模式**（M2 就绪后） | `python3 web/server.py` | 自动加载 `server/api_query.py`；找不到会自动降级 MOCK **并在页面顶部说明原因** |
| 反代模式（M2 独立 HTTP 服务） | `API_UPSTREAM=http://127.0.0.1:8001 python3 web/server.py` | 把 `/api/*` 原样转发给 M2 |
| 换端口 / 指定监听 | `python3 web/server.py --port 8081 --host 0.0.0.0` | 默认 `0.0.0.0:8080` |

- 本机（Windows）自测：`python web\server.py --mock` → 浏览器开 `http://127.0.0.1:8080`
- 正式演示：服务端跑在 **Ubuntu VM `192.168.174.130:8080`**，宿主机浏览器访问 `http://192.168.174.130:8080`
- 自检：`curl -s http://127.0.0.1:8080/api/health`（会返回 `mode: mock / mock-fallback / live`）
- **任何地方不写 `localhost`**（契约红线；本机会先试 IPv6）

---

## 2. 文件清单（谁写了什么）

| 文件 | 作用 | 答辩被问到时指这里 |
| :--- | :--- | :--- |
| `web/server.py` | **网关**：静态服务（白名单 + 目录穿越防护）+ `/api/*` 6 个契约接口路由（另加页面自检 `/api/health`、角色选择器 `/api/characters`）+ 参数校验 + 后端适配（MOCK / 进程内 `api_query.py` / HTTP 反代） | 「为什么用 `http.server`」「目录穿越怎么防」「路由在哪」 |
| `web/index.html` | 页面骨架：角色选择条、角色面板、行囊（24 格像素背包）、副本结算、验收工具（默认隐藏）、接口流水、职业统计、战斗日志 | 无框架、无 CDN、无外链资源 |
| `web/style.css` | 画风 B「像素行囊」：梅紫格纹底 + 奶油窗格 + 硬投影 + 方块键，`prefers-reduced-motion` / 980px·620px 响应式 | 「样式哪来的」→ 自己写的，没引库 |
| `web/app.js` | 全部交互：`fetch /api/*`、渲染（像素图标 / 头像 SVG 在 `SLOT_ICON` / `AVATAR_SVG`）、删除（点两下确认）、错误态、接口流水；F2 耐久调整与并发结算只在验收模式 | 「前端连库吗」→ 不连，只 fetch |
| `web/catalog.js` | **静态只读模板目录**（50 条 `item_templates` 的 id/名字/价格/基础战力）→ 结算下拉框用 | 「下拉框的模板哪来的」→ 见 §4-Q1 |
| `web/mock_backend.py` | MOCK 专用的内存后端：在内存里按契约 v1.1 语义实现 6 个接口（含 discard、`409 INVENTORY_FULL`、404/409/并发锁） | 「MOCK 怎么保证和真库一致」 |
| `web/mock_data.json` | MOCK 数据：从 `data/gen_chars.py` **真实输出**抽取，不是手写假数 | 同上 |
| `web/build_mock_data.py` | 生成 `mock_data.json` 与 `catalog.js` 的小工具 | 可复现：`python data/gen_chars.py && python web/build_mock_data.py` |
| `web/demo.md` | 本文件：90 秒演示脚本 + 4 个必答题 + 排障 | —— |
| `deploy/客户端说明.md` | 部署/防火墙/联调/兜底（运维口径） | 「宿主机怎么连上 VM 的 8080」 |

---

## 3. 90 秒演示脚本（照着点就行）

> 演示前先开好一个终端：`python3 web/server.py --mock`（或真实模式），浏览器打开 `http://192.168.174.130:8080`。
> 页面顶部徽章：金色 **MOCK 演示数据** / 绿色 **实时数据 · MongoDB** —— 先确认是哪种，别讲错。

| 时间 | 你点什么 | 你嘴上说什么（关键数字都在屏幕上） |
| :--- | :--- | :--- |
| **0–8s** | 指浏览器地址栏，再指顶部徽章 | 「服务端在 Ubuntu 24.04 虚拟机 192.168.174.130 的 8080 端口，浏览器跑在宿主机——B/S 访问、两侧独立 IP。`web/server.py` 只用 Python 标准库，没装任何框架。」 |
| **8–22s** | 点快捷「影歌」→ 右侧**接口调用流水**出现 `GET /api/char/影歌 200` | 「一次请求拿到整套面板：法师 Lv47、**12 件装备**、战力 **7308**、名字旁的 **v12** 徽章就是 `version`。关系库要做到同一次读得 `character / inventory / item_instance / affix` 四表 JOIN 再行转列；文档模型一次 `findOne` 就够。」 |
| **22–38s** | 先点页脚 **「验收模式 · 关」**（变「开」，或地址后加 `?qa=1`）→ 右侧出现虚线**「验收工具」**卡 → 在 **「耐久调整（F2 验收）」** 下拉选 `秘银法杖` → 点 `−1` | 「只改那一件的耐久：`updateOne` + `arrayFilters: [{\"e.instance_id\": \"…\"}]`，按**元素自己的条件**定位，不是 `$set: {\"inventory.2.durability\": 86}`——按下标硬指，背包一重排就改错东西。耐久变了**战力 7308 不变**；v1.1 所有写操作 version+1，**面板徽章 v12 → v13**，toast 也写着 `version 12 → 13`。玩家界面里耐久只读、没有 ± 按钮——这个入口只在验收模式出现。」 |
| **38–52s** | 点 `it_45625` 秘银法杖的 **「删除」→ 按钮变「确认删除？」→ 再点一下** | 「v1.1 新增的删除：`POST /api/char/影歌/discard` 带 `{instance_id, version: 13}` → 200：**11 件、战力 7308→6752（−556）、version 14**。一条 `findOneAndUpdate` 同时 `$pull inventory` + **重算 `stats`** + version+1——删装备会掉战力，忘了重算就是'11 件却还挂着 12 件的战力'。」 |
| **52–70s** | 验收模式已经开着（22–38s 开的），直接点右侧「验收工具」卡里的 **「并发结算 ×2（验收）」**（这按钮只给验收看，玩家界面没有） | 「同一个 version 14 同时发两次结算：**A：200 OK**——金币 12800→**10200**、战力 6752→**7138**（+386）、行囊 11→**12**、version 15；**B：409 VERSION_CONFLICT**。一条 `findOneAndUpdate` 带 version 条件，单文档原子，不加锁、不开事务。」 |
| **70–82s** | 滚到下方 F3 职业统计 + F7 战斗日志 | 「职业均值（avg **7377.6 / 7150.5 / 6772.6**）是后端 `$match → $unwind → $group` 聚合出来的，前端只画成表格；日志按 `ts` 倒序取，`ts` 上 TTL 索引 30 天自动过期，不用定时任务。」 |
| **82–90s** | 指右下「接口调用流水」 | 「页面每个数字都对应右边一条 `/api` 请求的响应——前端不连库、不编数。我的部分讲完了。」 |

**可选加分演示（时间够再演）**：

- 角色选择器：点输入框右侧 **▾** → 下拉按职业分组（默认展开**当前角色**那一组），可按名字搜（MOCK 4 人 / 真实库 500 人）→ 点名字直接切角色。
- 行囊 24 格像素背包：影歌 12 件 + 12 个「空格」（≥8 件补满 24 格，空格一眼可数）→ 切「冰痕」**24 格全满、一个空格都没有**；切「阿-木」只显示 1 件 + 补齐本行空格。窄屏（≤620px）自动两列、不再补空格。
- 像素贴图全部是 `app.js` 里的 SVG 字符串：`SLOT_ICON`（武器/护甲/头盔/战靴/戒指 5 个 32×32 图标）与 `AVATAR_SVG`（法师 / 战士 / 刺客 3 个 20×20 像素头像），`shape-rendering="crispEdges"` 保证硬边不糊——零图片文件、零外链。
- 切「阿-木」（名字带连字符 `-`）→ 面板正常 → 证明 URL 编码路由通；它**只有 1 件装备**（单件边界）。
- 切「冰痕」（24 格满仓）→ 标题栏写 `24 / 24 格`、面板「行囊 24 / 24」标红 → 主按钮变成警示态 **「确认结算（背包已满）」** → 点它 → **409 `INVENTORY_FULL`**（v1.1 正式错误码）→ 点某一件「删除」两下腾格（23 / 24，空格补 1 个）→ 按钮恢复「确认结算」→ 再结算 200。
- 删除两段式确认：点第一下只上膛（文案变「确认删除？」），4 秒内再点同一件才真删；点别处或超时自动取消——防答辩现场误删。
- 结算下拉框只列本职业 + `any` 模板（`compatibleTemplates`），UI 不会发出错职业模板；若 curl 硬发 → `400 BAD_PARAM`（v1.1 补的校验）。
- 点装备清单上方**槽位筛选**（武器 = 2 件）→ 纯前端过滤、**流水不新增请求** → 为「现场加筛选」那道题做铺垫。
- 切「小七」→ 多点几次结算把金币花光 → 主按钮变「确认结算（金币不足）」→ 再点 → `409 GOLD_NOT_ENOUGH`。
- 输入一个不存在的名字 → 404 `CHAR_NOT_FOUND` 错误态 + 一键重试恢复。

---

## 4. 必答 4 问（答辩「三句话卡片」+ 展开）

### Q1：页面数据怎么来的？
> ① 前端**不连数据库、不 import pymongo**，只 `fetch('/api/…')`；所有业务数字都来自接口响应，右侧「接口调用流水」能逐条对。
> ② 路由在 `web/server.py` 的 `_handle_api()`：按契约 v1.1 的 6 条路径分发（含 `discard`），**先校验参数**（`_read_json_body` + 各字段检查），再交给后端适配层。
> ③ 结算下拉框的模板清单来自 `catalog.js`（50 条 `item_templates` 的只读静态目录，只用于展示预览）；**真正扣多少钱、加多少战力以 `POST /settle` 的响应为准**，前端不参与计算。

### Q2：为什么用 `http.server` 不用框架？
> ① VM 只有 `python3`、没有 `pip3`、磁盘只剩 ~600MB——Flask/FastAPI 装不上也不该装。
> ② 标准库 `ThreadingHTTPServer` + `json` + `urllib` 足够扛 3 人演示，**零第三方依赖**：任何有 python3 的机器 `python3 web/server.py` 就能起。
> ③ 代码量小反而好讲：静态白名单、目录穿越防护、请求体上限、405/500 兜底都在 `web/server.py` 里一眼能看到（`_handle_static` / `_read_json_body`）。

### Q3：战力那个数字是前端算的还是后端算的？
> ① **后端的**。`GET /api/char/<name>` 的 `stats.power`（如 7308）和 `GET /api/class/stats` 的 `avg_power / max_power` 都是后端聚合结果。
> ② 前端只做**格式化**（千分位、保留 1 位小数）；战力**没有上限、不画进度条**（原先 10000 满格的条会误导成「战力封顶」），只显示大数字 + 攻击 / 防御分项。
> ③ 结算后战力直接取响应里的 `power`（7694），前端连加法都不做；旁边 `+386` 只是「新值 − 旧值」的提示差值。

### Q4：老师现场说「加一个按职业筛选」，你改哪里？
> ① 如果指**页面上的筛选**：槽位筛选已经做了现成模式——`web/app.js` 里 `state.slotFilter` + `renderInventory()` 加 `#inv-filter` 按钮，照抄成「职业/槽位」筛选约 **15–20 行**，只动 `web/index.html` + `web/app.js`，**后端零改动**，也不发新请求。
> ② 如果指**按职业筛统计**：`GET /api/class/stats` 本来就按 `class` 返回三条，`loadClassStats()` 里加一行 `filter(r => r.class === x)` 约 5 行；要是想让**后端**支持 `?class=mage` 过滤，那属于契约变更——需三人当面确认、升版本号，M2 在 `api_query` 加一个 query 参数即可，网关会自动把 query 透传。
> ③ 所以答案是：**前端筛选只改 `app.js`（+`index.html` 一组按钮）；要后端过滤才动契约和 M2。**

### 加分题：目录穿越防护在哪？
`web/server.py` → `_handle_static()`，四层：① 拒 `\x00` / `\` / `..` / 隐藏文件；② 只允许 `web/` 下**一层**文件名；③ 扩展名白名单（只放行 `.html/.css/.js/.svg/.png/.ico`，`.py/.json/.md` 一律 404）；④ `os.path.realpath()` 后确认父目录就是 `WEB_DIR`。实测 `/%2e%2e/server/api_query.py`、`/mock_backend.py`、`/mock_data.json` 全部 404。

---

## 5. 与 M2 的真实后端对接（`server/api_query.py`）

`web/server.py` 的 `resolve_backend()` 按顺序选后端：

1. `--mock` / `MOCK=1` → 内存 MOCK（`mock_backend.py`）
2. `API_UPSTREAM=...` → HTTP 反代（`UpstreamBackend`）
3. 存在 `server/api_query.py` → 进程内加载（`ModuleBackend`）
4. 都没有 → **自动降级 MOCK**，`/api/health` 的 `mode = "mock-fallback"`，页面顶部横幅写明原因

**M2 二选一即可，我们这边不用改代码：**

- **方案 A（推荐，进程内）**：`server/api_query.py` 暴露 `handle_api(method, path, query, body) -> (http_status, payload)`
  - `method`：`"GET"` / `"POST"`；`path`：URL 解码后的完整路径（如 `/api/char/影歌`、`/api/char/阿-木/enhance`）
  - `query`：`dict[str, str]`（如 `{"limit": "50"}`）；POST 的 `body`：`dict`（已校验过）
  - 或六个函数：`get_char(name)` / `enhance(name, instance_id, delta)` / `settle(name, template_id, version)` / `discard(name, instance_id, version)` / `class_stats()` / `logs(name, limit)`
  - 返回值统一 `(status, payload)` 或 payload 字典（`ok=true` 视作 200）
- **方案 B（独立 HTTP 服务）**：`api_query.py` 自己起 `http.server`（端口例如 8001），启动网关照抄：`API_UPSTREAM=http://127.0.0.1:8001 python3 web/server.py`

**网关已经替后端挡掉的校验**（后端不用重复实现，但重复也无害）：

| 校验 | 失败返回 |
| :--- | :--- |
| 角色名：1–32 字符、无控制字符 / 斜杠、首尾无空白 | `400 BAD_PARAM` |
| enhance：`instance_id` 非空字符串；`delta` 必须是**整数**（`true` 不算）、`-10..10`、非 0 | `400 BAD_PARAM` |
| settle：`instance_id` 非空字符串（模板 id）；`version` 非负整数 | `400 BAD_PARAM` |
| discard：`instance_id` 非空字符串（**实例 id**）；`version` 非负整数 | `400 BAD_PARAM` |
| logs：`limit` 整数；`<1` 报 400；`>200` 按 200 处理不报错；缺省 50 | `400 BAD_PARAM` |
| 请求体：JSON 对象、≤64KB、UTF-8 | `400 BAD_PARAM` |
| 未知 `/api/*` 路径 / 方法不对 | `404 NOT_FOUND` / `405 METHOD_NOT_ALLOWED`（带 `Allow`） |
| 任何未捕获异常 | `500 INTERNAL`（合法 JSON，不裸断连接） |

**业务层由后端返回**：`404 CHAR_NOT_FOUND`、`404 ITEM_NOT_FOUND`、`409 VERSION_CONFLICT`、`409 GOLD_NOT_ENOUGH`、`409 INVENTORY_FULL`（背包满 24 格）、`400 BAD_PARAM`（如模板 `class_tag` 与角色职业不匹配）。
**真实数据期望值**（`build_mock_data.py` 从 `gen_chars.py` 实算，可直接对照 M2 的输出）：
- 影歌：mage / Lv47 / gold 12800 / 12 件 / version 12 / power 7308 / attack 590 / defense 584
- 影歌 `enhance` `it_70251` delta −1 → durability 86、enhance 6、power 7308、**version 13**（响应带回）
- 影歌结算 `T_MAGE_WEAPON_03`（星辉权杖，2600 金，base_power 386）→ gold 10200、power 7694、inventory_count 13、version 13
- 影歌 `discard` `it_45625`（秘银法杖 enh0，hp278·int21，version 12）→ power **6752**、inventory_count 11、version 13（契约 §2.6 示例；`$pull` 后重算 stats，与生成器公式逐位一致）
- 职业统计：`warrior 170 人 avg 7150.5 max 18230`｜`mage 168 人 avg 6772.6 max 15580`｜`rogue 162 人 avg 7377.6 max 17226`
- 角色列表：`GET /api/characters` → `[{name, class, level}]`（真实库 500 条，`server/api_query.py` 的 `list_characters()`；MOCK 返回 4 条）。这是页面选择器用的辅助接口，**不属契约 6 接口**，网关同样转发给后端。

**v1.1 定稿（2026-12-15 21:30 谭威拍板，已合入 `docs/接口契约.md`）**：
1. `enhance` 成功也 `version + 1`，响应增加 `version`——前端 toast 直接显示响应值，同时仍重读面板同步 `durability / updated_at / 日志`；
2. 背包满 24 格用 `409 INVENTORY_FULL`（MOCK 已改，不再用 `BAD_PARAM`）；`settle` 另对「模板与角色职业不匹配」回 `400 BAD_PARAM`；
3. 新增 `discard`（实例 id + version）：MOCK 按 `$pull` + 契约 §4 战力公式重算 `stats`，影歌删 `it_45625` → 6752 / 11 件 / v13，与契约示例一致；`settle` 成功后仍重读面板、新装备高亮 + 战力滚动。

---

## 6. MOCK 模式说明（不是手写假数据）

- **为什么有**：契约 §5 的并行约定——M2 的接口没好，M3 先把页面写完；页面顶部有金色「MOCK 演示数据」横幅，**绝不冒充真实库**。
- **数据从哪来**：`web/mock_data.json` 由 `build_mock_data.py` 从 `data/gen_chars.py`（`seed=20261214`）的真实输出抽取：
  4 个角色（**影歌** 契约示例、**阿-木** 单件+连字符、**小七** 普通、**冰痕** 24 格满仓）+ 50 个模板 + 每人近 30 天日志 + 全量 500 角色的职业统计。
  所以 MOCK 里的影歌和真实 MongoDB 里**逐字段一致**（12 件 / 7308 / version 12）。
- **状态机**：`mock_backend.py` 内存实现 6 接口语义（线程锁保证并发只成功一次）：
  enhance → 改耐久、`version+1`、不改战力、响应回 `version`、写日志；settle → 扣金币、+base_power/attack/defense、追加 0 强化 0 词条新装备、`version+1`、写日志（满仓 409 `INVENTORY_FULL`、职业不匹配 400）；discard → `$pull` 删实例、按契约 §4 公式重算 `stats`（战力会掉）、`version+1`、写日志；重启进程即复位。
- **什么时候切真实**：`/api/health` 返回 `mode=live` 且顶部徽章变绿色「实时数据 · MongoDB」。

---

## 7. 安全与健壮性清单（可当答辩加分点）

- 静态文件**白名单**（不是目录映射）：`.py / .json / .md` 一律 404 → 源码和 mock 数据不外泄
- 目录穿越防护 4 层（见 Q4 加分题）；`/api/char/..%2f..%2f` 这类编码斜杠解码后路由不匹配 → 404
- 请求体 ≤ 64KB、必须 JSON 对象、`bool` 不当作 int、`delta` 范围、`limit` 夹逼到 200、`discard` 的 `instance_id/version` 校验
- 405 带 `Allow` 头；500 兜底也返回契约格式 JSON；`Cache-Control: no-store`、`X-Content-Type-Options: nosniff`
- 所有进入 `innerHTML` 的接口字符串都过 `esc()`（防名字/日志里带 `<script>`）
- 并发：`ThreadingHTTPServer` + MOCK 内部 `RLock`；前端 `Promise.all` 连发两次验证 409

---

## 8. 常见故障排查

| 现象 | 原因 | 处理 |
| :--- | :--- | :--- |
| 顶部「网关异常」、流水有 `ERR` | `server.py` 没跑 / 端口不对 | 回终端看启动日志；确认地址端口是 `:8080` |
| 顶部金色「MOCK 演示数据」但我想用真库 | 启动带了 `--mock`/`MOCK=1`，或 `server/api_query.py` 还没提交/加载失败 | 看 `/api/health` 的 `data.backend` 文案；去掉 `--mock` 重启 |
| 顶部「MOCK · 自动降级」 | 未探测到 `server/api_query.py` | 这是预期兜底；M2 提交后重启即可（看 `data.reason`） |
| 端口被占用 | 8080 已有进程 | `--port 8081`，或结束占用进程（Windows `netstat -ano | findstr 8080`） |
| 宿主机打不开 `192.168.174.130:8080` | 绑定了 127.0.0.1 / VM 防火墙 / 网络模式 | 用 `--host 0.0.0.0`；`sudo ufw allow 8080/tcp`；见 `deploy/客户端说明.md` |
| `curl` 中文角色 404 | 没用 URL 编码 | 用 `%E5%BD%B1%E6%AD%8C` 或编码后的 `阿-木`（`%E9%98%BF-%E6%9C%A8`），浏览器会自动编码 |
| `400 delta 必须为整数` | JSON 里写成了 `"delta": "-1"` | 数字不加引号：`{"instance_id":"it_70251","delta":-1}` |
| 结算后版本号比契约示例大 1 | 演示前点过强化/删除/结算（每次写入 version+1） | 正常；重读面板后以当前 version 为准（MOCK 重启复位） |
| 结算返回 `409 INVENTORY_FULL` | 角色背包 24 格满（如「冰痕」） | 正常边界；主按钮此时写着「确认结算（背包已满）」，点装备「删除」两下腾一格再结算 |
| 下拉菜单里没看到别的角色 | 分组默认只展开当前职业 | 点「战士 / 法师 / 刺客」标题展开，或在搜索框里输名字 |
| 找不到「并发结算 ×2（验收）」 | 它默认隐藏，只在**验收模式**显示（玩家界面不提供） | 点页脚「验收模式 · 关」变「验收模式 · 开」，或地址后加 `?qa=1`；仍没有就 Ctrl+F5 刷新 |
| 找不到耐久 `±1` 按钮 | 画风 B 改版把耐久改成只读（卡片上不再有 ± 按钮） | 点页脚「验收模式」→ 验收工具卡的「**耐久调整（F2 验收）**」下拉选装备，再点 −5 / −1 / +1 / +5 |
| 战力进度条没了 | 画风 B 改版去掉了进度条（战力无上限，条没有意义） | 正常；看战力大数字 + 攻击 / 防御分项即可 |
| 页面文字看着像宋体/点阵字 | 画风 B「像素行囊」的设定（16-bit JRPG 风格） | 正常，不是字体没加载 |

---

*M3 · sa2360 · 只写 `web/**` 与 `deploy/客户端说明.md`；`db/**`、`data/**`、`query/**`、`server/api_query.py` 一行没动。*
