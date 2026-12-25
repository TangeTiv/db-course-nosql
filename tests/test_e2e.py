#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一键自检（端到端冒烟）：只用标准库 urllib，不依赖 pymongo。

用法（在宿主机、仓库根目录跑）：
    python tests/test_e2e.py                       # 默认打 http://127.0.0.1:8080（Docker 用法）
    python tests/test_e2e.py --base http://192.168.174.130:8080   # 虚拟机 VM 用法

⚠️ 这个脚本会**真的改库**（影歌的 version/gold/耐久/背包会变）。
   跑完想看干净状态：在 VM 上执行
       cd /home/tanwei/game-import && python3 load_pymongo.py --drop && python3 indexes.py
   再等 60~75s（TTL 删 30 天前日志）。
   **答辩前 30 分钟不要跑它**，或者跑完按上面复位。
"""
import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((bool(cond), name, detail))
    print(("  PASS " if cond else "  FAIL ") + name + (("  | " + detail) if detail else ""))
    return cond


def call(base, method, path, body=None, raw=False):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            text = r.read().decode("utf-8", "replace")
            return r.status, (text if raw else _j(text))
    except urllib.error.HTTPError as e:
        text = e.read().decode("utf-8", "replace")
        return e.code, (text if raw else _j(text))


def _j(text):
    try:
        return json.loads(text)
    except Exception:
        return {"_raw": text[:200]}


def q(s):
    return urllib.parse.quote(s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("E2E_BASE", "http://127.0.0.1:8080"))
    base = ap.parse_args().base.rstrip("/")

    print("== T1 服务与健康 ==")
    st, js = call(base, "GET", "/api/health")
    d = js.get("data") or {}
    check("GET /api/health 200", st == 200)
    check("mode == live（不是 mock / fallback）", d.get("mode") == "live", str(d.get("mode")))
    check("contract == v1.1", d.get("contract") == "v1.1", str(d.get("contract")))
    st, html = call(base, "GET", "/", raw=True)
    check("首页 HTML 可打开", st == 200 and "幻境装备台" in html, str(st))
    st, _ = call(base, "GET", "/mock_data.json")
    check("静态白名单挡 .json（/mock_data.json → 404）", st == 404, str(st))

    print("== T2 F1 面板：影歌 干净初态 ==")
    st, js = call(base, "GET", "/api/char/" + q("影歌"))
    c = js.get("data") or {}
    inv = c.get("inventory") or []
    check("GET 影歌 200", st == 200)
    check("power == 7308", c.get("stats", {}).get("power") == 7308, str(c.get("stats")))
    check("version == 12（初态；若之前跑过测试则不是 12）", c.get("version") == 12, str(c.get("version")))
    check("inventory 12 件", len(inv) == 12, str(len(inv)))
    check("gold == 12800", c.get("gold") == 12800, str(c.get("gold")))
    it = next((x for x in inv if x.get("instance_id") == "it_70251"), None)
    check("it_70251 耐久 87 / enhance 6", bool(it) and it.get("durability") == 87 and it.get("enhance") == 6,
          str(it and (it.get("durability"), it.get("enhance"))))
    check("inventory[].name 已回填（秘银法杖）", bool(it) and it.get("name") == "秘银法杖", str(it and it.get("name")))

    print("== T3 F2 enhance：arrayFilters 定位更新 ==")
    st, js = call(base, "POST", "/api/char/" + q("影歌") + "/enhance", {"instance_id": "it_70251", "delta": -1})
    dd = js.get("data") or {}
    check("enhance 200", st == 200)
    check("durability 87→86", dd.get("durability") == 86, str(dd.get("durability")))
    check("power 不变 7308（耐久不进公式）", dd.get("power") == 7308, str(dd.get("power")))
    check("version 12→13（写操作都 +1）", dd.get("version") == 13, str(dd.get("version")))
    st, js = call(base, "GET", "/api/char/" + q("影歌"))
    c2 = js["data"]
    it2 = next(x for x in c2["inventory"] if x["instance_id"] == "it_70251")
    check("已落库：耐久 86 / version 13", it2["durability"] == 86 and c2["version"] == 13)
    others_ok = all(x["durability"] == 80 if x["instance_id"] == "it_45625" else True for x in c2["inventory"])
    check("其它装备未被误改（抽查 it_45625 仍 80）", others_ok)

    print("== T4 参数校验 & 错误码 ==")
    st, js = call(base, "POST", "/api/char/" + q("影歌") + "/enhance", {"instance_id": "it_70251", "delta": 0})
    check("delta=0 → 400 BAD_PARAM", st == 400 and js.get("code") == "BAD_PARAM", "%s %s" % (st, js.get("code")))
    st, js = call(base, "POST", "/api/char/" + q("影歌") + "/enhance", {"instance_id": "it_70251", "delta": 99})
    check("delta=99 → 400 BAD_PARAM", st == 400 and js.get("code") == "BAD_PARAM", "%s %s" % (st, js.get("code")))
    st, js = call(base, "POST", "/api/char/" + q("影歌") + "/enhance", {"instance_id": "it_00000", "delta": -1})
    check("不存在实例 → 404 ITEM_NOT_FOUND", st == 404 and js.get("code") == "ITEM_NOT_FOUND", "%s %s" % (st, js.get("code")))
    st, js = call(base, "GET", "/api/char/" + q("不存在的人"))
    check("不存在角色 → 404 CHAR_NOT_FOUND", st == 404 and js.get("code") == "CHAR_NOT_FOUND", "%s %s" % (st, js.get("code")))
    st, js = call(base, "GET", "/api/nope")
    check("未知接口 → 404 NOT_FOUND", st == 404 and js.get("code") == "NOT_FOUND", "%s %s" % (st, js.get("code")))

    print("== T5 discard 删除：$pull + 重算 stats ==")
    st, js = call(base, "POST", "/api/char/" + q("影歌") + "/discard", {"instance_id": "it_45625", "version": 13})
    dd = js.get("data") or {}
    check("discard 200", st == 200, str(js)[:120])
    check("power 7308→6752（−556，掉了=重算了 stats）", dd.get("power") == 6752, str(dd.get("power")))
    check("inventory_count 11", dd.get("inventory_count") == 11, str(dd.get("inventory_count")))
    check("version 13→14", dd.get("version") == 14, str(dd.get("version")))

    print("== T6 F5+F6 settle：单文档原子 + 乐观锁 ==")
    st, js = call(base, "POST", "/api/char/" + q("影歌") + "/settle",
                  {"instance_id": "T_MAGE_WEAPON_03", "version": 14})
    dd = js.get("data") or {}
    check("settle 200", st == 200, str(js)[:120])
    check("gold 10200", dd.get("gold") == 10200, str(dd.get("gold")))
    check("power 7138（6752+386 裸装 0 词条）", dd.get("power") == 7138, str(dd.get("power")))
    check("inventory_count 12", dd.get("inventory_count") == 12, str(dd.get("inventory_count")))
    check("version 14→15", dd.get("version") == 15, str(dd.get("version")))
    st, js = call(base, "POST", "/api/char/" + q("影歌") + "/settle",
                  {"instance_id": "T_MAGE_WEAPON_03", "version": 14})
    check("同 version 再 settle → 409 VERSION_CONFLICT",
          st == 409 and js.get("code") == "VERSION_CONFLICT", "%s %s" % (st, js.get("code")))
    st, js = call(base, "GET", "/api/char/" + q("影歌"))
    check("冲突后只扣一次钱（gold 仍 10200）", js["data"]["gold"] == 10200, str(js["data"]["gold"]))

    print("== T7 F3 聚合 & F7 日志 ==")
    st, js = call(base, "GET", "/api/class/stats")
    rows = {r["class"]: r for r in (js.get("data") or [])}
    check("class/stats 3 职业", set(rows) == {"warrior", "mage", "rogue"}, str(sorted(rows)))
    check("人数 170/168/162", [rows[k]["player_count"] for k in ("warrior", "mage", "rogue")] == [170, 168, 162],
          str([rows.get(k, {}).get("player_count") for k in ("warrior", "mage", "rogue")]))
    check("warrior 均 7150.5 / 最大 18230",
          rows["warrior"]["avg_power"] == 7150.5 and rows["warrior"]["max_power"] == 18230,
          str((rows["warrior"]["avg_power"], rows["warrior"]["max_power"])))
    check("mage 均值随影歌变化（≈6771.6，证明实时聚合）", abs(rows["mage"]["avg_power"] - 6771.6) < 0.2,
          str(rows["mage"]["avg_power"]))
    st, js = call(base, "GET", "/api/logs/" + q("影歌") + "?limit=3")
    logs = js.get("data") or []
    check("logs 200 且 3 条", st == 200 and len(logs) == 3, str(len(logs)))
    check("最新三条倒序 settle/discard/enhance",
          [x["action"] for x in logs] == ["settle", "discard", "enhance"],
          str([x.get("action") for x in logs]))
    check("ts 是 ISO 字符串且递减", all("T" in x["ts"] for x in logs) and logs[0]["ts"] >= logs[-1]["ts"],
          logs[0]["ts"])

    print("== T8 边界 ==")
    st, js = call(base, "POST", "/api/char/" + q("冰痕") + "/settle",
                  {"instance_id": "T_WARRIOR_WEAPON_03", "version": 1})
    check("冰痕（24 格满）→ 409 INVENTORY_FULL",
          st == 409 and js.get("code") == "INVENTORY_FULL", "%s %s" % (st, js.get("code")))
    st, js = call(base, "GET", "/api/char/" + q("阿-木"))
    check("阿-木（连字符名 + 1 件）200", st == 200 and len(js["data"]["inventory"]) == 1, str(st))
    st, js = call(base, "GET", "/api/char/" + q("小七"))
    gold, ver = js["data"]["gold"], js["data"]["version"]
    if gold < 2600:
        st, js = call(base, "POST", "/api/char/" + q("小七") + "/settle",
                      {"instance_id": "T_MAGE_WEAPON_03", "version": ver})
        check("小七金币不足 → 409 GOLD_NOT_ENOUGH",
              st == 409 and js.get("code") == "GOLD_NOT_ENOUGH", "%s %s" % (st, js.get("code")))
    else:
        print("  SKIP 小七 金币 %d 足够，跳过 GOLD_NOT_ENOUGH 分支（可用其它穷角色测）" % gold)

    print("== T9 网关防护 ==")
    for p in ("/../README.md", "/%2e%2e/README.md", "/static/../README.md", "/api/../README.md"):
        st, _ = call(base, "GET", p)
        check("目录穿越被拒 " + p, st == 404, str(st))
    st, _ = call(base, "GET", "/api/health")
    check("探测后服务仍健康", st == 200)

    bad = [r for r in RESULTS if not r[0]]
    print("\n===== 汇总：%d 项，通过 %d，失败 %d =====" % (len(RESULTS), len(RESULTS) - len(bad), len(bad)))
    if bad:
        for _, n, dt in bad:
            print("  FAIL:", n, dt)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
