#!/usr/bin/env python3
"""四季、未驗證策略名單、處置監測、關鍵價位（2026-12-21，網站改版；使用者 12-20～21 決定）。

只用本站已有的官方價量（data/stock/<代號>.txt）、名稱（data/market.txt）、處置期間（data/events/events.json）。
全部是「觀察」，沒有回測過的一律標未驗證；主力籌碼（主 5／10／20）要分點，這裡不算（四季頁標「待接分點」）。

輸出
  data/monitor.json    {"date", "rows": {代號: [名稱, 收, 漲跌%, 月斜, 上軌斜, 下軌斜, 位階, 帶寬, 年乖, 量比, 季節碼, 旗標碼]},
                        "disp": [處置監測列...], "strat": {策略: [代號...]}}
  data/keylevels.json  {"date", "kl": {代號: [[下緣, 上緣, 碰幾天, "R"/"S"], ...]}}  每邊最近 2 個價區

定義（單日 %：今 ÷ 昨 − 1；位階＝(收 − 月線) ÷ 母體標準差 × 5；帶寬＝上軌 ÷ 下軌 − 1；年乖＝收 ÷ 年線 − 1）
  季節（《四季投資法》講義 CH2 p4、CH3 p6、CH4 p4、CH5 p3，只取價量條件；可以同時符合好幾季）
    春：月斜 −1～1、帶寬 < 10%、殖利率 > 5%（官方殖利率，company_fetch.py；那個檔不在時不套這條）
    立夏：量 > 500 張、月斜 < 0.5、上軌斜 > 1、位階 > 8、年乖 < 30%
    盛夏：月斜 > 0.5 且 上軌斜 > 1
    秋：月斜 −1～0 且 年乖 > 30%
    冬：月斜、上軌斜、下軌斜都 < −0.5
  今天沒成交、停牌、已下市的股票不進季節、策略、關鍵價位（2026-12-22 修：之前用最後一天的舊資料混進名單），列在 stale
  入秋檢查 chk（講義 CH7 p2 四項；門檻是 Claude 訂的）：[利多不漲＝最近一期營收創 12 個月新高、但收盤 ≤ 20 天前,
    月線下彎, 近 20 天跌破月線次數, 近 30 天注意次數, 近 30 天處置次數（講義看龍頭股，這裡看本檔）]
  族群 inds（官方產業別，≥ 5 檔）：[產業, 檔數, 今天漲跌中位, 近 20 天漲跌中位, 站上月線 %, 盛夏檔數, 秋或入秋警訊檔數, 處置中檔數, 近 30 天被注意檔數]
  旗標
    入秋警訊：近 20 天收盤由上往下跌破月線 ≥ 2 次，且月線或季線單日斜率 < 0（講義 CH7），
              而且還在高檔（年線乖離 > 10%；講義的前提是夏天之後，Claude 加的，不然盤整股天天跌破月線都會被列進來）
    紀律退出：今天是連續第 3 天收在月線下（跌破月線三天沒站回，CH7）
    空頭排列：收 < 10MA < 20MA < 60MA（CH5）
    量窒息：量 < 前 20 天均量 × 0.8（CH2）
  策略（都未驗證，定義寫死在這裡，之後要回測再寫事先登記）
    （ETF＝00 開頭不列入策略名單）
    bigrun  飆股前置：近 60 天最高 ÷ 最低 ≥ 1.2、收 ≥ 季線且季線上升、近 5 天均量 < 前 20 天均量 × 0.7、
            收盤在支撐價區內或上方 2% 內（使用者 12-20）
    lowburst 低檔橫盤爆量大紅K：昨天位階 ≤ 0 且帶寬 ≤ 10%、今天量 ≥ 前 20 天均量 × 2、漲 ≥ 5%、收紅（新手班 p166）
    chanTop 平行通道碰上軌：上下軌單日斜率都在 ±0.3% 內、帶寬 ≥ 10%、最高 ≥ 上軌（影片 4-4，做空方向）
    autumn2 秋天連兩紅K：季節含秋、今天和昨天都收紅（入門班錄影，做空方向）
    firstPB 創高後第一次回檔到上升月線：近 20 天內創 60 天新高、月線單日斜率 > 0、今天最低 ≤ 月線 × 1.01 且收 ≥ 月線、創高後第一次碰（進階班錄影）
  處置監測（處置期間來自官方公告；基準價＝進處置前一天收盤）
    剩天＝明天起到出關日（含）的交易日數（休市表 data/market_calendar.json）
    浪子回頭＝處置中、月線單日斜率 > 0、位階 ≤ 5（另標 ≤ 3）；月斜主要門檻待使用者決定（研究_EP86與處置股 2b）
  關鍵價位：近 60 天每天的最高、最低，±1% 內算同一價區，碰到（最高或最低落在區內）≥ 2 天才算；
            價區整個在收盤上方＝壓力、下方＝支撐，各取最近 2 個（使用者 12-20）
"""
import csv
import datetime as dt
import glob
import json
import math
import os
import statistics

