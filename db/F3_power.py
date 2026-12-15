#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
db/F3_power.py —— M2（y-huang-88）｜F3：内嵌聚合重算战力 + 职业统计

运行（VM 上）：
    python3 db/F3_power.py
运行（宿主机，可选）：
    MONGO_URI="mongodb://192.168.174.130:27017" python3 db/F3_power.py

证明什么：派生字段 stats.power 不需要单独建统计表/物化视图，
          一条聚合管道就能从内嵌 inventory 重算，再按职业分组。

单件装备战力公式（契约 v1.1，与 server/api_query.py 的 _item_power 完全一致）：
    item_power = round(base_power × (1 + 0.12 × enhance)) + Σ(value × 权重)
    权重：crit 1500 · haste 1200 · int/str/agi 6 · atk/def 8 · hp 0.5
    （耐久 durability 不再进战力公式）

注意：
- VM 上没有 mongosh，本脚本用 python3 + pymongo 3.11 写。
- 模板战力字段默认按 docs/数据模型.md 的 `base_power`；若字段名不同，
  用环境变量 TPL_POWER_FIELD=xxx 覆盖，或直接改 BASE_POWER_FIELD。
- $unwind 会把文档数放大（角色 × 装备件数），所以前面必须先 $match 压范围。
"""

import json
import os
import sys

from pymongo import MongoClient

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
DB_NAME = os.environ.get("MONGO_DB", "game")
BASE_POWER_FIELD = os.environ.get("TPL_POWER_FIELD", "base_power")
ENHANCE_STEP = 0.12
AFFIX_WEIGHT = {
    "crit": 1500, "haste": 1200,
    "int": 6, "str": 6, "agi": 6,
    "atk": 8, "def": 8, "hp": 0.5,
}


def _safe_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass


def _affix_weight_expr():
    """聚合里的词条权重查找表（与 AFFIX_WEIGHT / api_query.AFFIX_WEIGHT 一致）。"""
    return {
        "$switch": {
            "branches": [
                {"case": {"$eq": ["$$a.key", k]}, "then": w}
                for k, w in AFFIX_WEIGHT.items()
            ],
            "default": 0,
        }
    }


def _item_power_expr():
    """单件装备战力的聚合表达式（与 api_query._item_power、F3 报告同一公式）。"""
    return {
        "$round": [
            {
                "$add": [
                    {"$round": [
                        {"$multiply": [
                            "$tpl." + BASE_POWER_FIELD,
                            {"$add": [1, {"$multiply": [ENHANCE_STEP, "$inventory.enhance"]}]},
                        ]},
                        0,
                    ]},
                    {"$sum": {"$map": {
                        "input": {"$ifNull": ["$inventory.affixes", []]},
                        "as": "a",
                        "in": {"$multiply": ["$$a.value", _affix_weight_expr()]},
                    }}},
                ]
            },
            0,
        ]
    }


def build_class_stats_pipeline():
    """与 server/api_query.py 的 CLASS_STATS_PIPELINE 逐字同一管道。"""
    return [
        {"$match": {"inventory.0": {"$exists": True}}},     # ★ 先压范围再 unwind
        {"$unwind": "$inventory"},
        {
            "$lookup": {
                "from": "item_templates",
                "localField": "inventory.template_id",
                "foreignField": "template_id",
                "as": "tpl",
            }
        },
        {"$unwind": "$tpl"},
        {"$project": {"class": 1, "item_power": _item_power_expr()}},
        {
            "$group": {
                "_id": {"char_id": "$_id", "cls": "$class"},
                "power": {"$sum": "$item_power"},
            }
        },
        {
            "$group": {
                "_id": "$_id.cls",
                "player_count": {"$sum": 1},
                "avg_power": {"$avg": "$power"},
                "max_power": {"$max": "$power"},
            }
        },
        {
            "$project": {
                "_id": 0,
                "class": "$_id",
                "player_count": 1,
                "avg_power": {"$round": ["$avg_power", 1]},
                "max_power": {"$toInt": "$max_power"},
            }
        },
        {"$sort": {"class": 1}},
    ]


def main():
    _safe_stdout()
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=4000)
    db = client[DB_NAME]
    game = db  # 兼容旧脚本里的变量名

    # 0) 模板字段预检：字段名不对就明确报错，别让聚合静默算出一堆空值
    sample = game.item_templates.find_one({}, {"_id": 0})
    if sample is None:
        print("item_templates 为空：请先导入数据", file=sys.stderr)
        return 1
    if BASE_POWER_FIELD not in sample:
        print("模板字段不是 '%s'，当前模板字段有：%s" % (BASE_POWER_FIELD, sorted(sample.keys())),
              file=sys.stderr)
        print("请对照 docs/数据模型.md，用 TPL_POWER_FIELD=<字段名> 重跑，或改脚本里的 BASE_POWER_FIELD。",
              file=sys.stderr)
        return 2
    pool = sample.get("affix_pool")
    if isinstance(pool, list) and pool and not isinstance(pool[0], str):
        print("⚠ affix_pool 不是字符串数组（示例：%r）；契约 v1.1 约定为字符串数组，请核对数据模型。"
              % (pool[0],), file=sys.stderr)

    # 1) 逐角色重算战力（顺带验证与库里的 stats.power 是否一致）
    per_char_pipe = [
        {"$match": {"inventory.0": {"$exists": True}}},
        {"$unwind": "$inventory"},
        {
            "$lookup": {
                "from": "item_templates",
                "localField": "inventory.template_id",
                "foreignField": "template_id",
                "as": "tpl",
            }
        },
        {"$unwind": "$tpl"},
        {
            "$project": {
                "name": 1,
                "class": 1,
                "item_power": _item_power_expr(),
            }
        },
        {"$group": {"_id": {"id": "$_id", "name": "$name", "cls": "$class"},
                    "power": {"$sum": "$item_power"}}},
        {"$sort": {"power": -1}},
    ]
    recomputed = {r["_id"]["id"]: int(round(r["power"])) for r in
                  game.characters.aggregate(per_char_pipe, allowDiskUse=True)}
    stored_rows = game.characters.find({}, {"_id": 1, "name": 1, "class": 1, "stats.power": 1})
    stored = {}
    meta = {}
    for d in stored_rows:
        stored[d["_id"]] = int((d.get("stats") or {}).get("power", 0))
        meta[d["_id"]] = (d.get("name"), d.get("class"))

    all_ids = set(stored) | set(recomputed)
    diff = []
    for cid in all_ids:
        agg_val = recomputed.get(cid, 0)
        db_val = stored.get(cid, 0)
        if agg_val != db_val:
            diff.append((meta.get(cid, ("?", "?"))[0], agg_val, db_val))

    print("--- 战力重算校验（聚合值 vs 库内 stats.power）---")
    print("角色总数 %d；聚合与库内不一致 %d 个" % (len(all_ids), len(diff)))
    for name, agg_val, db_val in diff[:10]:
        print("  ! %s  聚合=%s  库内=%s" % (name, agg_val, db_val))
    print("\n--- 战力重算 Top 5 ---")
    top = sorted(recomputed.items(), key=lambda kv: kv[1], reverse=True)[:5]
    for cid, power in top:
        name, cls = meta.get(cid, ("?", "?"))
        print("  %s(%s)  聚合=%s  库内stats.power=%s" % (name, cls, power, stored.get(cid, 0)))

    # 2) 按职业统计（GET /api/class/stats 对应的管道）
    by_class = list(game.characters.aggregate(build_class_stats_pipeline(), allowDiskUse=True))
    print("\n--- 按职业战力统计（GET /api/class/stats）---")
    print(json.dumps(by_class, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
