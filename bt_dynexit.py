#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
動態出場第一輪（事先登記：preregistration/動態出場第一輪_事先登記_20261129.md，判定照那份，不照這裡的註解）

問題：持有中出現「法人大賣」或「融資高檔收黑」時隔天開盤賣，會不會比「跌破月線賣」好？

進場（隔天開盤買）
  E1 貼上軌強勢走：成交金額 ≥ 1 億、位階 ≥ 8、上通斜率 ≥ 3%（backtest.py b4／x2b，同一支 passes）
  E2 R1 營收創新高：最近一期月營收創 12 個月新高且年增 > 0，而且這一期是「隔天開盤才第一次看得到」
     （M 月營收 → M+1 月 11 日以後第一個交易日開盤買；訊號日成交金額 ≥ 1 億；factor_revenue.py R1 同一套）
  CTL 隨機對照：每天從成交金額 ≥ 1 億的股票隨機抽 30 檔（種子固定），套一模一樣的出場

出場（每天收盤檢查，成立就隔天開盤賣；最長持有 m ∈ {1,3,5,10,20} 天，到期也是隔天開盤賣）
  MA   跌破月線（現行，基準）
  HOLD 不設條件、抱滿 m 天（參考）
  A{15,20,25,30}  外資賣超 ≥ X% 當天成交量
  B{3,5,10}       投信賣超 ≥ X% 當天成交量
  C{15,20,25,30}  三大法人合計（外資＋投信＋自營自行＋自營避險）賣超 ≥ X% 當天成交量
  A～C 另加：當天成交量 ≥ 1,000 張、賣超金額（賣超張數 × 收盤 × 1000）≥ 1,500 萬
  D80  融資餘額在「前 240 個籌碼日」的百分位 ≥ 80（前 240 天比今天低的比例）且收黑K（收 < 開）、成交量 ≥ 1,000 張
       （前 240 天有任何一天缺融資值 → 那天算不出來、不觸發）
  沒有籌碼資料的那天 → 不觸發（不是 0）

輸出 data/bt_dynexit.json（統計）、dynexit_trades.csv.gz（逐筆，給 GPT 複核，只放 Actions 下載區）
用法：python bt_dynexit.py [--limit N] [--holdout]
  --limit 只給容器驗程式用；--holdout 舊資料（holdout.yml step=dynexit），輸出 data/holdout/bt_dynexit_holdout.json
