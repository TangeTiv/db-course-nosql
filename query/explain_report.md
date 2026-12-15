# 查询性能对照报告（query/explain_report.md）

> 负责人：乙（y-huang-88）· M2｜对应特色操作：F1 一次读全 / F3 内嵌聚合 / F4 多态查询  
> 状态：**模板已就绪，数字待实测**。所有「待填」格必须在 VM 上连  
> `mongodb://127.0.0.1:27017`（库 `game`）跑完后填写，**不要先编数字**。
>
> ⚠️ 环境事实（2026-12-15 确认）：VM 上**没有 `mongosh`**，只有 `python3` + `pymongo 3.11`。  
> 下面全部用 **python3 + pymongo** 执行；不要在 VM 上写/跑 `mongosh` 命令，也**不要再安装任何东西**（磁盘剩 ~600MB）。

## 1. 实测环境（待填）

| 项                                                                        | 值                            |
| :----------------------------------------------------------------------- | :--------------------------- |
| MongoDB 版本（`db.command("buildInfo")["version"]`）                         | 待填                           |
| 数据量（`characters` / `item_templates` / `battle_logs` 的 `count_documents`） | 待填 / 待填 / 待填                 |
| 数据文件大小（`db.command("dbStats")["dataSize"]`）                              | 待填                           |
| 索引清单（`characters.index_information()`）                                   | 待填（由 M1 的 `db/indexes.py` 建） |
| 实测时间 / 执行人                                                               | 待填 / y-huang-88              |

## 2. 方法：用 `hint([("$natural", 1)])` 强制全表扫，不删 M1 的索引

为了做「建索引前后」对照，不改/不删 M1 建好的索引，而是对**同一条查询**跑两次：

```python
# 保存为 /tmp/explain_tool.py 或直接在 VM 上 python3 - <<'EOF'
from pymongo import MongoClient

db = MongoClient("mongodb://127.0.0.1:27017")["game"]
c = db.characters


def stages_of(node, acc):
    if isinstance(node, dict):
        if "stage" in node:
            acc.append(node["stage"])
        for v in node.values():
            stages_of(v, acc)
    elif isinstance(node, list):
        for v in node:
            stages_of(v, acc)
    return acc


def stats_of(e):
    es = e["executionStats"]
    return {
        "stages": " → ".join(stages_of(e["queryPlanner"]["winningPlan"], [])),
        "nReturned": es.get("nReturned"),
        "totalKeysExamined": es.get("totalKeysExamined"),
        "totalDocsExamined": es.get("totalDocsExamined"),
        "executionTimeMillis": es.get("executionTimeMillis"),
    }


q = {"name": "影歌"}
print("before(hint):", stats_of(c.find(q).hint([("$natural", 1)]).explain()))
print("after(index):", stats_of(c.find(q).explain()))
```

> `cursor.explain()` 在 pymongo 3.11 可直接用；默认 verbosity 已包含 `executionStats`。  
> 行数/键数口径与 `mongosh` 的 `.explain("executionStats")` 一致。

## 3. F1 角色面板：`GET /api/char/<name>` 的底层查询

查询：`characters.find({"name": "影歌"})`（接口层 `find_one`，返回 1 个完整文档，含整个 `inventory[]` 与 `affixes[]`）。

| 指标                    | 建索引前（`$natural:1`，COLLSCAN） | 建索引后（name 唯一索引，IXSCAN→FETCH） | 说明                         |
| :-------------------- | :-------------------------- | :--------------------------- | :------------------------- |
| winningPlan 关键 stage  | COLLSCAN（预期）                | IXSCAN → FETCH（预期）           | 实测填                        |
| `nReturned`           | 1                           | 1                            | 同一角色                       |
| `totalKeysExamined`   | 0                           | 1（预期）                        |                            |
| `totalDocsExamined`   | 500（预期，= 角色总数）              | 1（预期）                        | **核心对比数字**                 |
| `executionTimeMillis` | 待实测                         | 待实测                          | 小数据量下差距小，看 docsExamined 更硬 |

