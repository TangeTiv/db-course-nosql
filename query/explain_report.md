# 查询性能对照报告（query/explain_report.md）

> 负责人：乙（y-huang-88）· M2｜对应特色操作：F1 一次读全 / F3 内嵌聚合 / F4 多态查询
> **状态：✅ 已实测（2026-12-20 16:11，MongoDB 8.0.40，VM `192.168.174.130`，库 `game`）**。原始输出 `db/out_explain.txt`。
> ⚠️ 环境事实：VM 上没有 `mongosh`，全部用 **python3 + pymongo 3.11** 跑（`db.command("explain", ...)`）；不要在 VM 上写 `mongosh` 命令。

## 1. 实测环境

| 项 | 值 |
| :--- | :--- |
| MongoDB 版本（`db.command("buildInfo")["version"]`） | **8.0.40** |
| 数据量（`count_documents`） | characters **500** / item_templates **50** / battle_logs **26,313**（原始导入 50,000，TTL 已自动删掉 30 天前的日志） |
| 数据文件大小（`dbStats`） | `dataSize` **4,044,398 B（≈3.86 MB）**；`storageSize` 2.6 MB；`indexSize` 2.78 MB |
| 索引清单（`characters.index_information()`） | `_id_`、`u_name`（unique）、`ix_inv_instance`、`ix_inv_affix_key`（M1 `db/indexes.py` 建） |
| battle_logs 索引 | `_id_`、`ttl_ts_30d`（30 天 TTL）、`ix_player_ts` |
| 实测时间 / 执行人 | 2026-12-20 16:11 / TangeTiv 代跑（y-huang-88 的清单与脚本） |

## 2. 方法：用 `hint([("$natural", 1)])` 强制全表扫，不删 M1 的索引

同一条查询跑两次：`hint([("$natural", 1)])` 强制 COLLSCAN（当作"建索引前"），不加 hint 走索引（"建索引后"）。
脚本 `explain_run.py` / `f3full.py`，`cursor.explain()`（pymongo 3.11 直接可用，默认含 executionStats）。

## 3. F1 角色面板：`GET /api/char/<name>` 的底层查询

查询：`characters.find({"name": "影歌"})`（接口层 `find_one`，返回 1 个完整文档，含整个 `inventory[]` 与 `affixes[]`）。

| 指标 | 建索引前（`$natural:1`，COLLSCAN） | 建索引后（`u_name` 唯一索引） | 说明 |
| :--- | :--- | :--- | :--- |
| winningPlan 关键 stage | `COLLSCAN` | `EXPRESS_IXSCAN` | 唯一索引等值命中直接返回，**不用 FETCH** |
| `nReturned` | 1 | 1 | 同一角色 |
| `totalKeysExamined` | 0 | **1** | 只查 1 个键 |
| `totalDocsExamined` | **500** | **1** | **核心对比数字** |
| `executionTimeMillis` | 0 | 0 | 小数据量差距看 docsExamined 更硬 |

> 讲解口径：**建索引前扫 500 个文档，建完只扫 1 个**——`totalDocsExamined` 500 → 1（500 倍）。
> 另：面板只发 1 次 `find_one`，`inventory[].name` 是应用层用 50 条模板缓存回填，**不是每条 `$lookup`**。

## 4. F2 定位更新：`arrayFilters` 的定位条件

查询：`characters.find({"inventory.instance_id": "it_70251"})`（`enhance` 的 filter 与它同形）。

| 指标 | `$natural:1` | 走 `inventory.instance_id` 多键索引 |
| :--- | :--- | :--- |
| winningPlan stage | `COLLSCAN` | `FETCH → IXSCAN` |
| `nReturned` | 1 | 1 |
| `totalKeysExamined` | 0 | **1** |
| `totalDocsExamined` | **500** | **1** |
| `executionTimeMillis` | 0 | 0 |
| 更新写法 | `$set:{"inventory.$[e].durability":...}` + `arrayFilters:[{"e.instance_id":"it_70251"}]` | 同左（不是按下标 `inventory.5` 硬指） |

## 5. F3 聚合：`GET /api/class/stats`

