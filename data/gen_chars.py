#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据生成器：游戏角色装备系统（MongoDB）
只用标准库，确定性随机（seed=20261214），重跑结果完全一致。

产出三个 JSONL（导入用）：
  data/item_templates.jsonl   50 条   装备模板（被引用，改一次全体生效）
  data/characters.jsonl      500 条   角色文档（内嵌 inventory[] + affixes[]）
  data/battle_logs.jsonl   50000 条   战斗日志（独立集合，挂 TTL，1/3 已过 30 天）

战力公式（F3 聚合必须能复现它，所以写死在这里）：
  item_power = round(base_power * (1 + 0.12 * enhance)) + sum(affix 贡献)
  affix 贡献 = value * AFFIX_WEIGHT[key]
  stats.power = 该角色所有装备的 item_power 之和（= 装备总战力）
  stats.attack / defense = 各件 round(base_attack/ defense * (1 + 0.12*enhance)) 之和

刻意制造的边界（答辩时用来证明"我们想到了"）：
  * 40 个角色背包满 24 格（8%）            -> F2 边界
  * 5% 的装备实例词条为 0 条                -> F4 多态
  * 1 个角色只有 1 件装备                   -> "只有一件"边界
  * 约 40% 的角色金币 < 3000                -> 结算接口 GOLD_NOT_ENOUGH 可测
  * 1/3 的日志时间早于 30 天前              -> TTL 索引建完能看见数量下降
  * "影歌"固定为法师 / 47 级 / 12800 金币 / 12 件 / version 12，与接口契约示例一致