> 讲解口径：**建索引前扫 500 个文档，建完只扫 1 个**——不是"感觉快"，是 `totalDocsExamined` 从 N 降到 1。  
> 另：面板只发 1 次 `find_one`，`inventory[].name` 是应用层用 50 条模板缓存回填，**不是每条 `$lookup`**。

## 4. F2 定位更新：`arrayFilters` 的定位条件

查询：`characters.find({"inventory.instance_id": "<演示装备id>"})`（`enhance` 的 filter 与它同形）。

```python
q2 = {"inventory.instance_id": "it_70251"}   # 契约 v1.1 锚点：T_MAGE_WEAPON_02 / it_70251
print("before:", stats_of(c.find(q2).hint([("$natural", 1)]).explain()))
print("after :", stats_of(c.find(q2).explain()))   # 走 inventory.instance_id 多键索引
```

| 指标                  | `$natural:1`                                                                             | 走 `inventory.instance_id` 多键索引（M1 `indexes.py`） |
| :------------------ | :--------------------------------------------------------------------------------------- | :---------------------------------------------- |
| `totalDocsExamined` | 500（预期）                                                                                  | 1（预期）                                           |
| `totalKeysExamined` | 0                                                                                        | 1（预期）                                           |
| 更新写法                | `$set:{"inventory.$[e].durability":...}` + `arrayFilters:[{"e.instance_id":"it_70251"}]` | 同左（不是按下标 `inventory.2` 硬指）                      |

## 5. F3 聚合：`GET /api/class/stats`

```python
import json

pipe = [
    {"$match": {"inventory.0": {"$exists": True}}},   # ★ 先压范围再 unwind
    {"$unwind": "$inventory"},
    {"$lookup": {"from": "item_templates", "localField": "inventory.template_id",
                 "foreignField": "template_id", "as": "tpl"}},
    {"$unwind": "$tpl"},
    # 契约 v1.1 公式：round(base_power*(1+0.12*enhance)) + Σ(value*权重)
    # 权重：crit 1500 · haste 1200 · int/str/agi 6 · atk/def 8 · hp 0.5；耐久不进公式
    {"$project": {"class": 1, "item_power": {"$add": [
        {"$round": [{"$multiply": [
            "$tpl.base_power",
            {"$add": [1, {"$multiply": [0.12, "$inventory.enhance"]}]}]}, 0]},
        {"$sum": {"$map": {"input": {"$ifNull": ["$inventory.affixes", []]}, "as": "a",
            "in": {"$multiply": ["$$a.value", {"$switch": {"branches": [
                {"case": {"$eq": ["$$a.key", "crit"]}, "then": 1500},
                {"case": {"$eq": ["$$a.key", "haste"]}, "then": 1200},
                {"case": {"$eq": ["$$a.key", "int"]}, "then": 6},
                {"case": {"$eq": ["$$a.key", "str"]}, "then": 6},
                {"case": {"$eq": ["$$a.key", "agi"]}, "then": 6},
                {"case": {"$eq": ["$$a.key", "atk"]}, "then": 8},
                {"case": {"$eq": ["$$a.key", "def"]}, "then": 8},
                {"case": {"$eq": ["$$a.key", "hp"]}, "then": 0.5},
            ], "default": 0}}]}}]}}]}}},
    {"$group": {"_id": {"char_id": "$_id", "cls": "$class"}, "power": {"$sum": "$item_power"}}},
    {"$group": {"_id": "$_id.cls", "player_count": {"$sum": 1},
                "avg_power": {"$avg": "$power"}, "max_power": {"$max": "$power"}}},
    {"$project": {"_id": 0, "class": "$_id", "player_count": 1,
                  "avg_power": {"$round": ["$avg_power", 1]}, "max_power": {"$toInt": "$max_power"}}},
    {"$sort": {"class": 1}},
]

# 聚合 explain（pymongo 下没有 cursor.explain("executionStats").aggregate()，用 explain 命令）
plan = db.command("explain", {"aggregate": "characters", "pipeline": pipe, "cursor": {}},
                  verbosity="executionStats")
print(json.dumps(plan, ensure_ascii=False, default=str)[:2000])   # 关注 $cursor 阶段的 executionStats

# 三职业实际输出
out = list(c.aggregate(pipe, allowDiskUse=True))
print(json.dumps(out, ensure_ascii=False, indent=2))
```

