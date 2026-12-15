#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
M3 工具：从 M1 的真实生成数据（data/*.jsonl）抽取 MOCK 模式所需的演示数据。

为什么这样做（而不是手写示例 JSON）：
  MOCK 模式是"不等 M2 接口就能先把页面写完"的并行手段（接口契约 §5）。
  如果 MOCK 里手填一套假数字（比如随便编 12 件装备），切到真实库时页面一定对不上。
  这里直接读 data/gen_chars.py（seed=20261214）的确定性输出，
  所以 MOCK 里的"影歌 / 阿-木 / 小七 / 满仓角色"与真实 MongoDB 里的文档逐字段一致：
    影歌 = 法师 / Lv47 / gold 12800 / 12 件 / version 12 / power 7308
    星辉权杖 T_MAGE_WEAPON_03 = price 2600 / base_power 386  -> 结算 12800-2600=10200, 7308+386=7694

用法（仓库根目录）：
    python data/gen_chars.py          # 先生成 jsonl（可重复，结果一致）
    python web/build_mock_data.py     # 产出 web/mock_data.json 与 web/catalog.js
"""
import json
import os
import sys
from collections import defaultdict

WEB_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(WEB_DIR)
DATA_DIR = os.path.join(ROOT, "data")

MOCK_CHAR_NAMES = ["影歌", "阿-木", "小七"]  # 契约示例 + 单件边界 + 普通角色
EXTRA_FULL_CHARS = 1                         # 再取 1 个"背包满 24 格"的角色，演示 F2 边界
LOG_WINDOW_DAYS = 30                         # 与 TTL 索引 expireAfterSeconds=2592000 对齐
MIN_TS = "2026-11-14T09:00:00+08:00"         # NOW(2026-12-14T09:00+08:00) - 30 天


def read_jsonl(name):
    path = os.path.join(DATA_DIR, name)
    if not os.path.exists(path):
        sys.exit("缺少 %s，请先在仓库根目录运行：python data/gen_chars.py" % path)
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main():
    templates = read_jsonl("item_templates.jsonl")
    characters = read_jsonl("characters.jsonl")
    logs = read_jsonl("battle_logs.jsonl")

    by_name = {c["name"]: c for c in characters}
    picked = [by_name[n] for n in MOCK_CHAR_NAMES]
    full_chars = [c for c in characters if len(c["inventory"]) == 24 and c["name"] not in MOCK_CHAR_NAMES]
    picked += full_chars[:EXTRA_FULL_CHARS]
    picked_names = [c["name"] for c in picked]

    # 日志：只保留 TTL 之后还活着的（ts >= 30 天前），按 ts 倒序
    log_map = defaultdict(list)
    for row in logs:
        if row["player"] in picked_names and row["ts"] >= MIN_TS:
            log_map[row["player"]].append({"ts": row["ts"], "action": row["action"], "detail": row["detail"]})
    for name in log_map:
        log_map[name].sort(key=lambda r: r["ts"], reverse=True)

    # 职业统计（F3 的真实期望值，给 M2 对照用）
    agg = defaultdict(list)
    for c in characters:
        agg[c["class"]].append(c["stats"]["power"])
    class_stats = []
    for cls in ["warrior", "mage", "rogue"]:
        vals = agg[cls]
        class_stats.append({
            "class": cls,
            "player_count": len(vals),
            "avg_power": round(sum(vals) / len(vals), 1),
            "max_power": max(vals),
        })

    mock = {
        "_source": "data/gen_chars.py (seed=20261214) 抽取；与真实 MongoDB 数据逐字段一致",
        "_note": "MOCK 模式只读这份数据；真实模式不读它，走 server/api_query.py",
        "now": "2026-12-14T09:00:00+08:00",
        "templates": templates,
        "characters": picked,
        "logs": {n: log_map.get(n, []) for n in picked_names},
        "class_stats": class_stats,
    }
    out_json = os.path.join(WEB_DIR, "mock_data.json")
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(mock, f, ensure_ascii=False, indent=1)

    # 前端结算下拉框用的静态模板目录（只含公开字段：id/名字/槽位/职业/价格/基础战力）
    catalog = [{
        "template_id": t["template_id"],
        "name": t["name"],
        "slot": t["slot"],
        "class_tag": t["class_tag"],
        "price": t["price"],
        "base_power": t["base_power"],
    } for t in templates]
    out_catalog = os.path.join(WEB_DIR, "catalog.js")
    with open(out_catalog, "w", encoding="utf-8") as f:
        f.write("// 由 web/build_mock_data.py 从 data/item_templates.jsonl 生成（50 条模板，只读参考数据）\n")
        f.write("// 用途：结算下拉框展示模板 id / 价格 / 基础战力；真正的扣款与战力计算由后端完成\n")
        f.write("window.ITEM_TEMPLATES = " + json.dumps(catalog, ensure_ascii=False) + ";\n")

    print("mock_data.json  ->", len(picked), "角色:", " / ".join(picked_names))
    print("                  templates=%d  logs=%s" % (
        len(templates), {n: len(log_map.get(n, [])) for n in picked_names}))
    print("class_stats     ->", json.dumps(class_stats, ensure_ascii=False))
    print("catalog.js      ->", len(catalog), "条模板")


if __name__ == "__main__":
    main()