"""
import json
import random
from datetime import datetime, timedelta, timezone

SEED = 20261214
rng = random.Random(SEED)
TZ = timezone(timedelta(hours=8))
NOW = datetime(2026, 12, 14, 9, 0, 0, tzinfo=TZ)

CLASSES = [("warrior", "战士", 170), ("mage", "法师", 168), ("rogue", "刺客", 162)]
SLOTS = ["weapon", "armor", "helm", "boots", "ring"]
SLOT_CN = {"weapon": "武器", "armor": "护甲", "helm": "头盔", "boots": "战靴", "ring": "戒指"}

AFFIX_WEIGHT = {"crit": 1500, "haste": 1200, "int": 6, "str": 6, "agi": 6,
                "atk": 8, "def": 8, "hp": 0.5}
AFFIX_POOL = {
    "warrior": ["str", "atk", "def", "hp"],
    "mage": ["int", "crit", "haste", "hp"],
    "rogue": ["agi", "crit", "haste", "atk"],
    "any": ["hp", "atk", "def"],
}
INT_KEYS = {"int", "str", "agi", "atk", "def", "hp"}
PCT_KEYS = {"crit", "haste"}

# ---------- 模板 ----------
WEAPON_NAMES = {
    "warrior": ["铁剑", "精钢长剑", "断岳巨斧", "裂空战刀"],
    "mage": ["学徒短杖", "秘银法杖", "星辉权杖", "深渊魔杖"],
    "rogue": ["匕首", "疾风匕首", "影刃短刀", "毒牙匕"],
    "any": ["试炼木剑"],
}
ARMOR_NAMES = {
    "warrior": ["皮甲", "锁子甲", "板甲", "龙鳞胸甲"],
    "mage": ["学徒长袍", "秘银长袍", "星纹法袍", "虚空斗篷"],
    "rogue": ["夜行衣", "影纹皮甲", "轻灵胸衣", "夜幕斗篷"],
    "any": ["麻布衣"],
}
HELM_NAMES = {
    "warrior": ["铁盔", "钢制头盔", "狮头战盔", "泰坦面甲"],
    "mage": ["布帽", "秘银头冠", "星辉冠冕", "贤者之冠"],
    "rogue": ["布巾", "面罩", "影纹头巾", "鹰眼兜帽"],
    "any": ["草帽"],
}
BOOTS_NAMES = {
    "warrior": ["皮靴", "铁靴", "战靴", "踏云重靴"],
    "mage": ["布鞋", "秘银便鞋", "星纹长靴", "虚空行靴"],
    "rogue": ["轻便鞋", "影步靴", "疾风战靴", "夜行鞋"],
    "any": ["草鞋"],
}
RING_NAMES = {
    "warrior": ["铜戒", "钢戒", "力量指环", "泰坦之戒"],
    "mage": ["木戒", "秘银指环", "星辉之戒", "贤者指环"],
    "rogue": ["铜戒", "银戒", "敏捷指环", "影蛇之戒"],
    "any": ["素圈戒"],
}
RING_NAMES_ALT = ["铜戒", "银戒"]  # rogue 与 warrior 的铜戒重名，用后缀规避
NAME_POOL = {"weapon": WEAPON_NAMES, "armor": ARMOR_NAMES, "helm": HELM_NAMES,
             "boots": BOOTS_NAMES, "ring": RING_NAMES}
SLOT_ABBR = {"weapon": "WEAPON", "armor": "ARMOR", "helm": "HELM", "boots": "BOOTS", "ring": "RING"}


def build_templates():
    """50 个模板：每职业每槽位 3 个（3×5×3=45）+ 5 个通用（class_tag=any，每槽位 1 个）。"""
    out, seq, used = [], {}, set()

    def add(cls_tag, slot):
        pool = NAME_POOL[slot][cls_tag]
        idx = seq.get((cls_tag, slot), 0)
        seq[(cls_tag, slot)] = idx + 1
        name = pool[idx % len(pool)]
        # 重名规避：跨职业同槽位撞名时加职业前缀
        if name in used:
            cn = next(cn for k, cn, _ in CLASSES if k == cls_tag) if cls_tag != "any" else "通用"
            name = cn + name
        used.add(name)
        n = seq[(cls_tag, slot)]
        tier = 1 + (n - 1)  # 1,2,3 三档，数值递增
        base_power = 120 + 90 * tier + rng.randint(-10, 10)
        return {
            "template_id": f"T_{cls_tag.upper()}_{SLOT_ABBR[slot]}_{n:02d}",
            "name": name,
            "slot": slot,
            "class_tag": cls_tag,
            "price": 800 * tier + rng.choice([0, 100, 200]),
            "base_power": base_power,
            "base_attack": (base_power // 4) if slot in ("weapon", "ring") else 0,
            "base_defense": (base_power // 5) if slot in ("armor", "helm", "boots") else 0,
            "max_affix": 3 if tier == 3 else (2 if tier == 2 else 1),
            "affix_pool": AFFIX_POOL[cls_tag],
        }

    for cls_tag, _, _ in CLASSES:
        for slot in SLOTS:
            for _ in range(3):
                out.append(add(cls_tag, slot))
    for slot in SLOTS:
        out.append(add("any", slot))
    return out


def affix_count(tpl, force_zero=False):
    """零词条只来自强制 5%（force_zero），其余必为 1..m 条，且偏向满词条。"""
    if force_zero:
        return 0
    m = tpl["max_affix"]
    if m == 1:
        return 1
    if m == 2:
        return rng.choice([1, 2])
    return rng.choice([1, 2, 2, 3])


def make_affixes(tpl, force_zero=False):
    n = affix_count(tpl, force_zero)
    keys = rng.sample(tpl["affix_pool"], min(n, len(tpl["affix_pool"])))
    out = []
    for k in keys:
        if k in PCT_KEYS:
            v = round(rng.uniform(0.03, 0.15), 2) if k == "crit" else round(rng.uniform(0.02, 0.10), 2)
        elif k == "hp":
            v = rng.randint(50, 300)
        else:
            v = rng.randint(8, 40)
        out.append({"key": k, "value": v})
    return out


def item_power(tpl, enhance, affixes):
    p = round(tpl["base_power"] * (1 + 0.12 * enhance))
    for a in affixes:
        p += a["value"] * AFFIX_WEIGHT[a["key"]]
    return round(p)


def build_characters(templates):
    """500 个角色。前 3 个特殊：影歌（契约示例）、阿-木（带连字符，测路由/URL 编码）、1 件装备边界。"""
    by_class = {}
    for t in templates:
        by_class.setdefault(t["class_tag"], []).append(t)

    # 名字池：2-3 个汉字，保证唯一
    surnames = "影夜风霜月雪岚星云墨青白玄苍炎冰雷石林木火水金土"
    givens = "歌澜羽痕宸梧澈珩玥翎眠舟晏昭砚霓绯烬屿珩"
    names, seen = [], set()
    forced = ["影歌", "阿-木", "小七"]
    for n in forced:
        names.append(n); seen.add(n)
    while len(names) < 500:
        nm = rng.choice(surnames) + rng.choice(givens)
        if len(names) % 7 == 0:
            nm += rng.choice(givens)
        if nm not in seen:
            seen.add(nm); names.append(nm)

    # 职业分配：170/168/162；影歌必须是法师
    cls_list = []
    for c, _, cnt in CLASSES:
        cls_list += [c] * cnt
    # 影歌占 mage 的第一个名额
    cls_list.remove("mage")
    cls_list = ["mage"] + cls_list

    used_ids = set()

    def new_iid():
        while True:
            x = f"it_{rng.randint(10000, 99999):05d}"
            if x not in used_ids:
                used_ids.add(x)
                return x

    out = []
    full_backpack_idx = set(rng.sample(range(3, 500), 40))  # 40 个满 24 格（不动前 3 个特殊角色）
    for i, name in enumerate(names):
        cls_tag = cls_list[i]
        if i == 0:  # 影歌
            level, gold, version, inv_n = 47, 12800, 12, 12
        elif i == 1:  # 阿-木：只有一件
            level, gold, version, inv_n = rng.randint(5, 20), rng.randint(200, 9000), 1, 1
        elif i == 2:  # 小七
            level, gold, version, inv_n = rng.randint(5, 40), rng.randint(500, 12000), 1, rng.randint(5, 12)
        elif i in full_backpack_idx:
            level, gold, version, inv_n = rng.randint(10, 60), rng.randint(0, 20000), rng.randint(1, 40), 24
        else:
            # 约 40% 的角色金币 < 3000（结算接口 GOLD_NOT_ENOUGH 可测）
            gold = rng.randint(300, 2999) if rng.random() < 0.40 else rng.randint(3000, 30000)
            level, version, inv_n = rng.randint(1, 60), rng.randint(1, 40), rng.randint(3, 18)

        cand = by_class[cls_tag] + by_class["any"]
        inv = []
        for _ in range(inv_n):
            tpl = rng.choice(cand)
            force_zero = rng.random() < 0.05  # 5% 零词条
            enh = rng.randint(0, 9)
            aff = make_affixes(tpl, force_zero)
            inv.append({
                "instance_id": new_iid(),
                "template_id": tpl["template_id"],
                "enhance": enh,
                "durability": 0 if rng.random() < 0.02 else rng.randint(1, 100),
                "slot": tpl["slot"],
                "affixes": aff,
            })

        # instance_id 全局唯一（碰撞就重抽）
        atk = def_ = power = 0
        for it in inv:
            tpl = next(t for t in templates if t["template_id"] == it["template_id"])
            atk += round(tpl["base_attack"] * (1 + 0.12 * it["enhance"]))
            def_ += round(tpl["base_defense"] * (1 + 0.12 * it["enhance"]))
            power += item_power(tpl, it["enhance"], it["affixes"])

        out.append({
            "player_id": 1001 + i,
            "name": name,
            "class": cls_tag,
            "level": level,
            "gold": gold,
            "stats": {"attack": atk, "defense": def_, "power": power},
            "inventory": inv,
            "version": version,
            "updated_at": NOW.isoformat(),
        })
    # 校验 instance_id 唯一
    ids = [it["instance_id"] for c in out for it in c["inventory"]]
    assert len(ids) == len(set(ids)), f"instance_id 撞了：{len(ids)} vs {len(set(ids))}"
    assert len(out) == 500 and len({c['name'] for c in out}) == 500
    return out


def build_logs(characters, n=50000):
    actions = ["enhance", "settle", "battle", "equip"]
    out = []
    for _ in range(n):
        c = rng.choice(characters)
        # 1/3 的时间在 30 天前（TTL 演示用）
        if rng.random() < 1 / 3:
            ts = NOW - timedelta(days=rng.randint(31, 45), hours=rng.randint(0, 23))
        else:
            ts = NOW - timedelta(days=rng.randint(0, 29), hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
        act = rng.choice(actions)
        detail = {"enhance": f"{rng.choice(['铁剑', '秘银法杖', '疾风匕首'])} 耐久 87 → 86",
                  "settle": "副本结算获得 1 件装备",
                  "battle": f"击杀 {rng.choice(['哥布林', '石像鬼', '暗影狼'])}，获得 {rng.randint(10, 500)} 金币",
                  "equip": "更换武器"}[act]
        out.append({"ts": ts.isoformat(), "player": c["name"], "action": act, "detail": detail})
    return out


def main():
    templates = build_templates()
    chars = build_characters(templates)
    logs = build_logs(chars)

    with open("data/item_templates.jsonl", "w", encoding="utf-8") as f:
        for t in templates:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    with open("data/characters.jsonl", "w", encoding="utf-8") as f:
        for c in chars:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    with open("data/battle_logs.jsonl", "w", encoding="utf-8") as f:
        for l in logs:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")

    total_items = sum(len(c["inventory"]) for c in chars)
    zero_affix = sum(1 for c in chars for it in c["inventory"] if not it["affixes"])
    full = sum(1 for c in chars if len(c["inventory"]) == 24)
    poor = sum(1 for c in chars if c["gold"] < 3000)
    old_logs = sum(1 for l in logs if l["ts"] < (NOW - timedelta(days=30)).isoformat())

    print("== 落地 ==")
    print(f"  item_templates.jsonl : {len(templates):>6} 条")
    print(f"  characters.jsonl     : {len(chars):>6} 条   装备实例 {total_items} 件")
    print(f"  battle_logs.jsonl    : {len(logs):>6} 条")
    print("== 边界 ==")
    print(f"  满 24 格角色          : {full} (8%)")
    print(f"  零词条装备实例        : {zero_affix} ({zero_affix/total_items*100:.1f}%)")
    print(f"  金币 < 3000 的角色    : {poor} ({poor/len(chars)*100:.1f}%)")
    print(f"  早于 30 天的日志      : {old_logs} ({old_logs/len(logs)*100:.1f}%)  <- TTL 会删掉这些")
    print("== 契约示例角色 ==")
    yg = chars[0]
    print(f"  {yg['name']} / {yg['class']} / Lv{yg['level']} / gold={yg['gold']} / "
          f"inventory={len(yg['inventory'])} / version={yg['version']} / power={yg['stats']['power']}")


if __name__ == "__main__":
    main()