| 指标 | 实测值 |
| :--- | :--- |
| `$unwind` 前 `$match` 命中角色数 | **500**（全部角色 `inventory.0` 存在） |
| `$unwind` 展开后的装备实例数 | **5,817** 件 |
| 聚合耗时 | explain：`$cursor` 段 `executionTimeMillis = 187`；客户端整条管道 `wall ≈ 173–228 ms`；`allowDiskUse: true` 已开 |
| 服务端扫描 | `totalDocsExamined = 500`、`totalKeysExamined = 0`（`$match inventory.0 exists` 无索引可用，全表 500 条本来就小） |
| explain stage 链 | `$cursor → $unwind → $lookup → $project → $group → $group → $project → $sort` |
| 三职业输出（实测 out） | mage 168 人 / avg **6772.7** / max **15581**；rogue 162 / **7377.6** / **17225**；warrior 170 / **7150.5** / **18231** |

> ⚠️ 与 `db/F3_power.py` 输出（6772.6 / 15580、15580、17226、18230）有 **±0.1 / ±1** 的差：管道里用 MongoDB `$round`、`F3_power.py` 用 Python `round`，两者对 .5 的舍入边界不同，**不是 bug**；趋势与结论不变。
> 讲解口径（老师问"`$unwind` 会不会撑爆内存"）：
> ① `$unwind` 把文档数放大 500 → 5,817，所以**在它前面先 `$match` 压范围**；
> ② 本数据量 < 4MB，管道可全部在内存完成；接口留了 `allowDiskUse` 兜底；
> ③ 聚合统计本身关系库 `GROUP BY` 也能做——**这不是核心卖点，卖点是内嵌后不用额外建统计表/多表 JOIN 才能拿到明细**，数字只证明"能跑、不慢"。

## 6. F4 多态词条查询

查询：`characters.find({"inventory.affixes.key": "crit"})`。

| 指标 | `$natural:1` | 多键索引 `inventory.affixes.key` |
| :--- | :--- | :--- |
| winningPlan stage | `COLLSCAN` | `FETCH → IXSCAN` |
| `nReturned` | 306 | 306 |
| `totalKeysExamined` | 0 | **306** |
| `totalDocsExamined` | **500** | **306** |
| `executionTimeMillis` | 0 | 1 |
| 0 词条装备件数（F4 边界） | **298** 件（占 5,817 件的 5.1%） | 同左 |
| 有词条的角色数 | 500 | 500 |

> 讲解口径：多键索引把「数组里每个元素」各建一条索引项，所以 `totalKeysExamined`（306）可 ≥ 命中文档数（306），越界时可能 **大于** 文档数，这是正常的；
> 它换来的是 `totalDocsExamined` 500 → 306（只扫真正命中的角色）。若按**具体词条值 + 类型**查（`$elemMatch` + `$type:"double"`），可进一步降。

## 7. 结论

1. **F1**：`totalDocsExamined` 由 **500** 降到 **1**（键 0→1），stage 由 `COLLSCAN` 变 `EXPRESS_IXSCAN`，对应"一次读全、1 次 I/O"。
2. **F3**：`$match` 在 `$unwind` 前，展开后 **5,817** 条，服务端 `$cursor` **187 ms**（客户端 173–228 ms），三职业结果 mage 6772.7 / rogue 7377.6 / warrior 7150.5。
3. **F4**：多态字段查询无需 DDL，扫描文档数由 **500** 降至 **306**（键 306）；空词条装备 **298** 件。

## 8. 复现记录

| 日期 | 执行人 | 命令/脚本 | 输出留存 |
| :--- | :--- | :--- | :--- |
| 2026-12-20 16:11 | TangeTiv（代 y-huang-88 补实测） | ① `python3 db/F1_read.py` / `F3_power.py` / `F4_polymorphic.py` ② `explain_run.py`（F1/F2/F4 hint 对比） ③ `f3full.py`（聚合 explain + 输出） | `db/out_explain.txt`（本表数字全部出自它） |
| 2026-12-15 | y-huang-88 | 脚本 `F1_read.py` / `F3_power.py` / `F4_polymorphic.py` 提交（当时未能在 VM 上跑，本表此前为模板） | —— |
