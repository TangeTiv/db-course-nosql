# AI 使用记录（第二段 · 小组 · 游戏场景版）

> **为什么要有这个文件**
> 老师原话：「你如果一个东西回答我是用 AI 做出来的。那不行，这不是答案。那你答案是什么？你的答案应该讲，我是怎么来说这个提示，让 AI 能够给我生成这个服务接口的设计的。」
> → 用 AI 不扣分，**写不出"你怎么问的"才扣分**。
> → 这份文件不是免责声明，是答辩时的**证据材料**：老师问"这个接口设计怎么来的"，翻到对应那行，把提示词原文念出来，再说清否掉了哪几条、为什么、怎么验证。

## 记录规则（三条，别加第四条）

1. **提示词贴原文**，不要改写成"我让 AI 帮我设计接口"。原文才有说服力。
2. **必须写"否掉了什么"**。只写"AI 给了方案我用了" = 没思考。
3. **必须写"怎么验证的"**，而且验证要能在系统里现场复现（能跑的命令 / 能看到的数字）。

> 配套：`00_选题与分工_两周计划.md` §4.5 的「公共上下文块 / 角色块 / 收工同步指令」也是提示词，**发给 Agent 什么就记什么**。
> `SYNC/` 里每天的 5 段同步记录 + 这里的提示词原文，两样合起来才是完整证据链。

---

## 记录表

| # | 日期 | 谁 | 任务 | 我给 AI 的提示词（原文粘贴） | AI 给的方案要点 | 我否掉了什么 / 为什么 | 最终采用什么 | 我怎么验证它对 | 证据文件 |
| :-- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | 2026-12-14 | 谭威 | 选题与分工 | 「你是《数据库系统原理课程设计》的助教……」（粘贴完整提示词） | 先推荐"物流订单 + MongoDB"，再给"游戏装备 + MongoDB"的完整设计并说明改选理由 | ① 否掉"咖啡 + Neo4j 沿用第一段"——特色操作全是第一段做过的，另两人没有独立地盘，撞老师"一人全包"的扣分点；② 否掉 v1 物流——地理索引能被 PostGIS 反驳、`GROUP BY` 是关系库强项，两个卖点都扛不住一句追问 | 游戏角色装备系统 + MongoDB | 待验证：12/15 环境跑通后回来补 | `00_选题与分工_两周计划.md` |
| 2 | 2026-12-15 | sa2360（丙） | M3 首轮：`web/` 演示台（网关 + 页面 + MOCK=1），D-5 目标是「server.py 骨架 + 页面打开」 | 「我们选题做游戏场景的那个 我是sa2360 仓库在github.com/TangeTiv/db-course-nosql/invitations 优先贴合队友要求」＋随附：团队计划 §4.5 角色块（M3）、`docs/接口契约.md` v1.0、`docs/数据模型.md`、`data/gen_chars.py`、队友截图（D-5 任务表：sa2360 做 `web/server.py` 骨架 + 页面，先 MOCK=1，验收=浏览器出页面） | 产出 `web/server.py`（标准库网关：静态白名单 + 目录穿越防护 + 5 接口路由/校验 + 三后端适配）、`web/mock_backend.py`+`mock_data.json`（内存状态机，含 404/409/并发锁）、`index.html/style.css/app.js/catalog.js`（面板/战力条/强化/结算/并发×2/统计/日志/接口流水）、`web/demo.md`、`deploy/客户端说明.md`（详见下方 sa2360 小账第 1 行） | 否掉①手写示意 JSON 当 MOCK（改为从 `gen_chars.py` 真实输出抽取，否则切真库对不上）；②前端自己算结算结果并显示（前端只做预览，最终一律用接口响应）；③静态目录直接映射（改为扩展名白名单，否则 `.py/.json` 可被下载）；④结算 409 后自动刷新面板（保留冲突现场，改为「重新读取面板」按钮，F6 要看到 409）；⑤把「按职业筛选」加进契约（改做槽位筛选 + 准备"改哪几行"的答法） | `web/**` 全部文件 + `deploy/客户端说明.md` + `SYNC/2026-12-15_sa2360.md` | 本地 MOCK：headless Chrome 走通 F1 12 件/7308 → F2 `it_70251` 87→86(v12→13) → 并发×2（200: 10200/7694/13 件/v14；另一条 409 `VERSION_CONFLICT`）→ 阿-木 409 `GOLD_NOT_ENOUGH` → 404 错误态可恢复；网关 58 条校验/穿越用例全过；未接后端自动降级 `mock-fallback`；临时桩验证 `handle_api` 进程内对接 `mode=live`（桩已删） | `web/server.py` `web/app.js` `web/mock_backend.py` `web/demo.md` `SYNC/2026-12-15_sa2360.md` |
| 3 | 2026-12-15 | sa2360（丙） | M3 按契约 v1.1 适配：enhance 回 version、满仓 INVENTORY_FULL、新增 discard「删除」按钮 | 「给 sa2360：实测过了，页面和 MOCK 都正常（影歌 7308、并发结算 200→409、穿越防护 4 种全 404），stats 跟我独立复算一致，没问题。你 3 问的答案都在契约 v1.1：① enhance 成功也 version+1，响应增加 version；② 背包满用 INVENTORY_FULL 409（不用 BAD_PARAM）；③ settle 的 instance_id 就是模板 id，乙按这个校验；顺手加第 6 个按钮「删除」→ POST /api/char/<name>/discard。」＋随附 `docs/接口契约.md` v1.1（`origin/dev/TangeTiv` 已合入） | `mock_backend.py`：enhance 响应回 version、满仓 409 INVENTORY_FULL、新增 discard（`$pull` + 按 §4 公式重算 stats）；`server.py`：ROUTES 加 `/discard` + 参数校验 + 三个后端适配器 + health.contract=v1.1；前端每件装备加「删除」按钮（两段确认 4s）、INVENTORY_FULL 提示、日志「删除」标签；同步更新 demo / 说明文档 / 客户端说明 / SYNC | ① 不做「单击即删」——改两段式确认（第一下变「确认删除？」4 秒内再点才发请求），防答辩现场误删；② discard 的 stats 不用「旧战力减该件」手算法——按生成器公式从剩余背包逐件重算，避免舍入/口径漂移；③ 删除 409 VERSION_CONFLICT 时不自动重读面板——只 toast 提示，保留冲突现场；④ 结算下拉框不放开其它职业模板——保持只列本职业 + any，不在 UI 触发 BAD_PARAM | 本地 MOCK + headless Chrome 24 条断言全过：删除 it_45625 → 11 件/6752/v13 → enhance 87→86、v14 → 并发×2 A 200(10200/7138/12 件/v15)、B 409 → 冰痕满仓 409 INVENTORY_FULL → 删 1 件 23 件/16496/v11 → 结算 200(17115/16877/24 件/v12)；网关 35 条校验/穿越用例全过；临时桩验证 `handle_api` 六接口 live 透传（桩已删）；`mock-fallback` 正常 | `web/mock_backend.py` `web/server.py` `web/app.js` `web/style.css` `web/index.html` `web/demo.md` `web/说明文档.md` `SYNC/2026-12-15_sa2360.md` |
| 4 | | | | | | | | | |

