#!/usr/bin/env python3
"""明日名單：做空、做多分開的當沖觀察名單＋每檔籌碼（2026-12-23，使用者要求）→ data/daylist.json。

只用本站已有的官方資料（價量、三大法人、融資融券、集保、注意處置、除權息），可公開。
主力、隔日沖分點、八大行庫要分點資料，不進 repo：網頁在使用者的瀏覽器裡用匯入的分點算（watch.html）。
不動 data/watch.json（強勢＋營收創新高，已事先登記，定義不能改）；這裡只讀它。

母體（兩邊共用）：四碼一般股、今天有成交、成交金額 ≥ 1 億、量 ≥ 1,000 張（入門班錄影）、帶寬 ≥ 5%（講義：低於 5% 振幅小，不適合當沖）、
  不是一價到底、下一個交易日不在處置期間（處置中不能現股當沖）。
否決（做空）：上軌斜率 > 3%（講義：避開強勢股，嘎空）。2026-12-26 起所有做空理由都套用（fsell 原本只標提醒）。
理由（一檔可以同時有好幾個；代號對應 watch.html 的說明）
  做空
    b3    反彈放空點：月斜 ≤ 0、位階 ≥ 0（＝backtest.py b3）
    p6    價背離空：漲 ≥ 3%、月斜 ≤ 0、年線乖離 ≥ 20%（＝backtest.py p6）
    dist  高檔出貨股反彈：年線乖離 > 30%，今天漲 ≥ 3% 收紅、或從月線下反彈碰到月線而且收盤沒有比昨天低（12-26 加）；創 60 天新高的不算（新手班 p201～p206，缺主力與散戶條件）
    chan  平行通道碰上軌（monitor.py chanTop）
    aut2  秋天連兩根紅K（monitor.py autumn2）
    fsell 漲停但外資賣超（研究_名單與漲停 第 3 節，探索）
    red   大紅K（收紅、漲 ≥ 5%）：只是候選，網頁算出隔日沖買超 ≥ 量 5% 才列進名單
  做多
    b4    貼上軌強勢走：位階 ≥ 8、上軌斜率 ≥ 3%（＝backtest.py b4；抱到跌破月線才有賺，隔天追沒有）
    c8    投信首日大買：投信買超 ≥ 300 張、連買第 1 天（＝backtest.py c8）
    trend 投信買＋上軌翹＋月線升（新手班 p166）：投信買超 ≥ 量 1%、上軌斜率 ≥ 1%、月斜 > 0。講義還要主力買，網頁另外算
    pb1   創高後第一次回檔到上升月線（monitor.py firstPB）
    low   低檔橫盤爆量大紅K（monitor.py lowburst）
    rev   強勢＋營收創 12 個月新高（data/watch.json）
提醒（warn）：lim 今天漲停（漲 ≥ 9.5%）、open 剛帶量開布林（＝backtest.py b1，隔天追會輸）、hot 高週轉高振幅（隔天追會輸）、sq 券資比 ≥ 20%（嘎空）、
  up3 上軌斜率 > 3%、exd 下一個交易日除權息、attn 近 10 天被列注意
價格、均線 2026-12-29 起都用還原權息價（今天的價格不變）。
門檻都照講義或既有回測定義，沒有用新資料挑過；整份名單沒有回測，標未驗證。
"""
import datetime as dt
import glob
import json
import os

import monitor as M

D = "data"


def rd(*p):
    with open(os.path.join(D, *p), encoding="utf-8") as f:
        return json.load(f)


def table(path):
    """第一行欄名（可能在 | 後面）→ {代號: {欄: 值}}"""
    L = open(path, encoding="utf-8").read().splitlines()
    cols = L[0].split("|")[-1].split(",")
    return L[0], {p[0]: dict(zip(cols, p)) for p in (l.split(",") for l in L[1:] if l)}