STOCK = os.path.join("data", "stock")


def load_rows(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for l in f:
            if not l.strip() or l[0] == "#":
                continue
            p = l.rstrip("\n").split(",")
            if len(p) < 6:
                continue
            try:
                o, h, lo, c = float(p[1]), float(p[2]), float(p[3]), float(p[4])
                v = float(p[5] or 0)
            except ValueError:
                continue
            if c <= 0:
                continue
            out.append((p[0], o, h, lo, c, v))
    return out


def sma(a, n):
    r, s = [None] * len(a), 0.0
    for i, x in enumerate(a):
        s += x
        if i >= n:
            s -= a[i - n]
        if i >= n - 1:
            r[i] = s / n
    return r


def sdpop(a, n, ma):
    r = [None] * len(a)
    for i in range(n - 1, len(a)):
        m = ma[i]
        r[i] = math.sqrt(sum((a[j] - m) ** 2 for j in range(i - n + 1, i + 1)) / n)
    return r


def pct(a, b):
    return (a / b - 1) * 100 if a is not None and b else None


def key_levels(H, L, close, days=60, tol=0.01):
    H, L = H[-days:], L[-days:]
    pts = [(x, i) for i, x in enumerate(H)] + [(x, i) for i, x in enumerate(L)]
    cands = []
    for p, _ in pts:
        lo, hi = p * (1 - tol), p * (1 + tol)
        dset = {i for i in range(len(H)) if lo <= H[i] <= hi or lo <= L[i] <= hi}
        if len(dset) >= 2:
            mem = [x for x, _ in pts if lo <= x <= hi]
            cands.append((len(dset), min(mem), max(mem)))
    cands.sort(key=lambda z: -z[0])
    zones = []
    for n, lo, hi in cands:
        if any(not (hi < a or lo > b) for _, a, b in zones):
            continue
        zones.append((n, lo, hi))
    res = sorted([z for z in zones if z[1] > close], key=lambda z: z[1])[:2]
    sup = sorted([z for z in zones if z[2] < close], key=lambda z: -z[2])[:2]
    r2 = lambda x: round(x, 2)
    return [[r2(lo), r2(hi), n, "R"] for n, lo, hi in res] + [[r2(lo), r2(hi), n, "S"] for n, lo, hi in sup]


def trading_days_after(today, end, closed):
    d, k = dt.date.fromisoformat(today), 0
    e = dt.date.fromisoformat(end)
    while d < e:
        d += dt.timedelta(days=1)
        if d.weekday() < 5 and d.strftime("%Y%m%d") not in closed:
            k += 1
    return k


def main():
    names = {}
    try:
        comp = json.load(open(os.path.join("data", "company.json"), encoding="utf-8"))
    except Exception:
        comp = {"date": "", "c": {}}
    has_yield = any(v[2] is not None for v in comp["c"].values())
    for r in csv.DictReader(open(os.path.join("data", "corporate_actions.csv"), encoding="utf-8-sig")):   # 已下市的名稱只剩這裡有
        try:
            s = json.loads(r["source_row"])
            names[r["code"]] = (s.get("名稱") or s.get("股票名稱") or "").strip() or names.get(r["code"], "")
        except Exception:
            pass
    for c, v in comp["c"].items():
        if v[0]:
            names[c] = v[0]
    with open(os.path.join("data", "market.txt"), encoding="utf-8") as f:
        mkt_lines = f.readlines()
        mkt_date = mkt_lines[0].split("|")[1]              # 市場資料日 YYYYMMDD
        for l in mkt_lines[1:]:
            p = l.split(",")
            if len(p) > 1 and p[0]:
                names[p[0]] = p[1]
    try:
        cal = json.load(open(os.path.join("data", "market_calendar.json"), encoding="utf-8"))
        closed = set(cal.get("holidays", [])) | set(cal.get("closures", []))
    except Exception:
        closed = set()
    try:
        _ev = json.load(open(os.path.join("data", "events", "events.json"), encoding="utf-8"))
        band, evs = _ev.get("band", {}), _ev.get("ev", {})
    except Exception:
        band, evs = {}, {}
    try:
        _rf = json.load(open(os.path.join("data", "rev_flags.json"), encoding="utf-8"))
        rev_high = set(_rf.get("new_high", []))
    except Exception:
        rev_high = set()
    iso = lambda d: "%s-%s-%s" % (d[:4], d[4:6], d[6:])
    today = iso(mkt_date)
    ago30 = (dt.date.fromisoformat(today) - dt.timedelta(days=30)).isoformat()
    stale, grp = {}, {}

    rows, kl, strat, disp = {}, {}, {k: [] for k in ("bigrun", "lowburst", "chanTop", "autumn2", "firstPB")}, []
    for path in sorted(glob.glob(os.path.join(STOCK, "*.txt"))):
        code = os.path.basename(path)[:-4]
        R = load_rows(path)
        if len(R) < 61:
            continue
        D = [r[0] for r in R]
        O = [r[1] for r in R]
        H = [r[2] for r in R]
        L = [r[3] for r in R]
        C = [r[4] for r in R]
        V = [r[5] for r in R]
        n = len(C)
        fresh = D[-1] == mkt_date                          # 今天沒成交、停牌、下市的，不進季節、策略、價位
        if not fresh:
            stale[code] = [names.get(code, ""), iso(D[-1])]
        ma10, ma20, ma60 = sma(C, 10), sma(C, 20), sma(C, 60)
        ma240 = sma(C, 240)
        sd = sdpop(C, 20, ma20)
        up = [m + 2 * s if m is not None else None for m, s in zip(ma20, sd)]
        lo_b = [m - 2 * s if m is not None else None for m, s in zip(ma20, sd)]
        t = n - 1
        if ma20[t - 1] is None or ma60[t - 1] is None:
            continue
        v20 = sum(V[t - 20:t]) / 20 if t >= 20 else None
        s20 = pct(ma20[t], ma20[t - 1])
        s60 = pct(ma60[t], ma60[t - 1])
        sU = pct(up[t], up[t - 1])
        sL = pct(lo_b[t], lo_b[t - 1])
        pos = (C[t] - ma20[t]) / sd[t] * 5 if sd[t] else None
        posY = (C[t - 1] - ma20[t - 1]) / sd[t - 1] * 5 if sd[t - 1] else None
        bw = pct(up[t], lo_b[t]) if lo_b[t] and lo_b[t] > 0 else None
        bwY = pct(up[t - 1], lo_b[t - 1]) if lo_b[t - 1] and lo_b[t - 1] > 0 else None
        biasY = pct(C[t], ma240[t]) if ma240[t] else None
        chg = pct(C[t], C[t - 1])
        vr = V[t] / v20 if v20 else None
        lots = V[t]                                     # data/stock 的量是張

        seas = []
        yld, ind = (comp["c"].get(code) or ["", "", None])[2], (comp["c"].get(code) or ["", ""])[1]
        if (s20 is not None and -1 <= s20 <= 1 and bw is not None and bw < 10
                and (not has_yield or (yld is not None and yld > 5))):
            seas.append("spring")
        if (lots > 500 and s20 is not None and s20 < 0.5 and sU is not None and sU > 1 and pos is not None and pos > 8
                and biasY is not None and biasY < 30):
            seas.append("early")
        if s20 is not None and s20 > 0.5 and sU is not None and sU > 1:
            seas.append("summer")
        if s20 is not None and -1 <= s20 <= 0 and biasY is not None and biasY > 30:
            seas.append("autumn")
        if s20 is not None and s20 < -0.5 and sU is not None and sU < -0.5 and sL is not None and sL < -0.5:
            seas.append("winter")

        flags = []
        crosses = sum(1 for i in range(max(1, t - 19), t + 1)
                      if ma20[i - 1] is not None and C[i - 1] >= ma20[i - 1] and C[i] < ma20[i])
        if (crosses >= 2 and ((s20 is not None and s20 < 0) or (s60 is not None and s60 < 0))
                and biasY is not None and biasY > 10):
            flags.append("fallwarn")
        if all(C[i] < ma20[i] for i in (t, t - 1, t - 2)) and C[t - 3] >= ma20[t - 3]:
            flags.append("exit3")
        if ma10[t] and C[t] < ma10[t] < ma20[t] < ma60[t]:
            flags.append("bear")
        if v20 and V[t] < 0.8 * v20:
            flags.append("quiet")

        near = [e for e in evs.get(code, []) if ago30 <= e[0] <= today and e[1] in ("attn", "disp")]
        chk = [bool(code in rev_high and C[t] <= C[t - 20]),              # 利多不漲
               bool(s20 is not None and s20 < 0),                         # 月線下彎
               crosses,                                                   # 近 20 天跌破月線次數
               sum(1 for e in near if e[1] == "attn"), sum(1 for e in near if e[1] == "disp")]
        levels = key_levels(H, L, C[t]) if fresh else []
        if levels:
            kl[code] = levels

        # 策略（未驗證）
        hi60, lo60 = max(H[-60:]), min(L[-60:])
        v5 = sum(V[t - 4:t + 1]) / 5
        etf = code.startswith("00") or not fresh           # ETF、今天沒交易的都不列入策略名單
        if (not etf and hi60 / lo60 >= 1.2 and v20 and v5 < 0.7 * v20 and ma60[t] and C[t] >= ma60[t]
                and s60 is not None and s60 > 0):
            for lo_z, hi_z, _, side in levels:
                if side == "S" and C[t] <= hi_z * 1.02:
                    strat["bigrun"].append(code)
                    break
        if (not etf and posY is not None and posY <= 0 and bwY is not None and bwY <= 10 and v20 and V[t] >= 2 * v20
                and chg is not None and chg >= 5 and C[t] > O[t]):
            strat["lowburst"].append(code)
        if (not etf and sU is not None and sL is not None and abs(sU) <= 0.3 and abs(sL) <= 0.3 and bw is not None and bw >= 10
                and H[t] >= up[t]):
            strat["chanTop"].append(code)
        if not etf and "autumn" in seas and C[t] > O[t] and C[t - 1] > O[t - 1]:
            strat["autumn2"].append(code)
        if not etf and s20 is not None and s20 > 0 and L[t] <= ma20[t] * 1.01 and C[t] >= ma20[t]:
            j = max(range(n - 20, n), key=lambda i: H[i])               # 近 20 天最高那天
            if H[j] >= max(H[max(0, j - 60):j + 1]):                    # 那天是 60 天新高
                touched = any(L[i] <= ma20[i] * 1.01 for i in range(j + 1, t) if ma20[i])
                if not touched and j < t:
                    strat["firstPB"].append(code)

        r1 = lambda x: None if x is None else round(x, 2)
        if fresh:
            rows[code] = [names.get(code, ""), C[t], r1(chg), r1(s20), r1(sU), r1(sL), r1(pos), r1(bw), r1(biasY),
                          r1(vr), seas, flags, yld, ind, chk]
            if ind and not code.startswith("00"):
                grp.setdefault(ind, []).append((chg, pct(C[t], C[t - 20]), C[t] > ma20[t], seas, flags, chk))

        # 處置監測
        for s, e, mm in band.get(code, []):
            if s <= today <= e:
                k0 = max((i for i in range(n) if "%s-%s-%s" % (D[i][:4], D[i][4:6], D[i][6:]) < s), default=None)
                base = C[k0] if k0 is not None else None
                cum = pct(C[t], base) if base else None
                left = trading_days_after(today, e, closed)
                disp.append(dict(code=code, name=names.get(code, ""), start=s, end=e, mm=mm, left=left,
                                 close=C[t], cum=r1(cum), pos=r1(pos), s20=r1(s20), ind=ind,
                                 last="" if fresh else iso(D[-1]),
                                 comeback=bool(s20 is not None and s20 > 0 and pos is not None and pos <= 5),
                                 comeback3=bool(s20 is not None and s20 > 0 and pos is not None and pos <= 3)))

    date = today
    med = lambda a: None if not a else round(statistics.median(a), 2)
    dcnt = {}
    for d in disp:
        dcnt[d["ind"]] = dcnt.get(d["ind"], 0) + 1
    inds = sorted([[g, len(v), med([x[0] for x in v if x[0] is not None]), med([x[1] for x in v if x[1] is not None]),
                    round(sum(1 for x in v if x[2]) / len(v) * 100),
                    sum(1 for x in v if "summer" in x[3]), sum(1 for x in v if "autumn" in x[3] or "fallwarn" in x[4]),
                    dcnt.get(g, 0), sum(1 for x in v if x[5][3] > 0)]
                   for g, v in grp.items() if len(v) >= 5], key=lambda z: -(z[3] or 0))
    disp.sort(key=lambda d: (d["left"], d["code"]))
    with open(os.path.join("data", "monitor.json"), "w", encoding="utf-8") as f:
        json.dump(dict(date=date, ydate=comp["date"], hasy=has_yield, rows=rows, disp=disp, strat=strat,
                       stale=stale, inds=inds), f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join("data", "keylevels.json"), "w", encoding="utf-8") as f:
        json.dump(dict(date=date, kl=kl), f, ensure_ascii=False, separators=(",", ":"))
    cnt = {k: sum(1 for r in rows.values() if k in r[10]) for k in ("spring", "early", "summer", "autumn", "winter")}
    print("::notice::四季與監測 %s：%d 檔；季節 %s；策略 %s；處置中 %d；關鍵價位 %d 檔；今天沒交易 %d；族群 %d；名稱空白 %d；殖利率%s" % (
        date, len(rows), cnt, {k: len(v) for k, v in strat.items()}, len(disp), len(kl), len(stale), len(inds),
        sum(1 for r in rows.values() if not r[0]), "有" if has_yield else "沒有（春不套這條）"))


if __name__ == "__main__":
    main()