> 每一行都要能对着屏幕讲。空着的行比没有行更难看，答辩前清掉。

---

## 分人小账（老师点谁翻谁）

### 谭威 · M1（文档模型 / 数据 / 索引 / 写入）

| # | 我让 AI 干什么 | 提示词原文 | AI 的方案 | 我否掉了什么 | 我的验证 |
| :-- | :--- | :--- | :--- | :--- | :--- |
| 1 | | | | | |
| 2 | | | | | |

### y-huang-88（乙）· M2（查询 / 聚合 / 接口）

| # | 我让 AI 干什么 | 提示词原文 | AI 的方案 | 我否掉了什么 | 我的验证 |
| :-- | :--- | :--- | :--- | :--- | :--- |
| 1 | | | | | |
| 2 | | | | | |

### sa2360（丙）· M3（B/S 客户端）

| # | 我让 AI 干什么 | 提示词原文 | AI 的方案 | 我否掉了什么 | 我的验证 |
| :-- | :--- | :--- | :--- | :--- | :--- |
| 1 | 做 `web/` 演示台（D-5：server.py 骨架 + 页面打开，先 MOCK=1） | 「我们选题做游戏场景的那个 我是sa2360 仓库在github.com/TangeTiv/db-course-nosql/invitations 优先贴合队友要求」＋随附：团队计划 §4.5 角色块（M3）、`docs/接口契约.md` v1.0、`docs/数据模型.md`、`data/gen_chars.py`、队友截图（D-5 任务表） | 标准库网关 `web/server.py`（静态白名单 + 四层目录穿越防护 + 路由/参数校验 + MOCK / 进程内 `api_query.py` / HTTP 反代三后端）；`web/mock_backend.py` + `mock_data.json`（从 `gen_chars.py` 真实输出抽取，内存状态机含 404/409/并发锁）；`index.html/style.css/app.js/catalog.js`（面板、战力条、F2 耐久按钮、F5+F6 结算+并发×2、F3 统计、F7 日志、接口调用流水）；`web/demo.md`、`deploy/客户端说明.md` | ⑤ 条：① 不手写示意 JSON 当 MOCK——改为从 `gen_chars.py` 真实输出抽取（否则切真库页面数字对不上）；② 前端不自己算结算结果——仅用静态模板目录做预览，最终数字一律取接口响应；③ 静态文件不直接映射 `web/` 目录——改扩展名白名单（否则 `mock_backend.py`/`mock_data.json` 可被下载）；④ 结算 409 后不自动刷新面板——保留冲突现场并给「重新读取面板」按钮（F6 答辩要看 409）；⑤ 不把「按职业筛选」加进契约——只做槽位筛选，并准备"现场加筛选改哪几行"的答法。另：契约缺「背包满 24 格」错误码，MOCK 暂用 `400 BAD_PARAM` 并已提请组里确认 | `python3 web/server.py --mock`；本地 headless Chrome 实点：F1 影歌 12 件/7308/v12 → F2 `it_70251` 耐久 87→86、战力不变、v13 → 并发×2：A 200（gold 10200、power 7694、库存 13、v14）/ B 409 `VERSION_CONFLICT` → 切「阿-木」（连字符 URL）单件可读、二次结算 409 `GOLD_NOT_ENOUGH` → 404 错误态+重试恢复；网关 58 条校验/穿越用例全过；`server/api_query.py` 临时桩验证 `handle_api` 对接 `mode=live`（桩已删） | `web/server.py` `web/app.js` `web/mock_backend.py` `web/mock_data.json` `web/catalog.js` `web/index.html` `web/style.css` `web/demo.md` `deploy/客户端说明.md` `SYNC/2026-12-15_sa2360.md` |
| 2 | 契约 v1.1 适配（enhance 回 version / 满仓 INVENTORY_FULL / 新增 discard 删除） | 「…你 3 问的答案都在契约 v1.1：① enhance 成功也 version+1，响应增加 version；② 背包满用 INVENTORY_FULL 409（不用 BAD_PARAM）；③ settle 的 instance_id 就是模板 id，乙按这个校验；顺手加第 6 个按钮「删除」→ POST /api/char/<name>/discard。」＋契约 v1.1 | 网关加 `/api/char/<name>/discard` 路由与参数校验 + 三个后端适配器；MOCK 加 discard（`$pull` + 重算 stats）、enhance 回 version、满仓 409 INVENTORY_FULL；前端「删除」两段确认 + 错误提示 + 日志标签；文档同步 v1.1 | ① 删除不做单击即删（两段式 4 秒确认，防误删）；② 战力不用减法手算、按契约 §4 公式从剩余背包重算（与生成器逐位一致：影歌删 it_45625 → 6752）；③ 冲突不自动刷新面板（保留 409 现场）；④ 下拉框不放开错职业模板（避免 UI 触发 BAD_PARAM） | headless Chrome：删除→11 件/6752/v13 → enhance v14 → 并发×2 200(10200/7138/12 件/v15)/409 → 冰痕 409 INVENTORY_FULL → 删一件→结算 200(17115/16877/24 件/v12)，24 条断言 + 无 console 错误；网关 35 条校验/穿越用例全过；临时桩 live 六接口透传（桩已删）；fallback 正常；390px 无溢出 | `web/mock_backend.py` `web/server.py` `web/app.js` `web/style.css` `web/index.html` `web/demo.md` `web/说明文档.md` `SYNC/2026-12-15_sa2360.md` |

