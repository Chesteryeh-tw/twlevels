#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
地板／天花板＋爆量（A）、強勢股拉回位階 ≤ 5（B）
事先登記：preregistration/地板天花板與強勢拉回_事先登記_20261213.md（判定照那份，不照這裡的註解）
來源：權證小哥 EP86（師父商學院，錄影 2026-11-12）；規則不是用我們的資料挑的。

共同
  價格一律用還原權息（corporate_actions 因子；均線、乖離、布林、報酬都是）；漲跌停鎖死用前一天收盤換到今天基準＝官方參考價。
  訊號日收盤確認 → 隔天開盤進；出場條件在收盤檢查，成立就隔天開盤出；抱滿上限天數也是隔天開盤出。
  母體：訊號日成交金額 ≥ 1 億（backtest.py valE）。同一格同一檔持有中不重複進場。
  超額＝報酬 − 同一天、同樣隔天開盤進、抱 n 天後隔天開盤出的母體平均；t＝每日平均 Newey-West（落後＝上限天數）。
  隨機對照：每天從母體隨機 30 檔（種子固定），套同一條出場規則。

A 地板／天花板
  乖離＝(收盤 − MA20)／MA20。門檻：前 750 個交易日（不含今天）的乖離，正、負分開，取第 P 百分位（線性內插）；
  可用天數 < 250、或正／負任一組 < 10 筆 → 不算。地板＝MA20 ×（1 − 負門檻），天花板＝MA20 ×（1 + 正門檻）。
  爆量＝今天量 > 前 20 天（不含今天）均量 × 2。跌停鎖死（跌 ≥ 9.5% 且收在最低）不算。
  A1-P：收盤 < 地板 且 爆量 → 做多；出場＝收盤 ≥ MA20 或抱滿 20 天。參考：−10% 停損版（收盤 ≤ 進場 × 0.9）。
  A2-P：收盤 > 天花板 且 爆量 → 看抱 5、10 天的超額（判「不要追」）；放空淨只報告。
  P ∈ {95, 96, 97}。參考：MA60 版（A1）、大型股（當天成交金額前 100）、0050 逐筆、每天全市場地板股家數。
B 強勢股拉回
  月線向上＝MA20 比 5 天前高 0.5% 以上；位階＝(收盤 − MA20)／σ × 5（上軌 +10）。
  訊號＝月線向上且位階由 > 5（昨天）跌到 ≤ 5（今天）。B3／B4 另要求位階 ≥ 0。
  近期開布林＝前 20 個交易日（不含今天）內出現過 b1（backtest.py 往上帶量開布林）。B1、B3 有；B2、B4 沒有。
  出場＝收盤 ≥ 上軌（當天漲停鎖死不賣）或抱滿 20 天。參考：抱滿 5、10 天上限版；前 20 天漲 ≥ 20% 子組。