> 模板战力字段若在 `docs/数据模型.md` 里不叫 `base_power`，需同步改上面 `$tpl.base_power`  
> 与 `db/F3_power.py` 的 `TPL_POWER_FIELD`（脚本 0 号步骤会先做字段预检）。

| 指标                          | 值（待实测）                    |
| :-------------------------- | :------------------------ |
| `$unwind` 前 `$match` 命中角色数  | 待填（预期 = 500 − 空背包角色）      |
| `$unwind` 展开后的装备实例数         | 待填（预期 ≈ 6000）             |
| 聚合耗时 ms / 是否 `allowDiskUse` | 待填 / `allowDiskUse: true` |
| 三职业输出                       | 待填（直接贴 `out`）             |

> 讲解口径（老师问"`$unwind` 会不会撑爆内存"）：  
> ① `$unwind` 会把文档数放大（500 → ~6000），所以**在它前面先 `$match` 压范围**；  
> ② 本数据量 < 50MB，管道可全部在内存完成；接口留了 `allowDiskUse` 兜底；  
> ③ 聚合统计本身关系库 `GROUP BY` 也能做——**这不是我们核心卖点，卖点是内嵌后不用额外建统计表/不需要多表 JOIN 才能拿到明细**，数字只用来证明"能跑、不慢"。

## 6. F4 多态词条查询

```python
q4 = {"inventory.affixes.key": "crit"}   # 或 $elemMatch + $type:"int"/"double"（见 db/F4_polymorphic.py）
print("before:", stats_of(c.find(q4).hint([("$natural", 1)]).explain()))
print("after :", stats_of(c.find(q4).explain()))   # 走 inventory.affixes.key 多键索引（若 M1 已建）
print("有词条的装备数:", c.count_documents({"inventory.affixes.0": {"$exists": True}}))
```

| 指标                  | `$natural:1`                           | 多键索引 `inventory.affixes.key`   |
| :------------------ | :------------------------------------- | :----------------------------- |
| `totalDocsExamined` | 500（预期）                                | 待实测（≤ 命中角色数）                   |
| `totalKeysExamined` | 0                                      | 待实测（多键索引按词条数展开，可能 > 文档数——要能解释） |
| 0 词条装备件数（F4 边界）     | 待填（跑 `python3 db/F4_polymorphic.py` ①） | 同左                             |

> 讲解口径：多键索引把「数组里每个元素」各建一条索引项，所以 `totalKeysExamined` 可能大于文档数，这是正常的；  
> 它换来的是不必扫全部 500 个文档。若 M1 未建该索引，此处如实写「未建索引 → COLLSCAN 500」，并把索引建议交给 M1。

## 7. 结论（实测后补 3 句）

1. F1：`totalDocsExamined` 由 \______ 降到 \_____\_，对应"一次读全、1 次 I/O"。
2. F3：`$match` 在 `$unwind` 前，展开后 \______ 条，耗时 \______ ms，三职业结果 \_____\_。
3. F4：多态字段查询无需 DDL，扫描文档数由 \______ 降至 \_____\_；空词条装备 \______ 件。

## 8. 复现记录（验收用）

| 日期 | 执行人        | 命令/脚本                                                                                               | 输出留存        |
| :- | :--------- | :-------------------------------------------------------------------------------------------------- | :---------- |
| 待填 | y-huang-88 | `python3 db/F1_read.py` / `python3 db/F3_power.py` / `python3 db/F4_polymorphic.py` + 上面 explain 片段 | 待填（txt 或截图） |
