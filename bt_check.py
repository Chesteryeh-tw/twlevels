#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""有效策略健檢（事先登記：preregistration/有效策略健檢_事先登記_20261226.md，判定照那份）

5 條做多策略 × 4 層算法（原本／買不到賣不掉／不重複買／再扣滑價），加大盤環境、逐年、10 檔帳戶模擬。
輸出 data/bt_check.json。用法：python bt_check.py [--limit N]（--limit 只給容器驗程式用）
"""
import os, re, sys, json, math, bisect, random, hashlib, statistics
from collections import defaultdict

import backtest as B

PRE = "preregistration/有效策略健檢_事先登記_20261226.md"
OUT = "data/bt_check.json"
SEED, N_CTL, N_SIM, SLOTS = 20261226, 30, 200, 10
COST, SLIP = B.COST_OVERNIGHT, 0.3
NAMES = {"S1": "貼上軌強勢走→跌破月線", "S2": "貼上軌強勢走＋營收年增", "S3": "營收創 12 個月新高",
         "S4": "營收年增連 3 月 > 20%", "S5": "投信首日大買"}
RULE = {"S1": ("MA", 20), "S2": ("MA", 20), "S3": ("C", 20), "S4": ("C", 20), "S5": ("C", 10)}
B4, C8 = B.PRESETS["b4"][2], B.PRESETS["c8"][2]
SPLIT = "20250901"


def tick(p):
    return .01 if p < 10 else .05 if p < 50 else .1 if p < 100 else .5 if p < 500 else 1 if p < 1000 else 5


def limit_up(pc):
    u = pc * 1.1
    return math.floor(u / tick(u) + 1e-6) * tick(u)


def limit_dn(pc):
    u = pc * .9
    return math.ceil(u / tick(u) - 1e-6) * tick(u)


def walk(st, i, rule):
    """訊號日 i、隔天開盤進。回 dict：n＝抱幾天、ret＝原本報酬；retx、endx＝跌停鎖死順延後；path＝每天收盤的報酬。價格不齊回 None。"""
    kind, m = rule
    c, o, h, l, ma = st["c"], st["o"], st["h"], st["l"], st["ma20"]
    a = i + 1
    L = len(c)
    if i + m + 1 >= L or not o[a] or o[a] <= 0:
        return None
    e = o[a]
    r = lambda p, j: (p * B.af(st, a, j) / e - 1) * 100
    n = m
    if kind == "MA":
        n = next((k for k in range(1, m + 1) if ma[i + k] is not None and c[i + k] < ma[i + k]), m)
        x, px = i + n + 1, o[i + n + 1]
    else:
        x, px = i + n, c[i + n]
    if not px or px <= 0:
        return None
    ret = r(px, x)
    # 跌停鎖死賣不掉 → 下一個開盤
    y, py = x, px
    while y + 1 < L and c[y - 1] and h[y] == l[y] and c[y] <= limit_dn(c[y - 1]) + 1e-6 and o[y + 1]:
        y, py = y + 1, o[y + 1]
    path = [r(c[j], j) for j in range(a, y if kind == "MA" or y > x else y + 1)]
    return dict(n=n, ret=ret, retx=r(py, y), end=st["dates"][y], path=path, delay=y - x,
                nofill=e >= limit_up(c[i]) - 1e-6)


def regime(ab, up):
    if ab >= 60 and up >= 60:
        return "多頭"
    if ab < 40 and up < 40:
        return "空頭"
    if up >= 60:
        return "急跌"
    return "盤整"


def main():
    args = sys.argv[1:]
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else None
    rev = B.load_revenue()
    # code -> {可用日: (年增, 創新高, 連三月>20%)}；連三月要是連續的月份
    r3 = {}
    for code, v in rev.items():
        for k in range(len(v)):
            cut, yoy, nh = v[k]
            ok = False
            if k >= 2:
                ms = [int(v[q][0][:4]) * 12 + int(v[q][0][4:6]) for q in (k - 2, k - 1, k)]
                ok = ms[2] - ms[1] == 1 and ms[1] - ms[0] == 1 and min(v[q][1] for q in (k - 2, k - 1, k)) > .20
            r3[(code, cut)] = ok
    T = {k: [] for k in list(NAMES) + ["K_MA", "K_C20", "K_C10"]}
    bm, reg, days = {}, {}, []

    def collect(day, rows, _bm, krows):
        days.append(day)
        liq = [r for r in rows if r[2]["valE"] is not None and r[2]["valE"] >= 1]
        O, C = [[] for _ in range(21)], [[] for _ in range(21)]
        for r in liq:
            st, i = r[6], r[5]
            e = st["o"][i + 1]
            if not e or e <= 0:
                continue
            for n in range(1, 21):
                if st["c"][i + n]:
                    C[n].append((st["c"][i + n] * B.af(st, i + 1, i + n) / e - 1) * 100)
                if i + n + 1 < len(st["o"]) and st["o"][i + n + 1]:
                    O[n].append((st["o"][i + n + 1] * B.af(st, i + 1, i + n + 1) / e - 1) * 100)
        av = lambda v: sum(v) / len(v) if v else None
        bm[day] = {"MA": [av(v) for v in O], "C": [av(v) for v in C]}
        g = [(r[3].get("bbPos"), r[3].get("slope20")) for r in rows if re.fullmatch(r"[1-9]\d{3}", r[0])]
        g = [x for x in g if None not in x]
        if g:
            ab, up = sum(x[0] > 0 for x in g) / len(g) * 100, sum(x[1] > 0 for x in g) / len(g) * 100
            reg[day] = regime(ab, up)

        def add(k, code, st, i, rule):
            w = walk(st, i, rule)
            if w:
                w.update(d=day, c=code, a=st["dates"][i + 1])
                T[k].append(w)
        for code, mkt, base, d, fwd, i, st in rows:
            if B.passes(B4, base, d, None):
                add("S1", code, st, i, RULE["S1"])
                if d.get("_ryoy") is not None and d["_ryoy"] > 0:
                    add("S2", code, st, i, RULE["S2"])
            if B.passes(C8, base, d, krows.get(code)):
                add("S5", code, st, i, RULE["S5"])
            rl = rev.get(code)
            if rl and base["valE"] is not None and base["valE"] >= 1:
                k = bisect.bisect_right(rl, (st["dates"][i + 1], float("inf"), True))
                if k > 0 and rl[k - 1][0] > day:              # 這一期隔天開盤才第一次看得到
                    cut, yoy, nh = rl[k - 1]
                    if nh and yoy > 0:
                        add("S3", code, st, i, RULE["S3"])
                    if r3[(code, cut)]:
                        add("S4", code, st, i, RULE["S4"])
        for r in random.Random("%s|%d" % (day, SEED)).sample(liq, min(N_CTL, len(liq))):
            add("K_MA", r[0], r[6], r[5], ("MA", 20))
            add("K_C20", r[0], r[6], r[5], ("C", 20))
            add("K_C10", r[0], r[6], r[5], ("C", 10))

    B.run(limit_days=limit, verbose=True, collect=collect)
    ctl = {"S1": "K_MA", "S2": "K_MA", "S3": "K_C20", "S4": "K_C20", "S5": "K_C10"}
    kind = lambda k: "MA" if k in ("S1", "S2", "K_MA") else "C"

    def layer(k, L):
        v = T[k]
        if L == 0:
            return [(t, t["ret"]) for t in v]
        out, hold = [], {}
        for t in v:                                    # v 依訊號日排序
            if t["nofill"]:
                continue
            if L >= 2:
                if t["a"] <= hold.get(t["c"], ""):     # 前一筆還沒賣掉（賣出當天開盤也不再買）
                    continue
                hold[t["c"]] = t["end"]
            out.append((t, t["retx"]))
        return out

    def ex(k, t, r):
        b = bm[t["d"]][kind(k)][t["n"]]
        return None if b is None else r - b

    def daily(k, V):
        dd = defaultdict(list)
        for t, r in V:
            x = ex(k, t, r)
            if x is not None:
                dd[t["d"]].append(x)
        return {d: sum(v) / len(v) for d, v in dd.items()}

    def stat(k, V, L):
        if not V:
            return None
        c = COST + (SLIP if L == 3 else 0)
        net = [r - c for _, r in V]
        dd = daily(k, V)
        s = [dd[d] for d in sorted(dd)]
        hl = 1 if k in ("S3", "S4") else RULE.get(k, (0, 20))[1]
        srt = sorted(net)
        cut = max(1, len(srt) // 100)
        return dict(n=len(V), nd=len(s), hold=sum(t["n"] for t, _ in V) / len(V), net=sum(net) / len(net),
                    med=statistics.median(net), win=sum(x > 0 for x in net) / len(net) * 100,
                    trim1=sum(srt[:-cut]) / max(1, len(srt) - cut), ex=sum(s) / len(s), t=B.nw_t(s, hl))

    def versus(k, L, V):
        a, b = daily(k, V), daily(ctl[k], layer(ctl[k], min(L, 1)))   # 對照組每天重抽，不做「不重複買」
        com = sorted(set(a) & set(b))
        df = [a[d] - b[d] for d in com]
        hl = 1 if k in ("S3", "S4") else RULE[k][1]
        return dict(diff=sum(df) / len(df) if df else None, t=B.nw_t(df, hl), nd=len(df))

    pos = {d: q for q, d in enumerate(days)}

    def simulate(k, seed):
        """最多 10 檔的帳戶。每筆投入當時資產的 1/10；買賣成本＋滑價在賣出時扣。"""
        rng = random.Random(seed)
        by = SIM[k]
        cash, hold, eq, peak, mdd, cnt, inv = 1.0, [], 1.0, 1.0, 0.0, 0, 0.0
        for q, d in enumerate(days):
            # d＝進場日（訊號日是 days[q-1]）；先賣到期的，再買
            keep = []
            for amt, t, j in hold:
                if t["end"] <= d and (kind(k) == "MA" or t["delay"]):
                    cash += amt * (1 + (t["retx"] - COST - SLIP) / 100)
                else:
                    keep.append([amt, t, j])
            hold = keep
            eq0 = cash + sum(a * (1 + (t["path"][min(j, len(t["path"]) - 1)] if t["path"] and j >= 0 else 0) / 100) for a, t, j in hold)
            todo = by.get(d, [])
            if todo and len(hold) < SLOTS:
                todo = todo[:]
                rng.shuffle(todo)
                own = {t["c"] for _, t, _ in hold}
                for t in todo:
                    if len(hold) >= SLOTS or cash < eq0 / SLOTS * .5:
                        break
                    if t["c"] in own:
                        continue
                    amt = min(eq0 / SLOTS, cash)
                    cash -= amt
                    hold.append([amt, t, -1])
                    own.add(t["c"])
                    cnt += 1
            keep = []
            for amt, t, j in hold:
                j += 1
                if t["end"] <= d and kind(k) == "C" and not t["delay"]:       # 收盤賣
                    cash += amt * (1 + (t["retx"] - COST - SLIP) / 100)
                else:
                    keep.append([amt, t, j])
            hold = keep
            eq = cash + sum(a * (1 + (t["path"][min(j, len(t["path"]) - 1)] if t["path"] else 0) / 100) for a, t, j in hold)
            inv += len(hold) / SLOTS
            peak = max(peak, eq)
            mdd = min(mdd, eq / peak - 1)
        y = len(days) / 245
        return ((eq ** (1 / y) - 1) * 100 if eq > 0 else -100, mdd * 100, cnt, inv / len(days) * 100, eq)

    SIM = {}
    for k in T:
        by = defaultdict(list)
        for t in T[k]:
            if not t["nofill"]:
                by[t["a"]].append(t)
        SIM[k] = by

    def band(v):
        v = sorted(v)
        return [round(v[int(len(v) * p)], 1) for p in (.1, .5, .9)]

    out = dict(meta=dict(prereg=PRE, sha256=hashlib.sha256(open(PRE, "rb").read()).hexdigest(), days=len(days),
                         start=days[0], end=days[-1], cost=COST, slip=SLIP,
                         regime={r: sum(1 for x in reg.values() if x == r) for r in ("多頭", "急跌", "盤整", "空頭")}), s={})
    for k in NAMES:
        z = dict(name=NAMES[k], exit="%s%d" % RULE[k], L=[], vs=[], nofill=0, dup=0)
        if not T[k]:
            out["s"][k] = z
            continue
        z["nofill"] = sum(t["nofill"] for t in T[k]) / len(T[k]) * 100
        z["delay"] = sum(t["delay"] > 0 for t in T[k]) / len(T[k]) * 100
        for L in range(4):
            V = layer(k, L)
            z["L"].append(stat(k, V, L))
            z["vs"].append(versus(k, L, V))
        V = layer(k, 3)
        z["period"] = {n: stat(k, [x for x in V if f(x[0]["d"])], 3) for n, f in
                       (("2025-08 以前", lambda d: d < SPLIT), ("2025-09 以後", lambda d: d >= SPLIT))}
        z["year"] = {y: stat(k, [x for x in V if x[0]["d"][:4] == y], 3) for y in sorted({t["d"][:4] for t, _ in V})}
        z["regime"] = {r: stat(k, [x for x in V if reg.get(x[0]["d"]) == r], 3) for r in ("多頭", "急跌", "盤整", "空頭")}
        a, v = z["L"][3], z["vs"][3]
        good = a["ex"] - SLIP > 0 and (a["t"] or 0) >= 2 and (v["diff"] or 0) > 0 and (v["t"] or 0) >= 2
        z["judge"] = "拿掉" if a["net"] <= 0 else "維持" if good else "減弱"
        z["t3"] = (a["t"] or 0) >= 3
        for tag, kk in (("sim", k), ("sim_ctl", ctl[k])):
            R = [simulate(kk, s) for s in range(N_SIM)]
            z[tag] = dict(cagr=band([x[0] for x in R]), mdd=band([x[1] for x in R]),
                          n=round(statistics.median(x[2] for x in R)), used=round(statistics.median(x[3] for x in R)))
        out["s"][k] = z
        print("::notice title=%s %s::%s" % (k, z["judge"], json.dumps(dict(
            L=[[round(q, 2) if isinstance(q, float) else q for q in (x["n"], x["net"], x["med"], x["win"], x["ex"], x["t"])] for x in z["L"]],
            vs=z["vs"][3], sim=z["sim"], ctl=z["sim_ctl"]), ensure_ascii=False)))
    out["ctl"] = {k: stat(k, layer(k, 1), 1) for k in ("K_MA", "K_C20", "K_C10")}

    def fix(x):
        if isinstance(x, float):
            return round(x, 3)
        if isinstance(x, dict):
            return {str(a): fix(b) for a, b in x.items()}
        if isinstance(x, (list, tuple)):
            return [fix(b) for b in x]
        return x
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(fix(out), fh, ensure_ascii=False, separators=(",", ":"))
    print("完成", OUT)


if __name__ == "__main__":
    main()