"""
import os
import sys
import csv
import gzip
import json
import bisect
import random
import hashlib
from collections import defaultdict

import numpy as np

import backtest as B

PRE = "preregistration/動態出場第一輪_事先登記_20261129.md"
MS = [1, 3, 5, 10, 20]
MAXN = 20
RULES = (["MA", "HOLD"] + ["A%d" % x for x in (15, 20, 25, 30)] + ["B%d" % x for x in (3, 5, 10)]
         + ["C%d" % x for x in (15, 20, 25, 30)] + ["D80"])
CHIP_RULES = [r for r in RULES if r[0] in "ABCD"]
MIN_LOT = 1000
MIN_AMT = 15_000_000          # 元
COST = B.COST_OVERNIGHT       # 0.386%
JUDGE = ("20210224", "20250831")
RECENT = ("20250901", "99999999")
E1_SPEC = dict(val=1, bpos1=8, supt2=3)
N_CTL, CTL_SEED = 30, 20261129

# ---- 籌碼：借用 backtest.run 載入的那一份，不重讀（記憶體）
_CH = {}
_orig_lcd = B.load_chip_days


def _lcd():
    r = _orig_lcd()
    _CH["days"], _CH["cache"] = r
    return r


B.load_chip_days = _lcd


def margin_pct(days, cache):
    """code -> {日期: 百分位}。百分位＝前 240 個籌碼日裡融資餘額比今天低的比例 × 100；有缺就不給。"""
    codes = set()
    for d in days:
        codes.update(cache[d].keys())
    out = {}
    L = len(days)
    for code in codes:
        a = np.array([np.nan if (cache[d].get(code) or {}).get("mgn") is None else cache[d][code]["mgn"]
                      for d in days], dtype=float)
        if L <= 240 or np.isnan(a).all():
            continue
        win = np.lib.stride_tricks.sliding_window_view(a[:-1], 240)   # win[k] = a[k..k+239]，對應今天 k+240
        cur = a[240:]
        ok = ~np.isnan(win).any(axis=1) & ~np.isnan(cur)
        pct = (win < cur[:, None]).sum(axis=1) / 240 * 100
        dd = {}
        for k in np.nonzero(ok)[0]:
            dd[days[k + 240]] = float(pct[k])
        if dd:
            out[code] = dd
    return out


def chip_hits(code, st, j, cache, mpct):
    """第 j 天收盤：回 set(成立的規則)。"""
    d = st["dates"][j]
    lot, cl, op = st["lot"][j], st["c"][j], st["o"][j]
    hit = set()
    if not lot or lot < MIN_LOT or not cl:
        return hit
    k = cache.get(d, {}).get(code)
    if k:
        f = k.get("fgn")
        i_ = k.get("inv")
        parts = [k.get("fgn"), k.get("inv"), k.get("dlrSelf"), k.get("dlrHedge")]
        t3 = sum(x for x in parts if x is not None) if any(x is not None for x in parts) else None
        for fam, v, xs in (("A", f, (15, 20, 25, 30)), ("B", i_, (3, 5, 10)), ("C", t3, (15, 20, 25, 30))):
            if v is None or v >= 0 or (-v) * cl * 1000 < MIN_AMT:
                continue
            p = -v / lot * 100
            for x in xs:
                if p >= x:
                    hit.add("%s%d" % (fam, x))
    p = mpct.get(code, {}).get(d)
    if p is not None and p >= 80 and op and cl < op:
        hit.add("D80")
    return hit


def scan(code, st, i, cache, mpct):
    """從訊號日 i 走 20 天。回 dict(retO[n], first[rule]) 或 None（價格不齊）。"""
    c, o, ma = st["c"], st["o"], st["ma20"]
    a = i + 1
    if i + MAXN + 1 >= len(o):
        return None
    entry = o[a]
    if not entry or entry <= 0:
        return None
    retO = [None]
    first = {}
    for n in range(1, MAXN + 1):
        j = i + n
        pc, nx = c[j], o[j + 1]
        if not pc or pc <= 0 or not nx or nx <= 0:
            return None
        retO.append((nx * B.af(st, a, j + 1) / entry - 1) * 100)
        if "MA" not in first and ma[j] is not None and pc < ma[j]:
            first["MA"] = n
        for r in chip_hits(code, st, j, cache, mpct):
            first.setdefault(r, n)
    return dict(retO=retO, first=first)


def exit_n(first, rule, m):
    if rule == "HOLD":
        return m, "到期"
    f = first.get(rule)
    return (f, "條件") if (f is not None and f <= m) else (m, "到期")


OUT = "data/bt_dynexit.json"
TRADES_OUT = "dynexit_trades.csv.gz"


def main():
    global JUDGE, OUT, TRADES_OUT
    args = sys.argv[1:]
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else None
    if "--holdout" in args:            # 2015-07～2020-10 舊資料：整段都是判定期（登記第 6 節）
        JUDGE = ("00000000", "20201231")
        OUT = "data/holdout/bt_dynexit_holdout.json"
        TRADES_OUT = "dynexit_trades_holdout.csv.gz"
    revenue = B.load_revenue()
    trades = {"E1": [], "E2": [], "CTL": []}    # (day, code, scan)
    bmO = {}                                    # day -> [None, n=1..20 全市場平均]
    pend = []                                   # (grp, day, code, st, i) 等籌碼載入後再掃
    state = {"mp": None}

    def collect(day, rows, bm, krows):
        if state["mp"] is None:
            state["mp"] = margin_pct(_CH["days"], _CH["cache"])
            print("融資百分位算得出來的股票 %d 檔" % len(state["mp"]))
        liq = [r for r in rows if r[2]["valE"] is not None and r[2]["valE"] >= 1]
        # 基準：同一天、同樣隔天開盤進、抱 n 天後隔天開盤出的全市場（成交金額 ≥ 1 億）平均
        acc = [[] for _ in range(MAXN + 1)]
        for r in liq:
            st, i = r[6], r[5]
            if i + MAXN + 1 >= len(st["o"]):
                continue
            e = st["o"][i + 1]
            if not e or e <= 0:
                continue
            for n in range(1, MAXN + 1):
                x = st["o"][i + n + 1]
                if x and x > 0:
                    acc[n].append((x * B.af(st, i + 1, i + n + 1) / e - 1) * 100)
        bmO[day] = [None] + [(sum(v) / len(v)) if v else None for v in acc[1:]]
        cache, mp = _CH["cache"], state["mp"]
        for code, mkt, base, d, fwd, i, st in liq:
            g = []
            if B.passes(E1_SPEC, base, d, None):
                g.append("E1")
            rl = revenue.get(code)
            if rl:
                nd = st["dates"][i + 1]
                k = bisect.bisect_right(rl, (nd, float("inf"), True))
                if k > 0:
                    cut, yoy, nh = rl[k - 1]
                    if cut > day and nh and yoy > 0:      # 這一期隔天開盤才第一次看得到
                        g.append("E2")
            for grp in g:
                s = scan(code, st, i, cache, mp)
                if s:
                    trades[grp].append((day, code, s))
        rng = random.Random("%s|%d" % (day, CTL_SEED))
        for r in rng.sample(liq, min(N_CTL, len(liq))):
            s = scan(r[0], r[6], r[5], cache, mp)
            if s:
                trades["CTL"].append((day, r[0], s))

    B.run(limit_days=limit, verbose=True, collect=collect)
    print("筆數：" + "、".join("%s %d" % (k, len(v)) for k, v in trades.items()))

    # ---- 每筆、每條規則、每個 m：出場天數、報酬、超額
    def rec(day, s, rule, m):
        n, why = exit_n(s["first"], rule, m)
        r = s["retO"][n]
        b = bmO.get(day, [None] * (MAXN + 1))[n]
        return n, why, r, (r - b) if b is not None else None

    def nw(daily, hl):
        return B.nw_t(daily, hl)

    def by_day_mean(pairs):
        dd = defaultdict(list)
        for d, v in pairs:
            if v is not None:
                dd[d].append(v)
        return {d: sum(v) / len(v) for d, v in dd.items()}

    def in_p(d, p):
        return p[0] <= d <= p[1]

    # 隨機對照：每天的 Δ（規則 − 跌破月線，超額）
    _dd = {}

    def delta_daily(grp, rule, m, per):
        key = (grp, rule, m, per)
        if key in _dd:
            return _dd[key]
        pairs = []
        for day, code, s in trades[grp]:
            if not in_p(day, per):
                continue
            _, _, _, ex = rec(day, s, rule, m)
            _, _, _, exm = rec(day, s, "MA", m)
            pairs.append((day, (ex - exm) if (ex is not None and exm is not None) else None))
        _dd[key] = by_day_mean(pairs)
        return _dd[key]

    PER = {"judge": JUDGE, "recent": RECENT, "all": ("00000000", "99999999")}
    if "--holdout" in args:
        PER = {"judge": JUDGE, "all": ("00000000", "99999999")}
    out = {"cells": {}}
    for grp in ("E1", "E2", "CTL"):
        for m in MS:
            for rule in RULES:
                for pk, per in PER.items():
                    L = [(day, s) for day, code, s in trades[grp] if in_p(day, per)]
                    if not L:
                        continue
                    rr = [rec(day, s, rule, m) for day, s in L]
                    rets = [x[2] for x in rr]
                    ns = [x[0] for x in rr]
                    exd = by_day_mean([(L[q][0], rr[q][3]) for q in range(len(L))])
                    cell = dict(n=len(L), nd=len(exd), hold=sum(ns) / len(ns),
                                trig=sum(1 for x in rr if x[1] == "條件") / len(rr) * 100,
                                win=sum(1 for r in rets if r - COST > 0) / len(rets) * 100,
                                net=sum(rets) / len(rets) - COST,
                                ex=(sum(exd.values()) / len(exd)) if exd else None,
                                t_ex=nw([exd[d] for d in sorted(exd)], m))
                    if rule != "MA":
                        dd = delta_daily(grp, rule, m, per)
                        cell["d_ma"] = (sum(dd.values()) / len(dd)) if dd else None
                        cell["t_d_ma"] = nw([dd[d] for d in sorted(dd)], m)
                        if grp != "CTL":
                            dc = delta_daily("CTL", rule, m, per)
                            com = sorted(set(dd) & set(dc))
                            did = [dd[d] - dc[d] for d in com]
                            cell["did"] = (sum(did) / len(did)) if did else None
                            cell["t_did"] = nw(did, m)
                            cell["nd_did"] = len(did)
                    out["cells"]["%s|%s|%d|%s" % (grp, rule, m, pk)] = cell

    # ---- 判定（只用判定期 2021-02-24～2025-08-31；m=1 時所有規則都等於隔天賣，不計格）
    def ok(c):
        q1 = c["net"] > 0
        q2 = c.get("d_ma") is not None and c["d_ma"] > 0 and (c.get("t_d_ma") or 0) >= 2
        q3 = c.get("did") is not None and c["did"] > 0 and (c.get("t_did") or 0) >= 2
        return q1, q2, q3

    judge = {}
    fam = {"A": ["A15", "A20", "A25", "A30"], "B": ["B3", "B5", "B10"], "C": ["C15", "C20", "C25", "C30"], "D": ["D80"]}
    n_cells = 0
    for grp in ("E1", "E2"):
        for m in MS[1:]:
            for f, rs in fam.items():
                res = []
                for r in rs:
                    c = out["cells"].get("%s|%s|%d|judge" % (grp, r, m))
                    if not c:
                        res.append(False)
                        continue
                    n_cells += 1
                    q = ok(c)
                    c["q"] = q
                    res.append(all(q) and c["n"] >= 100)
                # 高原：相鄰兩個門檻都通過才算這一族通過（D 只有一格，自己通過就算）
                plateau = res[0] if len(res) == 1 else any(res[k] and res[k + 1] for k in range(len(res) - 1))
                judge["%s|%s|%d" % (grp, f, m)] = dict(pass_cells=[rs[k] for k in range(len(rs)) if res[k]],
                                                       plateau=plateau)
    out["judge"] = judge
    out["meta"] = dict(prereg=PRE, prereg_sha256=(hashlib.sha256(open(PRE, "rb").read()).hexdigest()
                                                   if os.path.exists(PRE) else None),
                       judge_period=JUDGE, ms=MS, rules=RULES, cost=COST, n_cells=n_cells,
                       lucky=round(n_cells * 0.023, 1),
                       n_trades={k: len(v) for k, v in trades.items()},
                       days=len(bmO), start=min(bmO) if bmO else None, end=max(bmO) if bmO else None)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))

    # ---- 逐筆清單（給 GPT 複核）：每筆進場一列——各規則第一次成立是第幾天（空白＝20 天內沒成立）、
    #      抱 n 天後隔天開盤出的報酬 r1～r20、同一天全市場基準 b1～b20。任一規則 × m 都可以從這幾欄重算：
    #      出場天數 = min(第一次成立, m)，報酬 = r[那天]，超額 = r − b。
    with gzip.open(TRADES_OUT, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["grp", "signal_day", "code"] + ["first_" + r for r in RULES if r != "HOLD"]
                   + ["r%d" % n for n in range(1, MAXN + 1)] + ["b%d" % n for n in range(1, MAXN + 1)])
        for grp, L in trades.items():
            for day, code, s in L:
                bb = bmO.get(day, [None] * (MAXN + 1))
                w.writerow([grp, day, code] + [s["first"].get(r, "") for r in RULES if r != "HOLD"]
                           + ["%.4f" % x for x in s["retO"][1:]]
                           + ["" if x is None else "%.4f" % x for x in bb[1:]])

    # ---- 註記（容器讀不到日誌，只讀得到註記；每步最多 10 則）
    lines = []
    for grp in ("E1", "E2"):
        for m in (5, 10, 20):
            base = out["cells"].get("%s|MA|%d|judge" % (grp, m))
            if not base:
                continue
            s = "%s m=%d 跌破月線 淨%+.2f%% n=%d；" % (grp, m, base["net"], base["n"])
            for r in RULES[2:]:
                c = out["cells"].get("%s|%s|%d|judge" % (grp, r, m))
                if c:
                    s += "%s 淨%+.2f Δ%+.2f(t%.1f) DiD%+.2f(t%.1f)%s｜" % (
                        r, c["net"], c.get("d_ma") or 0, c.get("t_d_ma") or 0,
                        c.get("did") or 0, c.get("t_did") or 0, "✓" if all(c.get("q", (0,))) else "")
            lines.append(s)
    for s in lines[:6]:
        print("::notice title=動態出場::" + s[:1800])
    passed = [k for k, v in judge.items() if v["plateau"]]
    print("::notice title=動態出場 判定::%d 格、運氣約 %.1f 格；高原通過：%s" % (
        n_cells, n_cells * 0.023, "、".join(passed) if passed else "無"))


if __name__ == "__main__":
    main()