---

## 每日同步（和 §4.5.3 的收工指令配套）

每天收工把 Agent 输出的 5 段贴这里一份（同时进 `SYNC/2026-12-__ _<姓名>.md`），不要只贴群里——群消息会被刷掉，**答辩时老师问"那天你到底改了什么"，这里能翻出来**。

| 日期 | 人 | 1 改了哪些文件 | 2 新增/变更的字段与接口 | 3 对外暴露什么 | 4 别人必须知道的事 | 5 明天要做 |
| :-- | :-- | :--- | :--- | :--- | :--- | :--- |
| 12/14 | | | | | | |
| 12/15 | sa2360 | `web/server.py`（网关）、`web/mock_backend.py`+`mock_data.json`+`build_mock_data.py`（MOCK 内存后端，真实数据抽取）、`web/index.html`/`style.css`/`app.js`/`catalog.js`（演示台）、`web/demo.md`、`deploy/客户端说明.md` | 契约字段/集合/五路径无变更；新增非契约自检 `GET /api/health`；网关层补 `404 NOT_FOUND`/`405 METHOD_NOT_ALLOWED` | `python3 web/server.py [--mock] [--upstream]` 8080 入口；默认进程内调 `server/api_query.py` 的 `handle_api(method,path,query,body)` 或五函数；未就绪自动降级 MOCK 并标注 | 真实职业统计期望值 warrior 170/7150.5/18230、mage 168/6772.6/15580、rogue 162/7377.6/17226；契约缺「背包满」错误码，MOCK 暂用 400 BAD_PARAM；enhance 后前端重读面板，请 M1 确认 F2 是否 version+1 | 接真实后端联调；VM 8080 宿主机浏览器实测；复核真库统计与日志 |
| 12/16 | | | | | | |
| 12/17 | | | | | | |
| 12/18 | | | | | | |
| 12/19 | | | | | | |
| 12/20 | | | | | | |

---

## 答「这个是不是 AI 写的」的标准答法（背下来）

> 「设计是我定的，AI 用来做两件事：一是让我把候选方案列全，二是帮我把不熟的语法写对。
> 比如背包内嵌还是拆集合这个决定，AI 一开始建议我拆成 `inventory` 集合，我否掉了——理由是背包有 24 格上限、且总跟角色一起读，拆出去就变成两次 I/O 还要 `$lookup`。这个判断不是 AI 给的。
> 具体到这行代码，我能现场改给你看：把 `arrayFilters` 换成 `$set:{"inventory.2.durability":86}`，改的就是第 3 件，背包一重排就改错东西。」

**要点**：先给"我做的判断"，再给"AI 帮的忙"，最后**现场改一处**。三段缺一段都会被继续追问。
