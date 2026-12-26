#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
處置股「浪子回頭」（C1）、走平看下軌（F1）、處置期未低頭（N1）
事先登記：preregistration/處置股浪子回頭_事先登記_20261226.md（判定照那份，不照這裡的註解）

做法：全部放進同一個交易日曆的矩陣（檔 × 日），價格還原權息；訊號日 g 收盤確認 → g+1 開盤買；
      賣出條件在收盤檢查、隔天開盤賣；最晚出關首日開盤；跌停開盤賣不掉就順延。
輸出：data/bt_disposal.json、disposal_trades.csv.gz（逐筆，只放 Actions 下載區）
用法：python bt_disposal.py             正式
      python bt_disposal.py --test      容器只有約 330 天：把判定期換成手上有的期間，只驗程式，存到 /tmp
"""
import csv
import gzip
import hashlib
import json
import os
import random
import sys
from collections import Counter, defaultdict

import numpy as np

import backtest as B

PRE = "preregistration/處置股浪子回頭_事先登記_20261226.md"
TEST = "--test" in sys.argv
B.ADJUST = True
COST, SLIP = B.COST_OVERNIGHT, 0.4
JUDGE = ("20210224", "20250831") if not TEST else ("20250924", "20260630")
PER = {"judge": JUDGE, "old_recent": ("20250901", "20260809"), "new": ("20260810", "99999999")}
if TEST:
    PER["old_recent"] = ("20260701", "20260809")
NEW = "20260810"
LAG, LIM = 13, 0.095
N_CTL, SEED, N_MATCH, CAL = 30, 20261226, 5, 10.0
OUT = "data/bt_disposal.json" if not TEST else "/tmp/bt_disposal.json"
TRADES = "disposal_trades.csv.gz" if not TEST else "/tmp/disposal_trades.csv.gz"
STOPS = ("S1", "S2", "S2lit", "S3", "S4", "T10")


def ordinary(c):
    return len(c) == 4 and c.isdigit() and not c.startswith("00")


# ---------------------------------------------------------------- 資料
def load_matrix():
    st = {c: s for c, s in B.load_stocks().items() if ordinary(c) and len(s["c"]) >= 25}
    cnt = Counter(d for s in st.values() for d in s["dates"])
    days = sorted(d for d, n in cnt.items() if n >= 200)              # 交易日曆：至少 200 檔有價
    ix = {d: i for i, d in enumerate(days)}
    codes = sorted(st)
    S, G = len(codes), len(days)
    X = {k: np.full((S, G), np.nan) for k in ("O", "H", "L", "C", "val", "ma", "up", "lo", "pos", "sl", "r20", "pc")}
    for a, code in enumerate(codes):
        s = st[code]
        n = len(s["c"])
        cum = np.array(s.get("adj") or [1.0] * n)
        gi = np.array([ix.get(d, -1) for d in s["dates"]])
        px = {k: np.array([np.nan if v is None or v <= 0 else v for v in s[j]], float) * cum
              for k, j in (("O", "o"), ("H", "h"), ("L", "l"), ("C", "c"))}
        c = px["C"]
        ma, up, lo, pos = (np.array([np.nan if v is None else v for v in z], float) for z in B.boll_series(list(c)))
        sl, r20, pc = np.full(n, np.nan), np.full(n, np.nan), np.full(n, np.nan)
        sl[1:] = (ma[1:] / ma[:-1] - 1) * 100
        r20[20:] = (c[20:] / c[:-20] - 1) * 100
        pc[1:] = c[:-1]
        val = np.array([np.nan if w is None else w / 10000 for w in s["wan"]], float)
        ok = gi >= 0
        for k, v in (("O", px["O"]), ("H", px["H"]), ("L", px["L"]), ("C", c), ("val", val), ("ma", ma), ("up", up),
                     ("lo", lo), ("pos", pos), ("sl", sl), ("r20", r20), ("pc", pc)):
            X[k][a, gi[ok]] = v[ok]
    return codes, days, X


def periods():
    """同一檔重疊或相連（下一段起日 ≤ 上一段迄日隔天）合併，同 disposal_fetch.merge_periods；保留出現過的撮合分鐘。"""
    import datetime as dt
    by = defaultdict(list)
    with open("data/disposal/disposal.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if ordinary(r["code"]) and r["start"] and r["end"]:
                by[r["code"]].append((r["start"], r["end"], r["match_min"]))
    out = []
    for c, L in by.items():
        segs = []
        for s, e, m in sorted(L):
            if segs and s <= (dt.date.fromisoformat(segs[-1][1]) + dt.timedelta(days=1)).isoformat():
                segs[-1][1] = max(segs[-1][1], e)
                segs[-1][2].add(m)
            else:
                segs.append([s, e, {m}])
        for k, (s, e, m) in enumerate(segs):
            again = k > 0 and (dt.date.fromisoformat(s) - dt.date.fromisoformat(segs[k - 1][1])).days <= 60
            out.append(dict(code=c, start=s.replace("-", ""), end=e.replace("-", ""), mm=m, again=again))
    return out


def main():
    codes, days, X = load_matrix()
    O, H, L, C, val, ma, up, lo, pos, sl, r20, pc = (X[k] for k in
                                                     ("O", "H", "L", "C", "val", "ma", "up", "lo", "pos", "sl", "r20", "pc"))
    S, G = C.shape
    row = {c: i for i, c in enumerate(codes)}
    darr = np.array(days)
    with np.errstate(invalid="ignore", divide="ignore"):
        rc = C / pc - 1
        ro = O / pc - 1
        lock_up = (rc >= LIM) & (C >= H - 1e-9)
        lock_dn = (rc <= -LIM) & (C <= L + 1e-9)
        liq = val >= 1
        above = np.where(liq & ~np.isnan(ma), C > ma, np.nan)
        breadth = np.nanmean(above, axis=0) if S else None
    P, miss = [], []
    inper = np.zeros((S, G), bool)
    for p in periods():
        if p["code"] not in row:
            if JUDGE[0] <= p["start"] <= JUDGE[1]:
                miss.append(p["code"])
            continue
        a, b = np.searchsorted(darr, p["start"]), np.searchsorted(darr, p["end"], side="right") - 1
        if b < a or p["start"] < days[0]:
            continue
        p.update(s=row[p["code"]], a=int(a), b=int(b), open_end=p["end"] > days[-1])
        inper[p["s"], a:b + 1] = True
        P.append(p)

    # ---- 基準：同一訊號日母體，e 日開盤買、x 日開盤賣
    cache = {}

    def base(g, e, x, close=False):
        k = (g, e, x, close)
        if k not in cache:
            u = liq[:, g]
            with np.errstate(invalid="ignore", divide="ignore"):
                r = (C if close else O)[u, x] / O[u, e] - 1
            r = r[~np.isnan(r)]
            cache[k] = float(r.mean() * 100) if len(r) >= 30 else None
        return cache[k]

    def walk(s, g, xmax, rule="S0"):
        """回 dict(ret, x, mae, why) 或 None。xmax＝出關首日的索引。"""
        e = g + 1
        pe = O[s, e]
        if not pe > 0 or xmax >= G:
            return None
        below3, below = C[s, g] < ma[s, g] * 0.97, C[s, g] < ma[s, g]
        x, why, run = xmax, "出關", 0
        for j in range(e, xmax):
            c, m = C[s, j], ma[s, j]
            if np.isnan(c):
                continue
            if rule == "T10":
                if j > e and H[s, j] >= pe * 1.1 and not lock_up[s, j]:
                    px = max(O[s, j] if O[s, j] > 0 else 0, pe * 1.1)
                    mae = min(np.nanmin(L[s, e:j + 1]), pe)
                    return dict(ret=(px / pe - 1) * 100, x=j, mae=(mae / pe - 1) * 100, why="漲10%")
                continue
            if c >= up[s, j] and not lock_up[s, j]:
                x, why = j + 1, "碰上軌"
                break
            run = run + 1 if c < m else 0
            hit = ((rule == "S1" and (c < pe * 0.97 if below3 else c < m * 0.97))
                   or (rule == "S2" and (c < pe if below else c < m))
                   or (rule == "S2lit" and c < m)
                   or (rule == "S3" and run >= 3)
                   or (rule == "S4" and c <= pe * 0.9))
            if hit:
                x, why = j + 1, "停損"
                break
        while x < G and (np.isnan(O[s, x]) or ro[s, x] <= -LIM):       # 停牌或跌停開盤，順延
            x += 1
        if x >= G:
            return None
        mae = min(np.nanmin(np.append(L[s, e:x], O[s, x])), pe)
        return dict(ret=(O[s, x] / pe - 1) * 100, x=x, mae=(mae / pe - 1) * 100, why=why)

    def tradable(s, g, b):
        e = g + 1
        return e <= b and O[s, e] > 0 and abs(ro[s, e]) < LIM

    skipped = Counter()

    def first_signal(p, cond, cnt=None):
        s = p["s"]
        for g in range(max(p["a"], 21), p["b"]):
            if np.isnan(C[s, g]) or np.isnan(sl[s, g]) or np.isnan(pos[s, g]) or lock_dn[s, g] or not cond(s, g):
                continue
            if tradable(s, g, p["b"]):
                return g
            if cnt is not None:
                skipped[cnt] += 1
        return None

    def controls(s, g, xmax, kind):
        """配對：同日、非處置、同條件、前 20 天漲幅最接近 5 檔；隨機：母體 30 檔。回平均報酬。"""
        with np.errstate(invalid="ignore"):
            m = liq[:, g] & ~inper[:, g] & ~lock_dn[:, g]
            if kind == "C":
                m &= (sl[:, g] >= 0.4) & (pos[:, g] <= 5)
            else:
                m &= (np.abs(sl[:, g]) < 0.4) & (C[:, g] <= lo[:, g])
        cand = [int(k) for k in np.where(m)[0] if k != s and O[k, g + 1] > 0 and not np.isnan(r20[k, g])]
        cand.sort(key=lambda k: (abs(r20[k, g] - r20[s, g]), k))
        near = [k for k in cand if abs(r20[k, g] - r20[s, g]) <= CAL][:N_MATCH]
        out = []
        for L_ in (near, cand[:N_MATCH]):
            w = [walk(k, g, xmax) for k in L_]
            w = [z["ret"] for z in w if z]
            out.append(sum(w) / len(w) if w else None)
        u = [int(k) for k in np.where(liq[:, g] & (O[:, g + 1] > 0))[0]]
        rng = random.Random("%s|%s|%d" % (days[g], codes[s], SEED))
        w = [walk(k, g, xmax) for k in rng.sample(u, min(N_CTL, len(u)))]
        w = [z["ret"] for z in w if z]
        return out[0], out[1], (sum(w) / len(w) if w else None)

    def regime(p):
        if p["start"] >= NEW:
            return "新制"
        return {("5",): "舊制5分", ("20",): "舊制20分"}.get(tuple(sorted(p["mm"])), "舊制其他")

    def make(cond, kind, tag):
        T = []
        for p in P:
            g = first_signal(p, cond, tag)
            if g is None:
                continue
            s, xmax = p["s"], p["b"] + 1
            w = walk(s, g, xmax)
            if not w or p["open_end"]:
                continue
            cm, cm2, cr = controls(s, g, xmax, kind) if kind else (None, None, None)
            t = dict(day=days[g], code=codes[s], reg=regime(p), again=p["again"], ret=w["ret"], x=w["x"], n=w["x"] - g - 1,
                     mae=w["mae"], why=w["why"], bm=base(g, g + 1, w["x"]), cm=cm, cm2=cm2, cr=cr, sl=float(sl[s, g]),
                     pos=float(pos[s, g]), r20=float(r20[s, g]), big=bool(liq[s, g]), br=float(breadth[g]),
                     below=bool(C[s, g] < ma[s, g]), left=p["b"] - g, xday=days[w["x"]])
            for r in STOPS:
                z = walk(s, g, xmax, r) if kind == "C" and tag == "C1" else None
                t[r] = z["ret"] if z else None
                t[r + "_mae"] = z["mae"] if z else None
                t[r + "_why"] = z["why"] if z else None
            T.append(t)
        return T

    def by_day(pairs):
        dd = defaultdict(list)
        for d, v in pairs:
            if v is not None:
                dd[d].append(v)
        return {d: sum(v) / len(v) for d, v in dd.items()}

    def ser(pairs):
        dd = by_day(pairs)
        v = [dd[d] for d in sorted(dd)]
        return (sum(v) / len(v) if v else None), B.nw_t(v, LAG), len(v)

    def tail(v):
        v = sorted(v)
        return sum(v[:max(1, len(v) // 20)]) / max(1, len(v) // 20)

    def stat(T):
        if not T:
            return None
        r = [t["ret"] for t in T]
        net = [x - COST for x in r]
        ex, tx, nd = ser([(t["day"], t["ret"] - t["bm"] if t["bm"] is not None else None) for t in T])
        out = dict(n=len(T), nd=nd, win=100 * sum(x > 0 for x in net) / len(net), net=sum(net) / len(net), med=float(np.median(net)),
                   net_slip=sum(net) / len(net) - SLIP, ex=ex, t_ex=tx, hold=sum(t["n"] for t in T) / len(T), tail5=tail(net),
                   mae_med=float(np.median([t["mae"] for t in T])), mae_tail=tail([t["mae"] for t in T]),
                   why=dict(Counter(t["why"] for t in T)))
        for k, nm in (("cm", "match"), ("cm2", "match_any"), ("cr", "rand")):
            m_, t_, d_ = ser([(t["day"], t["ret"] - t[k] if t[k] is not None else None) for t in T])
            c = [t[k] - COST for t in T if t[k] is not None]
            out[nm] = dict(d=m_, t=t_, nd=d_, n=len(c), ctl_net=sum(c) / len(c) if c else None)
        return out

    def in_p(t, k):
        return PER[k][0] <= t["day"] <= PER[k][1]

    def layers(T):
        F = {"全部": lambda t: True, "舊制5分": lambda t: t["reg"] == "舊制5分", "舊制20分": lambda t: t["reg"] == "舊制20分",
             "舊制其他": lambda t: t["reg"] == "舊制其他", "新制": lambda t: t["reg"] == "新制",
             "首次": lambda t: not t["again"], "再次": lambda t: t["again"],
             "舊制5分首次": lambda t: t["reg"] == "舊制5分" and not t["again"], "舊制5分再次": lambda t: t["reg"] == "舊制5分" and t["again"],
             "大盤站上月線過半": lambda t: t["br"] >= 0.5, "大盤站上月線不到半": lambda t: t["br"] < 0.5,
             "前20天漲20以上": lambda t: t["r20"] >= 20, "前20天漲不到20": lambda t: t["r20"] < 20,
             "成交1億以上": lambda t: t["big"], "進場在月線下": lambda t: t["below"]}
        return {k: {q: stat([t for t in T if in_p(t, q) and f(t)]) for q in PER} for k, f in F.items()}

    # ---- C1、斜率分段、F1
    C1 = make(lambda s, g: sl[s, g] >= 0.4 and pos[s, g] <= 5, "C", "C1")
    SB = make(lambda s, g: sl[s, g] >= 0.1 and pos[s, g] <= 5, "C", "slope")
    F1 = make(lambda s, g: abs(sl[s, g]) < 0.4 and C[s, g] <= lo[s, g], "F", "F1")
    out = {"C1": layers(C1), "F1": {q: stat([t for t in F1 if in_p(t, q)]) for q in PER}, "slope": {}, "stops": {}}
    for nm, a_, b_ in (("0.1~0.4", .1, .4), ("0.4~1", .4, 1), (">=1", 1, 1e9)):
        out["slope"][nm] = {q: stat([t for t in SB if in_p(t, q) and a_ <= t["sl"] < b_]) for q in PER}
    for q in PER:
        T = [t for t in C1 if in_p(t, q)]
        for r in STOPS:
            Z = [t for t in T if t[r] is not None and (r != "S3" or t["reg"] != "新制")]
            if not Z:
                continue
            d, tt, nd = ser([(t["day"], t[r] - t["ret"]) for t in Z])
            net = [t[r] - COST for t in Z]
            out["stops"]["%s|%s" % (r, q)] = dict(n=len(Z), nd=nd, net=sum(net) / len(net), med=float(np.median(net)), tail5=tail(net),
                                                 mae_tail=tail([t[r + "_mae"] for t in Z]), diff=d, t=tt,
                                                 hit=sum(t[r + "_why"] in ("停損", "漲10%") for t in Z) / len(Z) * 100,
                                                 win=100 * sum(x > 0 for x in net) / len(net))

    # ---- N1 未低頭 → 出關後
    N = []
    for p in P:
        s, a, b = p["s"], p["a"], p["b"]
        x = b + 1
        if p["open_end"] or a < 1 or x + 4 >= G or not O[s, x] > 0:
            continue
        cs = C[s, a:b + 1]
        cs = cs[~np.isnan(cs)]
        b0 = pc[s, a] if not np.isnan(pc[s, a]) else np.nan
        if len(cs) < 2 or np.isnan(b0) or np.isnan(C[s, x]) or np.isnan(C[s, x + 4]):
            continue
        q = pos[s, a:b + 1]
        r1, r5 = (C[s, x] / O[s, x] - 1) * 100, (C[s, x + 4] / O[s, x] - 1) * 100
        b1, b5 = base(b, x, x, True), base(b, x, x + 4, True)
        if b1 is None or b5 is None:
            continue
        N.append(dict(day=days[b], code=codes[s], reg=regime(p), nobow=bool(cs.min() > b0 * 0.95),
                      nobow2=bool(np.nanmin(q) > 5) if not np.all(np.isnan(q)) else False,
                      r1=r1, r5=r5, e1=r1 - b1, e5=r5 - b5, gap=float(ro[s, x] * 100)))

    def two(A, Z, k):
        ra, rz = [(t["day"], t[k]) for t in A], [(t["day"], t[k]) for t in Z]
        ma_, ta, na = ser(ra)
        mz, tz, nz = ser(rz)
        se = lambda m, t: abs(m / t) if m is not None and t else None
        sa, sz = se(ma_, ta), se(mz, tz)
        d = ma_ - mz if ma_ is not None and mz is not None else None
        return dict(n=len(A), nd=na, m=ma_, t=ta, med=float(np.median([t[k] for t in A])) if A else None, n0=len(Z), m0=mz, t0=tz,
                    d=d, td=d / (sa * sa + sz * sz) ** 0.5 if d is not None and sa and sz else None)

    out["N1"] = {}
    for q in PER:
        T = [t for t in N if in_p(t, q)]
        for f in ("nobow", "nobow2"):
            A, Z = [t for t in T if t[f]], [t for t in T if not t[f]]
            for k in ("e1", "e5", "r1", "r5", "gap"):
                out["N1"]["%s|%s|%s" % (f, k, q)] = two(A, Z, k)

    # ---- 走勢：每天收盤對前收，減當天母體平均
    with np.errstate(invalid="ignore", divide="ignore"):
        prev_liq = np.zeros_like(liq)
        prev_liq[:, 1:] = liq[:, :-1]
        mkt = np.array([np.nanmean(rc[prev_liq[:, g], g]) if prev_liq[:, g].sum() > 30 else np.nan for g in range(G)]) * 100
        ioc = (C / O - 1) * 100
    out["curve"] = {}
    for nm, ln in (("舊制5分", 10), ("舊制20分", 10), ("新制", 5)):
        for q in PER:
            K = [p for p in P if regime(p) == nm and p["b"] - p["a"] + 1 == ln and PER[q][0] <= p["start"] <= PER[q][1]
                 and p["a"] >= 2 and p["b"] + 2 < G]
            if len(K) < 20:
                continue
            pts = []
            for off in range(-2, ln + 2):
                v = np.array([rc[p["s"], p["a"] + off] * 100 - mkt[p["a"] + off] for p in K])
                w = np.array([ioc[p["s"], p["a"] + off] for p in K])
                pts.append(dict(d="處置前%d" % -off if off < 0 else ("第%d天" % (off + 1) if off < ln else "出關%d" % (off - ln + 1)),
                                ex=float(np.nanmean(v)), red=float(np.nanmean(w > 0) * 100), oc=float(np.nanmean(w))))
            out["curve"]["%s|%s" % (nm, q)] = dict(n=len(K), pts=pts)

    # ---- 穩健性（看過結果後才加，2026-12-26；只描述，不改判定）
    def brief(T):
        c = stat(T)
        return None if not c else {k: c[k] for k in ("n", "nd", "win", "net", "med", "ex", "t_ex", "tail5")} | dict(
            match=c["match"]["d"], t_match=c["match"]["t"])
    J1 = [t for t in C1 if in_p(t, "judge")]
    AL = [t for t in C1 if t["day"] >= JUDGE[0]]
    rb = {"year": {y: brief([t for t in AL if t["day"][:4] == y]) for y in sorted({t["day"][:4] for t in AL})}}
    if J1:
        srt = sorted(J1, key=lambda t: -t["ret"])
        rb["去掉賺最多的5%"] = brief(srt[len(srt) // 20:])
        rb["兩頭各去5%"] = brief(srt[len(srt) // 20:-(len(srt) // 20)])
        dd = sorted(by_day([(t["day"], t["ret"] - t["bm"]) for t in J1 if t["bm"] is not None]).items(), key=lambda z: -z[1])
        cut = {d for d, _ in dd[:10]}
        rb["去掉最好的10個進場日"] = brief([t for t in J1 if t["day"] not in cut])
        top = Counter(t["code"] for t in J1).most_common(8)
        rb["最常出現"] = top
        rb["每檔只算第一次"] = brief(list({t["code"]: t for t in sorted(J1, key=lambda t: t["day"], reverse=True)}.values()))
        # 下市股最壞情況：缺的處置段照同樣比例進場，每筆當成賠 30%／50%
        add = len(miss) * len(J1) / max(1, sum(1 for p in P if JUDGE[0] <= p["start"] <= JUDGE[1]))
        for x in (30, 50):
            rb["缺的下市股每筆賠%d%%時的淨" % x] = (sum(t["ret"] - COST for t in J1) - add * x) / (len(J1) + add)
        rb["順延或停牌才賣掉的筆數"] = sum(t["n"] > t["left"] for t in J1)
        # 進場改用隔天收盤價（檢查是不是靠開盤價）
        z = []
        for t in J1:
            s_, g_, x_ = row[t["code"]], days.index(t["day"]), days.index(t["xday"])
            if x_ > g_ + 1 and C[s_, g_ + 1] > 0:
                u = liq[:, g_]
                with np.errstate(invalid="ignore", divide="ignore"):
                    m_ = np.nanmean(O[u, x_] / C[u, g_ + 1] - 1) * 100
                r_ = (O[s_, x_] / C[s_, g_ + 1] - 1) * 100
                z.append((t["day"], r_ - m_, r_ - COST))
        m_, t_, _ = ser([(a_, b_) for a_, b_, _ in z])
        rb["改用隔天收盤進場"] = dict(n=len(z), net=sum(c_ for *_, c_ in z) / len(z), ex=m_, t_ex=t_)
    # 規則有沒有加分：處置第 k 天收盤後（不管位階、斜率）隔天開盤買、出關首日開盤賣
    def anyday(k, cond=None):
        T = []
        for p in P:
            s_, g_ = p["s"], p["a"] + k - 1
            if p["open_end"] or g_ < 21 or g_ >= p["b"] or not tradable(s_, g_, p["b"]) or np.isnan(C[s_, g_]) or lock_dn[s_, g_]:
                continue
            if cond is not None and not cond(s_, g_):
                continue
            x_ = p["b"] + 1
            while x_ < G and (np.isnan(O[s_, x_]) or ro[s_, x_] <= -LIM):
                x_ += 1
            if x_ >= G:
                continue
            r_, b_ = (O[s_, x_] / O[s_, g_ + 1] - 1) * 100, base(g_, g_ + 1, x_)
            T.append(dict(day=days[g_], ret=r_, bm=b_, reg=regime(p)))
        return T

    def b2(T):
        if not T:
            return None
        m_, t_, nd = ser([(t["day"], t["ret"] - t["bm"] if t["bm"] is not None else None) for t in T])
        net = [t["ret"] - COST for t in T]
        return dict(n=len(T), nd=nd, net=sum(net) / len(net), win=100 * sum(v > 0 for v in net) / len(net), ex=m_, t_ex=t_, tail5=tail(net))
    ad = {}
    C_ok = lambda s_, g_: sl[s_, g_] >= 0.4 and pos[s_, g_] <= 5
    for k in range(1, 10):
        for nm, cd in (("全部", None), ("符合", C_ok), ("不符合", lambda s_, g_: not C_ok(s_, g_))):
            T = anyday(k, cd)
            for q in PER:
                ad["第%d天|%s|%s" % (k, nm, q)] = b2([t for t in T if in_p(t, q)])
            for rg in ("舊制5分", "舊制20分"):
                if nm == "全部":
                    ad["第%d天|%s|judge" % (k, rg)] = b2([t for t in T if in_p(t, "judge") and t["reg"] == rg])
    rb["處置第幾天買到出關"] = ad
    out["robust"] = rb

    # ---- 判定
    def passes(c):
        return bool(c and c["n"] >= 100 and c["nd"] >= 30 and c["net"] > 0 and (c["ex"] or 0) > 0 and (c["t_ex"] or 0) >= 2
                    and (c["match"]["d"] or 0) > 0 and (c["match"]["t"] or 0) >= 2
                    and (c["rand"]["d"] or 0) > 0 and (c["rand"]["t"] or 0) >= 2)
    cj, fj, nj = out["C1"]["全部"]["judge"], out["F1"]["judge"], out["N1"]["nobow|e5|judge"]
    out["judge"] = dict(C1=passes(cj), C1_net_after_slip_positive=bool(cj and cj["net_slip"] > 0),
                        F1=(passes(fj) if fj and fj["n"] >= 100 else "筆數不足，只列"),
                        N1=bool(nj["m"] is not None and nj["m"] < 0 and (nj["t"] or 0) <= -2 and (nj["d"] or 0) < 0 and (nj["td"] or 0) <= -2))
    npj = [p for p in P if JUDGE[0] <= p["start"] <= JUDGE[1]]
    out["meta"] = dict(prereg=PRE, prereg_sha256=hashlib.sha256(open(PRE, "rb").read()).hexdigest(), judge_period=JUDGE, cost=COST, slip=SLIP,
                       test=TEST, days=G, start=days[0], end=days[-1], stocks=S, periods=len(P), periods_judge=len(npj),
                       missing_periods_judge=len(miss), missing_codes=sorted(set(miss)), skipped_open_limit=dict(skipped),
                       below_ma_share={q: (lambda T: 100 * sum(t["below"] for t in T) / len(T) if T else None)([t for t in C1 if in_p(t, q)]) for q in PER},
                       reg_judge=dict(Counter(regime(p) + ("再次" if p["again"] else "首次") for p in npj)))
    conv = lambda o: o.item() if hasattr(o, "item") else str(o)
    os.makedirs("data", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"), default=conv)
    json.load(open(OUT, encoding="utf-8"))
    with gzip.open(TRADES, "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        ks = ["day", "code", "reg", "again", "sl", "pos", "r20", "left", "below", "big", "ret", "n", "xday", "why", "mae", "bm", "cm", "cm2", "cr"]
        ks += [r + e for r in STOPS for e in ("", "_mae", "_why")]
        w.writerow(["cell"] + ks)
        for nm, T in (("C1", C1), ("slope", SB), ("F1", F1)):
            for t in T:
                w.writerow([nm] + ["" if t[k] is None else ("%.4f" % t[k] if isinstance(t[k], float) else t[k]) for k in ks])
        w.writerow([])
        kn = ["day", "code", "reg", "nobow", "nobow2", "gap", "r1", "r5", "e1", "e5"]
        w.writerow(["N1"] + kn)
        for t in N:
            w.writerow(["N1"] + [("%.4f" % t[k] if isinstance(t[k], float) else t[k]) for k in kn])

    # ---- 註記
    f2 = lambda v: "—" if v is None else "%+.2f" % v
    f1 = lambda v: "—" if v is None else "%.1f" % v

    def line(c):
        if not c:
            return "—"
        return "n%d/%d天 勝%.0f%% 淨%s 中位%s 滑價後%s 超額%s(t%s) 比配對%s(t%s,n%d) 比隨機%s(t%s) 抱%.1f天 最差5%%%s" % (
            c["n"], c["nd"], c["win"], f2(c["net"]), f2(c["med"]), f2(c["net_slip"]), f2(c["ex"]), f1(c["t_ex"]), f2(c["match"]["d"]),
            f1(c["match"]["t"]), c["match"]["n"], f2(c["rand"]["d"]), f1(c["rand"]["t"]), c["hold"], f2(c["tail5"]))
    for q in PER:
        print("::notice title=C1 %s::%s" % (q, line(out["C1"]["全部"][q])))
    print("::notice title=C1 分層::" + "｜".join("%s %s" % (k, line(out["C1"][k]["judge"])) for k in ("舊制5分", "舊制20分", "舊制5分再次")))
    print("::notice title=停損::" + "｜".join("%s 淨%s 差%s(t%s)" % (r, f2(z["net"]), f2(z["diff"]), f1(z["t"]))
                                           for r in STOPS for z in [out["stops"].get(r + "|judge")] if z))
    print("::notice title=F1 走平下軌::" + line(fj))
    print("::notice title=N1 未低頭::" + "n%d 5天超額%s(t%s) 有低頭%s 差%s(t%s)" % (nj["n"], f2(nj["m"]), f1(nj["t"]), f2(nj["m0"]), f2(nj["d"]), f1(nj["td"])))
    print("::notice title=判定::" + json.dumps(out["judge"], ensure_ascii=False, default=conv))
    print(json.dumps(out["meta"], ensure_ascii=False, default=conv)[:1500])


if __name__ == "__main__":
    main()