def num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def next_day(day):
    cal = rd("market_calendar.json")
    off = set(cal.get("holidays", [])) | set(cal.get("closures", []))
    d = dt.datetime.strptime(day.replace("-", ""), "%Y%m%d").date()
    while True:
        d += dt.timedelta(days=1)
        if d.weekday() < 5 and d.strftime("%Y%m%d") not in off:
            return d.isoformat()


def main():
    head, daily = table(os.path.join(D, "daily.txt"))
    day = head.split("|")[1]
    chead, chips = table(os.path.join(D, "chips.txt"))
    mon, ev, watch = rd("monitor.json"), rd("events", "events.json"), rd("watch.json")
    iso = "%s-%s-%s" % (day[:4], day[4:6], day[6:])
    if mon["date"] != iso or watch["date"] != day:
        print("::warning title=明日名單::日期對不上（日線 %s、四季 %s、名單 %s），跳過" % (iso, mon["date"], watch["date"]))
        return
    chip_ok = chead.split("|")[1] == day
    files = sorted(glob.glob(os.path.join(D, "chip", "*.txt")))
    raw = table(files[-1])[1] if files and files[-1].endswith(day + ".txt") else {}
    shares = {p[0]: num(p[1]) for p in (l.strip().split(",") for l in open(os.path.join(D, "shares.txt"))) if len(p) > 1}
    nxt = next_day(day)
    nx3 = next_day(next_day(nxt))
    ago = (dt.date.fromisoformat(iso) - dt.timedelta(days=14)).isoformat()
    st, wl = mon["strat"], {x["code"] for x in watch["list"]}
    days20 = [r[0] for r in M.load_rows(os.path.join(D, "stock", "2330.txt"))[-20:]]      # 分點算 N 日占量用；沒交易的那天給 null
    out, cnt, cut = [], {}, dict(disp=0, lock=0, up3=0)
    fac = M.factors_today(day)
    for code, d in daily.items():
        if len(code) != 4 or code.startswith("00") or code not in mon["rows"]:
            continue
        R = M.adj_rows(M.load_rows(os.path.join(D, "stock", code + ".txt")), fac.get(code))       # 還原權息（12-29）
        if len(R) < 61 or R[-1][0] != day:
            continue
        o, h, l, c, v = R[-1][1:6]
        pc = R[-2][4]
        ma20, ma20y = num(d["ma20"]), sum(r[4] for r in R[-21:-1]) / 20
        with open(os.path.join(D, "stock", code + ".txt"), encoding="utf-8") as f:
            val = float(f.read().rstrip().rsplit("\n", 1)[-1].split(",")[6] or 0) / 1e4   # 官方成交金額，萬元 → 億
        g = lambda k: num(d[k])
        bw, su, s20, pos, by, vr = g("bbW"), g("slopeUp"), g("slope20"), g("bbPos"), g("biasY"), g("vr20")
        if val < 1 or v < 1000 or bw is None or bw < 5 or None in (su, s20, pos):
            continue
        if h == l:
            cut["lock"] += 1
            continue
        if any(s <= nxt <= e for s, e, _ in ev["band"].get(code, [])):
            cut["disp"] += 1
            continue
        chg = (c / pc - 1) * 100
        k = chips.get(code, {}) if chip_ok else {}
        fgn, inv, invd = num(k.get("fgn")), num(k.get("inv")), num(k.get("invD"))
        hi60 = max(r[2] for r in R[-61:-1])
        S, L = [], []
        if s20 <= 0 and pos >= 0:
            S.append("b3")
        if chg >= 3 and s20 <= 0 and by is not None and by >= 20:
            S.append("p6")
        if by is not None and by > 30 and h < hi60 and ((chg >= 3 and c > o) or (pc < ma20y and h >= ma20 and c >= pc)):
            S.append("dist")
        if code in st["chanTop"]:
            S.append("chan")
        if code in st["autumn2"]:
            S.append("aut2")
        if c > o and chg >= 5:
            S.append("red")
        if chg >= 9.5 and fgn is not None and fgn < 0:
            S.append("fsell")
        if su > 3 and S:
            cut["up3"] += any(x != "red" for x in S)
            S = []
        if pos >= 8 and su >= 3:
            L.append("b4")
        if inv is not None and inv >= 300 and invd == 1:
            L.append("c8")
        if inv is not None and inv >= 0.01 * v and su >= 1 and s20 > 0:
            L.append("trend")
        if code in st["firstPB"]:
            L.append("pb1")
        if code in st["lowburst"]:
            L.append("low")
        if code in wl:
            L.append("rev")
        if not S and not L:
            continue
        W = []
        if chg >= 9.5:
            W.append("lim")
        bwc, wm = g("bbWChg"), g("bbWMin10")
        if (bwc is not None and wm is not None and bwc >= 0.5 and su >= 1 and pos >= 0 and chg >= 1 and (vr or 0) >= 1.5
                and wm <= 10 and bw - bwc <= 15):
            W.append("open")
        amp = (h - l) / pc * 100
        sh = shares.get(code)
        if sh and v / sh * 100 >= 10 and amp >= 5:
            W.append("hot")
        sr = num(k.get("sr"))
        if sr is not None and sr >= 20:
            W.append("sq")
        if su > 3:
            W.append("up3")
        evs = ev["ev"].get(code, [])
        if any(nxt < x[0] <= nx3 and x[1] == "exd" for x in evs):
            W.append("exd3")
        if any(x[0] == nxt and x[1] == "exd" for x in evs):
            W.append("exd")
        if any(ago <= x[0] <= iso and x[1] == "attn" for x in evs):
            W.append("attn")
        r = raw.get(code, {})
        rnd = lambda x, n=2: None if x is None else round(x, n)
        for x in S:
            cnt["S:" + x] = cnt.get("S:" + x, 0) + 1
        for x in L:
            cnt["L:" + x] = cnt.get("L:" + x, 0) + 1
        out.append(dict(
            c=code, n=mon["rows"][code][0], i=mon["rows"][code][13], p=c, g=rnd(chg), v=int(v), b=rnd(val, 1), a=rnd(amp, 1),
            pos=pos, s20=s20, su=su, bw=bw, by=by, vr=vr, S=S, L=L, W=W,
            # 籌碼（張；d＝連幾天，正買負賣）
            f=rnd(fgn, 0), fd=num(k.get("fgnD")), t=rnd(inv, 0), td=invd, ds=rnd(num(r.get("dlrSelf")), 0), dh=rnd(num(r.get("dlrHedge")), 0),
            vs=(lambda q: [int(q[z]) if z in q else None for z in days20])({r[0]: r[5] for r in R[-25:]}),      # 停牌那天給 null（12-29 前整檔給 null，5 日主力會誤標缺）
            m=num(k.get("mgn")), mc=num(k.get("mgnChg")), sr=sr, big=num(k.get("big")), bc=num(k.get("bigChg")), sc=num(k.get("smallChg"))))
    out.sort(key=lambda x: -x["b"])
    td = sorted(glob.glob(os.path.join(D, "tdcc", "*.txt")))
    with open(os.path.join(D, "daylist.json"), "w", encoding="utf-8") as f:
        json.dump(dict(date=iso, next=nxt, chip=chip_ok, mgn=any(x["m"] is not None for x in out),
                       tdcc=os.path.basename(td[-1])[:8] if td else "", cut=cut, days=days20, list=out), f, ensure_ascii=False, separators=(",", ":"))
    real = lambda x: [y for y in x["S"] if y != "red"]
    print("::notice title=明日名單::%s → %s：做空 %d、做多 %d、待隔日沖確認 %d；%s；剔除 %s" % (
        iso, nxt, sum(1 for x in out if real(x)), sum(1 for x in out if x["L"]), sum(1 for x in out if x["S"] == ["red"]), cnt, cut))


if __name__ == "__main__":
    main()
