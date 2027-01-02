#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""今日戰情（使用者 2027-01-02：每個看板要凸顯自己的功能）→ data/war.json，war.js 畫在各頁最上面。

每頁一句「這頁看什麼」＋幾格；每格：名稱、方向、證據、說明、名單。名單全部來自已經算好的檔案（monitor、daylist、picks、watch、日線），這裡不發明新規則。
  方向 side：多／空／轉強／轉弱／小心
  證據 ev：pass 回測有賺、track 用新資料驗證中、none 測不出來或沒測過、fail 回測沒過、avoid 回測說要避開
母體：四碼股票、成交 ≥ 1 億（四季、處置沿用各自名單，也套 1 億，處置例外：處置期間量會縮，不設）。
季節有沒有換，要跟前一個交易日比：data/war_state.json 記兩天。排在 picks.py 之後跑。
"""
import json
import os

import monitor as M
import twse as T

D = "data"
STATE = os.path.join(D, "war_state.json")
SEA = ("spring", "early", "summer", "autumn", "winter")
TOP = ("fallwarn", "fw60", "exit3")
SHORT = dict(back="浪子回頭", east="東山再起", soon="快出關", ceil="天花板＋爆量", floor="地板", fi="外資投信買", fo="外資投信賣", bu="大戶增散戶減", bd="大戶減散戶增",
             upx="年線下起漲", big="春轉夏前", sum="剛進夏天", fall="剛轉弱", win="剛進秋冬")


def rd(*p):
    with open(os.path.join(D, *p), encoding="utf-8") as f:
        return json.load(f)


def rallies(day, codes):
    """疑似起漲／疑似起跌（固定定義：收盤第一次 ≥ 前 20 天最低收盤 × 1.10／第一次 ≤ 前 20 天最高收盤 × 0.90；還原價）"""
    fac = M.factors_today(day.replace("-", ""))
    up, dn = [], []
    for c in codes:
        s = T.read_stock(c)
        R = []
        for d in sorted(s):
            p = s[d].split(",")
            try:
                R.append((d,) + tuple(float(x or 0) for x in p[1:6]))
            except ValueError:
                continue
        R = [r for r in R if r[4] > 0]
        if len(R) < 23 or R[-1][0] != day.replace("-", ""):
            continue
        C = [r[4] for r in M.adj_rows(R, fac.get(c))]
        hit = lambda i, k: C[i] >= min(C[i - 20:i]) * 1.1 if k else C[i] <= max(C[i - 20:i]) * .9
        i = len(C) - 1
        y = sum(C[i - 240:i]) / 240 if i >= 240 else None
        if hit(i, 1) and not hit(i - 1, 1):
            up.append((c, None if y is None else (C[i - 1] / y - 1) * 100))
        if hit(i, 0) and not hit(i - 1, 0):
            dn.append((c, None if y is None else (C[i - 1] / y - 1) * 100))
    return up, dn


def main():
    mon, day_l, pk = rd("monitor.json"), rd("daylist.json"), rd("picks.json")
    wt = rd("watch.json")
    day = mon["date"]
    rows = mon["rows"]
    val = {}
    with open(os.path.join(D, "market.txt"), encoding="utf-8") as f:
        L = f.read().splitlines()
    for l in L[1:]:
        p = l.split(",")
        if len(p) > 8:
            val[p[0]] = float(p[8] or 0) / 1e4
    ok = lambda c: len(c) == 4 and c[0] != "0" and c in rows and val.get(c, 0) >= 1
    P = {x["c"]: x for x in pk["list"]} if pk["date"] == day else {}
    DL = {x["c"]: x for x in day_l["list"]} if day_l["date"] == day else {}

    def item(c, note=""):
        r = rows[c]
        return [c, r[0], r[2], note]

    def tile(k, name, side, ev, why, L, note=lambda c: ""):
        L = sorted(set(L), key=lambda c: -val.get(c, 0))
        return dict(k=k, n=name, s=SHORT.get(k, name), side=side, ev=ev, why=why, c=len(L), list=[item(c, note(c)) for c in L[:60]])

    # 昨天的季節
    try:
        st = json.load(open(STATE, encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    now = {c: [x for x in r[10] if x in SEA] + [x for x in r[11] if x in TOP] for c, r in rows.items() if len(c) == 4 and c[0] != "0"}
    st[day] = now
    keep = sorted(st)[-2:]
    st = {d: st[d] for d in keep}
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, separators=(",", ":"))
    prev = st[keep[0]] if len(keep) == 2 else None
    q = [x for x in day_l.get("days", []) if x < day.replace("-", "")]
    pdv = "%s-%s-%s" % (q[-1][:4], q[-1][4:6], q[-1][6:]) if q else None
    if prev is not None and keep[0] != pdv:
        print("::warning title=今日戰情::前一天的季節是 %s，不是上一個交易日 %s，換季名單先不列" % (keep[0], pdv))
        prev = None
    newly = lambda s: [c for c in now if ok(c) and prev is not None and c in prev and s & set(now[c]) and not s & set(prev[c])]

    codes = [c for c in rows if ok(c)]
    up, dn = rallies(day, codes)
    far = {c: v for c, v in up + dn}
    yt = lambda c: "" if far.get(c) is None else "距年線 %+.0f%%" % far[c]
    strong = [c for c, x in P.items() if x["key"] and ok(c)]

    pages = {}
    pages["index"] = dict(role="查一檔股票的支撐、壓力，和它今天站在哪裡", tiles=[
        tile("b4r", "貼上軌＋營收年增", "多", "pass", "強勢股繼續強：隔天開盤買、跌破月線才賣，每筆 +1.58%（1,357 天）。但一半以上的單賠錢，帳戶中途曾跌約五成。", strong),
        tile("up", "疑似起漲", "轉強", "none", "收盤第一次比前 20 天最低收盤高 10%，而且起漲前在年線上。單靠這個買，長期測不出效果，要再看營收和籌碼。", [c for c, v in up if v is not None and v >= -2.6], yt),
        tile("upx", "年線下的疑似起漲", "小心", "avoid", "看起來像起漲，但長期平均比大盤差 1.9%（抱 40 天），不要因為反彈就追。", [c for c, v in up if v is not None and v < -2.6], yt),
        tile("dn", "疑似起跌", "轉弱", "avoid", "收盤第一次比前 20 天最高收盤低 10%。之後平均比大盤弱，手上有的要檢查；拿來放空扣成本是賠的。", [c for c, _ in dn], yt),
    ])
    c5 = lambda c: "外資 5 日 %s 張、投信 %s 張" % (format(round(P[c]["f5"] or 0), "+,"), format(round(P[c]["t5"] or 0), "+,"))
    big = lambda c: "大戶 4 週 %+.1f 點、散戶 %+.1f 點" % (P[c]["bg"], P[c]["sm"])
    pages["chips"] = dict(role="看誰在買、誰在賣：法人、大戶、主力分點", tiles=[
        tile("fi", "外資、投信一起買", "多", "none", "近 5 天兩邊都買超，各占成交量 1% 以上。同一天一起買長期測不出效果，當輔助看。", [c for c, x in P.items() if x["m"][0] > 0 and x["m"][1] > 0], c5),
        tile("fo", "外資、投信一起賣", "空", "none", "近 5 天兩邊都賣超，各占成交量 1% 以上。手上有的要檢查。", [c for c, x in P.items() if x["m"][0] < 0 and x["m"][1] < 0], c5),
        tile("bu", "大戶增、散戶減", "轉強", "none", "千張大戶 4 週多 0.3 個百分點以上，散戶同時減少。歷史只有約一年，還沒驗證。", [c for c, x in P.items() if (x["bg"] or 0) >= .3 and (x["sm"] or 0) < 0], big),
        tile("bd", "大戶減、散戶增", "轉弱", "none", "籌碼從大戶流到散戶，課程說是高檔出貨的樣子。還沒驗證。", [c for c, x in P.items() if (x["bg"] or 0) <= -.3 and (x["sm"] or 0) > 0], big),
    ])
    L_ = mon.get("disp") or []
    dn_ = lambda q: {d["code"]: d for d in L_ if q(d) and d["code"] in rows}
    back = dn_(lambda d: d["left"] >= 1 and (d["s20"] or 0) >= .4 and d["pos"] is not None and d["pos"] <= 5)
    east = dn_(lambda d: (d.get("east") or 0) >= 10)
    soon = dn_(lambda d: d["left"] <= 1)
    dnote = lambda d: "剩 %d 天、位階 %s%s" % (d["left"], "—" if d["pos"] is None else "%.1f" % d["pos"], "、還沒低頭過" if d["nobow"] else "")
    pages["bias"] = dict(role="找漲過頭、跌過頭，和處置中的股票", tiles=[
        tile("back", "處置中拉回（浪子回頭）", "多", "none", "處置中、月線明顯往上、股價回到月線附近。2026-08 以前的舊制每筆 +2.2%（888 筆），但好處主要來自「處置期買、抱到出關」；新制（每 2 分鐘撮合）只有 59 筆，還不能判斷。", back, lambda c: dnote(back[c])),
        tile("east", "拉回後又漲 10%（東山再起）", "小心", "none", "浪子回頭那天起已經漲 10% 以上。課程把它當出場參考，不是新的買點。", east, lambda c: "已漲 %+.1f%%" % east[c]["east"]),
        tile("soon", "今明兩天出關", "小心", "none", "恢復正常撮合前後波動大。整個處置期都沒低頭的，課程說容易急跌，長期測不出來。", soon, lambda c: dnote(soon[c])),
        tile("ceil", "漲過頭又爆量（天花板）", "多", "track", "直覺是不要追，但過去之後 10 天反而比大盤多 1.0～1.5%。12-31 起用新資料驗證，2027 年 7 月判定。", [c for c, x in P.items() if x["ce"] and x["p"] > x["ce"] and (x["vr"] or 0) > 2], lambda c: "量比 %.1f" % P[c]["vr"]),
        tile("floor", "跌過頭（地板）", "轉強", "none", "離月線遠到自己歷史最低的 5%。跟隨機買差不多，只能提醒可能反彈。", [c for c, x in P.items() if x["fo"] and x["p"] < x["fo"]], lambda c: "爆量" if (P[c]["vr"] or 0) > 2 else ""),
    ])
    bias = lambda c: "離月線位階 %s" % ("—" if rows[c][6] is None else "%.1f" % rows[c][6])
    old = lambda c: "昨天還在盛夏" if prev and "summer" in prev.get(c, []) else ""
    pages["seasons"] = dict(role="判斷股票走到春夏秋冬哪一季，抓換季的那一天", nochange=prev is None, tiles=[
        tile("big", "春轉夏前（飆股前置）", "轉強", "none", "在年底部或支撐上量縮整理，等帶量發動。還沒發動，先放觀察。課程的定義，沒回測過。", [c for c in mon["strat"]["bigrun"] if ok(c)], bias),
        tile("sum", "今天剛進夏天", "轉強", "none", "昨天還不是立夏或盛夏，今天才轉強。剛開布林的立夏，隔天開盤就追會穩定小賠，等拉回再看；盛夏接近「貼上軌強勢走」，但這組條件還沒單獨測。", newly({"early", "summer"}), bias),
        tile("fall", "今天剛出現轉弱警訊", "轉弱", "none", "剛符合入秋警訊、第二次跌破月線，或連 3 天在月線下。手上有的要檢查；還沒回測過。", newly(set(TOP)), old),
        tile("win", "今天剛進秋冬", "空", "none", "月線、上下軌都往下。課程說冬天休息，不要接刀；放空也還沒驗證。", newly({"autumn", "winter"}), old),
    ])
    jl = {"L": [c for c, x in P.items() if x["T"][0] == 2], "S": [c for c, x in P.items() if x["T"][1] == 2]}
    wl = [x["code"] for x in wt["list"] if x["code"] in rows] if str(wt.get("date")) == day.replace("-", "") else []
    pages["watch"] = dict(role="把四季、籌碼、位置合起來，列出明天要盯的股票", next=pk.get("next"), tiles=[
        tile("rev", "強勢＋營收創新高", "多", "track", "目前歷史成績最好的一條：跌破月線才賣、最多 20 天，每筆 +2.67%，勝率只有 39%。用新資料驗證中，2028 年 2 月判定。", wl),
        tile("L", "做多精選", "多", "fail", "四季、籌碼、位置都偏多。長期回測沒過，收紅才買每筆 −0.04%，只當觀察。", jl["L"]),
        tile("S", "做空精選", "空", "fail", "三個都偏空。長期回測沒過，當天補回每筆 −0.32%，只當「不要買」的參考。", jl["S"]),
    ])
    # 回測頁：不是當天名單，是目前各做法的結果（測試結果 5-13、各登記檔；有新結果時改這裡）
    st_ = lambda k, name, side, ev, why, L: dict(k=k, n=name, side=side, ev=ev, why=why, c=len(L), list=[["", a, None, b] for a, b in L])
    pages["bt"] = dict(role="想到一個做法，先查過去有沒有用，再決定要不要照做", tiles=[
        st_("ok", "扣成本後還有賺", "多", "pass", "2021-02～2026-09、1,357 天，扣手續費、稅和 0.3% 滑價。最多抱 10 檔的帳戶沒有明顯贏過大盤，過程會跌四到五成。", [
            ("貼上軌＋營收年增，跌破月線賣", "每筆 +1.58%，勝率 37%"), ("月營收創 12 個月新高，抱 20 天", "每筆 +2.46%，勝率 49%"), ("營收連 3 個月年增超過 20%，抱 20 天", "每筆 +1.45%，勝率 46%")]),
        st_("go", "用新資料驗證中", "多", "track", "過去的數字好看，但是看過資料才挑出來的，所以先把規則寫死，用之後的新資料驗證；中途不看報酬。", [
            ("強勢＋營收創新高，跌破月線賣", "2026-12-31～2027-12-31，2028 年 2 月判定"), ("天花板＋爆量，之後 10 天", "2026-12-31～2027-06-30，2027 年 7 月判定"), ("強勢＋營收年增、隔日當沖空", "2026 年 10 月登記"), ("開布林＋乖離", "2026 年 10 月登記")]),
        st_("bad", "要避開的", "小心", "avoid", "長期平均是賠的，或比大盤差。", [
            ("盤後看到強勢股，隔天開盤追", "1,356 天，穩定小賠"), ("往上帶量開布林，隔天開盤追", "1,356 天，穩定小賠"), ("年線下的疑似起漲，抱 40 天", "比大盤差 1.9%"), ("營收年減的強勢股", "每筆 −0.88%")]),
        st_("no", "測過、看不出效果", "小心", "fail", "不是一定沒用，是長期資料分不出它和運氣的差別。", [
            ("明日名單做多、做空精選", "四格都沒過"), ("地板＋爆量做多", "跟隨機買差不多"), ("K 線型態 15 種、喇叭口、SMC", "沒有一種能賺"), ("突破壓力、外資投信同買", "測不出來"), ("回踩支撐買", "做多扣成本全是賠的")]),
    ])
    mk = pk.get("mk") or []
    out = dict(date=day, next=pk.get("next"), mk=mk, pages=pages)
    with open(os.path.join(D, "war.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("::notice title=今日戰情::%s；%s" % (day, "；".join("%s %s" % (k, "、".join("%s %d" % (t["n"], t["c"]) for t in v["tiles"])) for k, v in pages.items())))


if __name__ == "__main__":
    main()
