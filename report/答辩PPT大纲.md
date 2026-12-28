# 答辩 PPT 大纲（极简兜底 · 7 页）

> 课堂录音老师说"不要做 PPT，我不用看你的 PPT"，但官方 PDF 第 22 页写"准备 PPT"——按**极简 7 页**做兜底，主战场仍是文档 + 现场演示。
> 每页 3–5 行字、一屏可读；**数字与 `report/最终报告.md` 一致**；不要贴大段代码。

---

## Slide 1　封面

- 题目：**幻境装备台 —— 基于 MongoDB 的 MMORPG 角色装备系统**
- 《数据库系统原理》课程设计 · 第二段（NoSQL）
- 小组：谭威（TangeTiv）｜y-huang-88｜sa2360
- MongoDB 8.0.40 · Ubuntu 24.04 VM · B/S
- 口播：「我们做的是游戏角色的装备资产系统，只用了一款 NoSQL——MongoDB。」

## Slide 2　场景 + 为什么是文档库

- 一句话：玩家有**内嵌背包**（装备实例 + 词条），装备定义在**共享模板库**，有**副本结算**与**战斗日志**。
- 三条硬对照（关系库 vs MongoDB）：
  - 读面板：4 表 JOIN + 行转列 ↔ **1 次 `findOne`**
  - 改背包里那一件：子查询定位 + UPDATE ↔ **`arrayFilters` 按元素条件命中**
  - 词条 0–3 条不定：加列/EAV ↔ **子文档数组，无 DDL**
- 结论一句：**聚合统计不是卖点（`GROUP BY` 关系库强项）；卖点是内嵌定位、schema 弹性、单文档原子。**

## Slide 3　文档模型 + 索引（c 节）

- `characters`（500）：内嵌 `inventory[]` + `affixes[]`、`stats` 派生、`version`
- `item_templates`（50）：**引用**（共享、改一次全体生效）
- `battle_logs`（5 万导入）：**独立 + TTL**
- 判据：**有界 + 总一起读 → 内嵌；共享/无限增长 → 引用/独立**
- 5 个索引：`u_name`(unique) · `ix_inv_instance` · `ix_inv_affix_key` · `ttl_ts_30d` · `ix_player_ts`

## Slide 4　特色操作（F1 / F2 / F4）

- **F1** 一次读全：`findOne({name})`，400 字文档含 12 件装备 + 词条
- **F2** `arrayFilters`：`{"$set":{"inventory.$[e].durability":86}, "$inc":{"version":1}}` + `[{"e.instance_id":"it_70251"}]`；不是 `inventory.5` 硬指
- **F4** 多态：`$elemMatch` + `$type`；现场加词条 `lifesteal` 不改表
- 实测：`docsExamined` **500→1 / 500→1 / 500→306**

## Slide 5　原子 · 乐观锁 · 删除 · TTL（F5 / F6 / F7）

- **F5** 一条 `find_one_and_update`：`$inc gold/version` + `$push inventory` + `$set stats`
- **F6** 同 `version` 双窗口：**一个 200、一个 409**，只扣一次钱
- **删除** `discard`：`$pull` + **重算 stats** + version+1（影歌 7308→6752）
- **F7** `ttl_ts_30d`：`ts` 必须 BSON Date；50,000 → 31,712 → 26,313

## Slide 6　架构与演示（d / e 节）

```
宿主机浏览器 ──HTTP :8080──▶ VM Ubuntu 24.04 (192.168.174.130)
                              web/server.py（标准库网关：路由+校验+穿越防护）
                                   └─▶ server/api_query.py（pymongo）
                                          └─▶ mongod 8.0.40 :27017
```
- 6 个契约接口 + `/api/health`；错误码 8 个（400/404/409/500 状态码与 body `code` 同给）
- 90 秒：影歌面板 7308 → 先开验收模式 → 验收工具「耐久调整（F2 验收）」把 it_70251 耐久 −1（v13）→ 回玩家视图删 it_45625（6752 / 11 件 / v14）→ 验收工具「并发结算 ×2（验收）」（7138 / 12 件 / v15 + 409）→ 像素统计表 / 日志

## Slide 7　数据证据墙 + 分工

- 数字：explain `500→1`、`500→306`；`$unwind` 500→5,817 条 / 187ms；TTL 50,000→26,313；E2E 全链路 200/409/404/400 实测
- 分工：谭威（模型/数据/索引/写入）· y-huang-88（查询/聚合/接口）· sa2360（网关/前端/演示台）
- 协作：契约 v1.1 三方对齐 → 三人并行 → 合并 0 冲突；`AI使用记录.md` 留痕
- —— 谢谢，请老师提问（对应 `report/答辩20问.md`）

---

## 制作提示

- 用 16:9、深色或浅色极简均可；每页 ≤5 行，字号 ≥20；**不要动画**。
- 要把 `web/demo.md` 里的截图（面板 / 并发 409 / 统计日志）各放半页在 Slide 4–6 旁边更佳。
- 时间紧就只交文档、PPT 不主动放（老师说了不看）；**做出来是为了"要也有"**。