輸出 data/bt_floor.json、floor_trades.csv.gz（逐筆，給 GPT 複核，只放 Actions 下載區）
用法：python bt_floor.py [--limit N]（--limit 只給容器驗程式用）
"""
import os
import sys
import csv
import gzip
import json
import random
import hashlib
from collections import defaultdict

import numpy as np

import backtest as B

PRE = "preregistration/地板天花板與強勢拉回_事先登記_20261213.md"
B.ADJUST = True                       # 還原權息
COST = B.COST_OVERNIGHT
JUDGE = ("20210224", "20250831")
RECENT = ("20250901", "99999999")
PS = (95, 96, 97)
WIN, MINH, MINSIDE = 750, 250, 10
MAXN = 20
N_CTL, CTL_SEED = 30, 20261213
OUT, TRADES_OUT = "data/bt_floor.json", "floor_trades.csv.gz"
B1_SPEC = B.PRESETS["b1"][2]

_series = {}                          # id(st) -> 還原序列與指標


def series(st):
    k = id(st)
    if k in _series:
        return _series[k]
    n = len(st["c"])
    cum = st.get("adj") or [1.0] * n
    c = np.array([st["c"][j] * cum[j] for j in range(n)], dtype=float)
    o = np.array([(st["o"][j] or np.nan) * cum[j] for j in range(n)], dtype=float)
    h = np.array([(st["h"][j] or np.nan) * cum[j] for j in range(n)], dtype=float)
    l = np.array([(st["l"][j] or np.nan) * cum[j] for j in range(n)], dtype=float)
    ma20, up, lo, pos = B.boll_series(list(c))
    ma20 = np.array([np.nan if x is None else x for x in ma20])
    up = np.array([np.nan if x is None else x for x in up])
    pos = np.array([np.nan if x is None else x for x in pos])
    cs = np.cumsum(np.insert(c, 0, 0.0))
    ma60 = np.full(n, np.nan)
    if n >= 60:
        ma60[59:] = (cs[60:] - cs[:-60]) / 60
    with np.errstate(invalid="ignore", divide="ignore"):
        bias20 = (c - ma20) / ma20
        bias60 = (c - ma60) / ma60
    lot = np.array([x or 0.0 for x in st["lot"]], dtype=float)
    ls = np.cumsum(np.insert(lot, 0, 0.0))
    vprev = np.full(n, np.nan)
    if n > 20:
        vprev[20:] = (ls[20:n] - ls[0:n - 20]) / 20            # 前 20 天（不含今天）
    s = dict(c=c, o=o, h=h, l=l, ma20=ma20, ma60=ma60, up=up, pos=pos, b20=bias20, b60=bias60, lot=lot, vprev=vprev)
    _series[k] = s
    return s


def thresholds(b, i):
    """前 750 天（不含 i）的乖離 → {P: (正門檻, 負門檻)}；不夠就 None。"""
    w = b[max(0, i - WIN):i]
    w = w[~np.isnan(w)]
    if len(w) < MINH:
        return None
    pos, neg = w[w > 0], -w[w < 0]
    if len(pos) < MINSIDE or len(neg) < MINSIDE:
        return None
    return {p: (float(np.percentile(pos, p)), float(np.percentile(neg, p))) for p in PS}


def locked(s, j, down):
    """漲停／跌停鎖死：前收換到今天基準（＝參考價）比 ±9.5%，且收在最高／最低。"""
    pc, c = s["c"][j - 1], s["c"][j]
    if not pc or np.isnan(pc) or np.isnan(c):
        return False
    r = c / pc - 1
    if down:
        return r <= -0.095 and c <= s["l"][j] + 1e-9
    return r >= 0.095 and c >= s["h"][j] - 1e-9


def walk(s, i, rule):
    """從訊號日 i 走最多 20 天；回 (retO[1..20], 第一次成立的天數或 None) 或 None（價格不齊）。
    retO[n]＝抱到第 i+n 天收盤、i+n+1 天開盤出的報酬（%）。"""
    n_all = len(s["c"])
    if i + MAXN + 1 >= n_all:
        return None
    e = s["o"][i + 1]
    if not e or np.isnan(e) or e <= 0:
        return None
    ret, first = [None], None
    for n in range(1, MAXN + 1):
        j = i + n
        nx, cj = s["o"][j + 1], s["c"][j]
        if np.isnan(nx) or nx <= 0 or np.isnan(cj):
            return None
        ret.append((nx / e - 1) * 100)
        if first is None:
            if rule == "ma20" and not np.isnan(s["ma20"][j]) and cj >= s["ma20"][j]:
                first = n
            elif rule == "ma60" and not np.isnan(s["ma60"][j]) and cj >= s["ma60"][j]:
                first = n
            elif rule == "stop" and ((not np.isnan(s["ma20"][j]) and cj >= s["ma20"][j]) or cj <= e * 0.9):
                first = n
            elif rule == "upper" and not np.isnan(s["up"][j]) and cj >= s["up"][j] and not locked(s, j, False):
                first = n
    return ret, first


def main():
    args = sys.argv[1:]
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else None
    cand = defaultdict(list)          # cell -> [(day, code, i, ret, first, tags)]
    ctl = defaultdict(list)           # rule -> [(day, code, ret, first)]
    bmO = {}
    floor_cnt = {}
    last_b1 = {}                      # code -> 最近一次 b1 的 i
    RULES = ("ma20", "stop", "ma60", "upper", "hold")

    def collect(day, rows, bm, krows):
        liq = [r for r in rows if r[2]["valE"] is not None and r[2]["valE"] >= 1]
        acc = [[] for _ in range(MAXN + 1)]
        for r in liq:
            s, i = series(r[6]), r[5]
            if i + MAXN + 1 >= len(s["c"]):
                continue
            e = s["o"][i + 1]
            if np.isnan(e) or e <= 0:
                continue
            for n in range(1, MAXN + 1):
                x = s["o"][i + n + 1]
                if not np.isnan(x) and x > 0:
                    acc[n].append((x / e - 1) * 100)
        bmO[day] = [None] + [(sum(v) / len(v)) if v else None for v in acc[1:]]
        top100 = set(r[0] for r in sorted(liq, key=lambda r: -r[2]["valE"])[:100])
        nfloor = 0
        for r in rows:                                   # b1 要在所有股票上記，不只母體
            code, base, d, i = r[0], r[2], r[3], r[5]
            if B.passes(B1_SPEC, base, d, None):
                last_b1.setdefault(code, []).append(i)
        for code, mkt, base, d, fwd, i, st in liq:
            s = series(st)
            c, v, vp = s["c"][i], s["lot"][i], s["vprev"][i]
            surge = (not np.isnan(vp)) and vp > 0 and v > 2 * vp
            tags = []
            if code in top100:
                tags.append("big")
            if code == "0050":
                tags.append("0050")
            # ---- A
            if surge:
                for mk, bk in (("20", "b20"), ("60", "b60")):
                    m = s["ma" + mk][i]
                    if np.isnan(m):
                        continue
                    th = thresholds(s[bk], i)
                    if th is None:
                        continue
                    for p, (tp, tn) in th.items():
                        if c < m * (1 - tn) and not locked(s, i, True):
                            if mk == "20" and p == 96:
                                nfloor += 1
                            for rule in (("ma20", "stop") if mk == "20" else ("ma60",)):
                                w = walk(s, i, rule)
                                if w:
                                    cand["A1|%s|%d|%s" % (mk, p, rule)].append((day, code, i, w[0], w[1], tags))
                        if mk == "20" and c > m * (1 + tp):
                            w = walk(s, i, "hold")
                            if w:
                                cand["A2|20|%d|hold" % p].append((day, code, i, w[0], w[1], tags))
            # ---- B
            m20, m20b, pos, posy = s["ma20"][i], s["ma20"][i - 5], s["pos"][i], s["pos"][i - 1]
            if not np.isnan(m20) and not np.isnan(m20b) and m20b > 0 and m20 / m20b - 1 > 0.005 \
                    and not np.isnan(pos) and not np.isnan(posy) and posy > 5 and pos <= 5:
                hb = any(i - 20 <= k <= i - 1 for k in last_b1.get(code, [])[-25:])
                c20 = s["c"][i - 20] if i >= 20 else np.nan
                mom = (not np.isnan(c20)) and c20 > 0 and c / c20 - 1 >= 0.20
                tg = tags + (["mom20"] if mom else [])
                w = walk(s, i, "upper")
                if w:
                    for lb in ("any", "ge0"):
                        if lb == "ge0" and pos < 0:
                            continue
                        cand["B|%s|%s|upper" % (lb, "b1" if hb else "nob1")].append((day, code, i, w[0], w[1], tg))
        floor_cnt[day] = (nfloor, len(liq))
        rng = random.Random("%s|%d" % (day, CTL_SEED))
        for r in rng.sample(liq, min(N_CTL, len(liq))):
            s = series(r[6])
            for rule in ("ma20", "upper"):
                w = walk(s, r[5], rule)
                if w:
                    ctl[rule].append((day, r[0], w[0], w[1]))

    B.run(limit_days=limit, verbose=True, collect=collect)

    # ---- 同一格同一檔持有中不重複進場（照主要出場規則、上限 20 天）
    def dedup(L, cap):
        L = sorted(L, key=lambda x: (x[0], x[1]))
        busy, out = {}, []
        for t in L:
            day, code, i, ret, first = t[:5]
            if code in busy and i <= busy[code]:
                continue
            n = first if (first is not None and first <= cap) else cap
            busy[code] = i + n + 1
            out.append(t)
        return out

    for k in list(cand):
        cand[k] = dedup(cand[k], MAXN if not k.startswith("A2") else 10)

    def exit_n(first, cap, rule_on):
        if rule_on and first is not None and first <= cap:
            return first, "條件"
        return cap, "到期"

    def in_p(d, p):
        return p[0] <= d <= p[1]

    def by_day(pairs):
        dd = defaultdict(list)
        for d, x in pairs:
            if x is not None:
                dd[d].append(x)
        return {d: sum(v) / len(v) for d, v in dd.items()}

    def cell_stats(L, cap, rule_on, side, per, ctl_rule=None):
        L = [t for t in L if in_p(t[0], per)]
        if not L:
            return None
        rets, exs, ns = [], [], []
        for t in L:
            day, ret, first = t[0], t[3], t[4]
            n, _ = exit_n(first, cap, rule_on)
            r = ret[n] * side
            b = bmO.get(day, [None] * (MAXN + 1))[n]
            rets.append(r)
            ns.append(n)
            exs.append((day, (r - b * side) if b is not None else None))
        exd = by_day(exs)
        c = dict(n=len(L), nd=len(exd), hold=sum(ns) / len(ns),
                 win=sum(1 for r in rets if r - COST > 0) / len(rets) * 100,
                 net=sum(rets) / len(rets) - COST,
                 ex=(sum(exd.values()) / len(exd)) if exd else None,
                 t_ex=B.nw_t([exd[d] for d in sorted(exd)], cap))
        if ctl_rule:
            ce = []
            for day, code, ret, first in ctl[ctl_rule]:
                if not in_p(day, per):
                    continue
                n, _ = exit_n(first, cap, True)
                b = bmO.get(day, [None] * (MAXN + 1))[n]
                ce.append((day, (ret[n] - b) if b is not None else None))
            cd = by_day(ce)
            com = sorted(set(exd) & set(cd))
            diff = [exd[d] - cd[d] for d in com]
            c["ctl_ex"] = (sum(cd.values()) / len(cd)) if cd else None
            c["vs_ctl"] = (sum(diff) / len(diff)) if diff else None
            c["t_vs_ctl"] = B.nw_t(diff, cap)
        return c

    PER = {"judge": JUDGE, "recent": RECENT, "all": ("00000000", "99999999")}
    out = {"cells": {}, "subgroups": {}}
    spec = {}
    for p in PS:
        spec["A1|20|%d|ma20" % p] = (MAXN, True, 1, "ma20")
        spec["A1|20|%d|stop" % p] = (MAXN, True, 1, "ma20")
        spec["A1|60|%d|ma60" % p] = (MAXN, True, 1, None)
        for cap in (5, 10):
            spec["A2|20|%d|hold@%d" % (p, cap)] = (cap, False, 1, None)
            spec["A2|20|%d|hold@%d|short" % (p, cap)] = (cap, False, -1, None)
    for lb in ("any", "ge0"):
        for hb in ("b1", "nob1"):
            for cap in (5, 10, 20):
                spec["B|%s|%s|upper@%d" % (lb, hb, cap)] = (cap, True, 1, "upper")
    for key, (cap, rule_on, side, cr) in spec.items():
        src = key.split("@")[0].replace("|short", "")
        if "hold@" in key:
            src = key.split("|hold")[0] + "|hold"
        L = cand.get(src, [])
        for pk, per in PER.items():
            c = cell_stats(L, cap, rule_on, side, per, cr)
            if c:
                out["cells"]["%s|%s" % (key, pk)] = c
            for tg in ("big", "0050", "mom20"):
                Lt = [t for t in L if tg in t[5]]
                c = cell_stats(Lt, cap, rule_on, side, per, cr) if Lt else None
                if c:
                    out["subgroups"]["%s|%s|%s" % (key, tg, pk)] = c
    # B：有開布林 − 沒有（同一天相減）
    for lb in ("any", "ge0"):
        for pk, per in PER.items():
            ed = {}
            for hb in ("b1", "nob1"):
                ex = []
                for t in cand.get("B|%s|%s|upper" % (lb, hb), []):
                    if not in_p(t[0], per):
                        continue
                    n, _ = exit_n(t[4], MAXN, True)
                    b = bmO.get(t[0], [None] * (MAXN + 1))[n]
                    ex.append((t[0], (t[3][n] - b) if b is not None else None))
                ed[hb] = by_day(ex)
            com = sorted(set(ed["b1"]) & set(ed["nob1"]))
            diff = [ed["b1"][d] - ed["nob1"][d] for d in com]
            out["cells"]["B|%s|b1-nob1|%s" % (lb, pk)] = dict(nd=len(diff), d=(sum(diff) / len(diff)) if diff else None,
                                                             t=B.nw_t(diff, MAXN))

    # ---- 判定（登記第 A、B 節；判定期 2021-02-24～2025-08-31）
    def passes(c):
        return (c is not None and c["n"] >= 100 and c["nd"] >= 30 and c["net"] > 0 and (c["ex"] or 0) > 0
                and (c["t_ex"] or 0) >= 2 and (c.get("vs_ctl") or 0) > 0 and (c.get("t_vs_ctl") or 0) >= 2)

    J = {}
    a1 = [passes(out["cells"].get("A1|20|%d|ma20|judge" % p)) for p in PS]
    exs = [(out["cells"].get("A1|20|%d|ma20|judge" % p) or {}).get("ex") for p in PS]
    same = all(x is not None for x in exs) and (all(x > 0 for x in exs) or all(x < 0 for x in exs))
    J["A1"] = dict(cells=a1, pass_=sum(a1) >= 2 and same)
    a2 = []
    for p in PS:
        c = out["cells"].get("A2|20|%d|hold@10|judge" % p)
        a2.append(bool(c and c["nd"] >= 30 and c["ex"] is not None and c["ex"] <= 0 and (c["t_ex"] or 0) <= -2))
    J["A2_dont_chase"] = dict(cells=a2, pass_=sum(a2) >= 2)
    for lb in ("any", "ge0"):
        for hb in ("b1", "nob1"):
            J["B|%s|%s" % (lb, hb)] = passes(out["cells"].get("B|%s|%s|upper@20|judge" % (lb, hb)))
    out["judge"] = J
    out["floor_count"] = {d: v for d, v in sorted(floor_cnt.items())}
    out["meta"] = dict(prereg=PRE, prereg_sha256=(hashlib.sha256(open(PRE, "rb").read()).hexdigest()
                                                   if os.path.exists(PRE) else None),
                       judge_period=JUDGE, cost=COST, n_main_cells=10, lucky=0.5,
                       n_cand={k: len(v) for k, v in cand.items()},
                       days=len(bmO), start=min(bmO) if bmO else None, end=max(bmO) if bmO else None)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"),
                  default=lambda o: o.item() if hasattr(o, "item") else str(o))   # numpy 的 bool／數字

    # ---- 逐筆清單：r1～r20＝抱 n 天後隔天開盤出的報酬，b1～b20＝同一天母體基準；first＝出場條件第一次成立的天
    with gzip.open(TRADES_OUT, "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["cell", "signal_day", "code", "first", "tags"] + ["r%d" % n for n in range(1, MAXN + 1)]
                   + ["b%d" % n for n in range(1, MAXN + 1)])
        for k, L in sorted(cand.items()):
            for day, code, i, ret, first, tags in L:
                bb = bmO.get(day, [None] * (MAXN + 1))
                w.writerow([k, day, code, "" if first is None else first, "+".join(tags)]
                           + ["%.4f" % x for x in ret[1:]] + ["" if x is None else "%.4f" % x for x in bb[1:]])

    # ---- 註記
    def fmt(c):
        if not c:
            return "—"
        s = "n%d 天%d 淨%+.2f 超額%+.2f(t%.1f)" % (c["n"], c["nd"], c["net"], c["ex"] or 0, c["t_ex"] or 0)
        if c.get("vs_ctl") is not None:
            s += " 贏對照%+.2f(t%.1f)" % (c["vs_ctl"], c["t_vs_ctl"] or 0)
        return s
    for p in PS:
        print("::notice title=A1 地板爆量 %d::" % p + fmt(out["cells"].get("A1|20|%d|ma20|judge" % p))
              + "｜停損版 " + fmt(out["cells"].get("A1|20|%d|stop|judge" % p)))
    print("::notice title=A2 天花板爆量 10天::" + "｜".join(
        "%d %s" % (p, fmt(out["cells"].get("A2|20|%d|hold@10|judge" % p))) for p in PS))
    print("::notice title=B 強勢拉回::" + "｜".join(
        "%s/%s %s" % (lb, hb, fmt(out["cells"].get("B|%s|%s|upper@20|judge" % (lb, hb))))
        for lb in ("any", "ge0") for hb in ("b1", "nob1")))
    print("::notice title=判定::" + json.dumps(J, ensure_ascii=False, default=lambda o: o.item() if hasattr(o, "item") else str(o)))


if __name__ == "__main__":
    main()
