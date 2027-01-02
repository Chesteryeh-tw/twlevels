#!/usr/bin/env python3
"""重大事件層（注意、處置、除權息、月營收、財報、申報轉讓、庫藏股、法說會、停券、重大訊息）→ data/events/events.json（2026-12-19；研究_EP86與處置股 第 6 節）。

乖離點位分頁與籌碼看板共用，事件名稱直接顯示。只用官方公開資料，可以進 repo。每天由 update.yml 跑（排在 fin_fetch、disposal_fetch 之後）。

各類事件的日期與來源：
  注意、處置   data/disposal/events.json（disposal_fetch.py，官方 OpenAPI 每天累積）；處置標首日，另給起訖區間畫背景帶
  除權息       歷史＝data/corporate_actions.csv（corporate.yml 建的官方事件表，要手動跑，2026-12-22 補到當天）；
               往後＝官方「除權除息預告表」每天累積（上市 TWT48U_ALL、上櫃 tpex_exright_prepost）
  月營收       官方月營收彙總表（上市 t187ap05_L、上櫃 mopsfin_t187ap05_O）每天讀一次，
               **某公司某月營收第一次出現在表上的那個交易日**＝事件日（「本站首次看到」，不是公司申報時間）
  財報         data/fin.json 某公司某季第一次出現的交易日（同上，「本站首次看到」）
  第一次跑時表上已有的營收月、財報季記成 seed、不畫（不知道真正公布日，不放假日期）。
  申報轉讓     data/insider/transfer.csv（insider_fetch.py，12-24 起每天累積）；只放會在市場賣的，日期＝出表日，文字附可賣期間
  庫藏股、法說會、停券、重大訊息   data/news/：庫藏股、法說會用公開資訊觀測站彙總表（mops_events.py，2021 起，每天更新）；停券、重大訊息用官方開放資料（news_fetch.py，2027-01-02 起每天累積）；法說會日期＝開會日，停券＝停券起日。
               股東會沒有另外串接：開會前會停券，看停券就知道

輸出 data/events/events.json：
  {"updated", "asof", "tracking": {類別: 開始記錄日}, "ev": {代號: [[日期, 類別, 文字], ...]},
   "band": {代號: [[起, 迄, 撮合分鐘], ...]}}   日期 YYYY-MM-DD；只留 2025-08-01 以後（網站價量從 2025-08-14 起）
狀態檔 data/events/state.json（首次看到的日期，不要手改）。
遇到網頁、驗證頁或 401／403／429 就停止該來源，不換位址、不偽裝。

用法：python events_build.py [--probe]
"""
import csv
import datetime as dt
import json
import os
import re
import sys
import time

import disposal_fetch as D
import insider_fetch as I
import mops_events as M
import news_fetch as N

OUT_DIR = os.path.join("data", "events")
OUT = os.path.join(OUT_DIR, "events.json")
STATE = os.path.join(OUT_DIR, "state.json")
SINCE = "2025-08-01"
REV = [("上市", "https://openapi.twse.com.tw/v1/opendata/t187ap05_L"),
       ("上櫃", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O")]
EXD = [("上市", "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL"),
       ("上櫃", "https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost")]
CA_KIND = {"ex_dividend": "除息", "ex_right": "除權", "ex_right_dividend": "除權息", "capital_reduction": "減資",
           "par_change": "面額變更", "etf_split": "ETF 分割", "etf_reverse_split": "ETF 反分割"}

K_CODE = ("公司代號", "Code", "SecuritiesCompanyCode", "股票代號")
K_YM = ("資料年月", "DataYearMonth")
K_YOY = ("營業收入-去年同月增減(%)", "營業收入-去年同月增減（%）")
K_XDATE = ("Date", "ExRrightsExDividendDate", "ExDividendDate", "除權除息日期", "除權息日期")
K_XKIND = ("Exdividend", "ExRrightsExDividend", "ExDividend", "權/息", "除權息")
K_XCASH = ("CashDividend", "現金股利", "息值")
K_XSTOCK = ("StockDividendRatio", "無償配股率", "權值")


def market_day():
    """這次資料的交易日（data/meta.json 的 date），讓「首次看到」落在 K 棒上。"""
    try:
        d = json.load(open(os.path.join("data", "meta.json"), encoding="utf-8"))["date"]
        return "%s-%s-%s" % (d[:4], d[4:6], d[6:8])
    except Exception:
        return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()


def num(x):
    try:
        s = str(x).replace(",", "").strip()
        return float(s) if s not in ("", "-", "--") else None
    except (TypeError, ValueError):
        return None


def fetch(url, problems, label):
    try:
        j = D.get(url)
    except D.Blocked as e:
        problems.append("%s 被擋（%s），已停止這個來源" % (label, e))
        return None
    except Exception as e:
        problems.append("%s 取得失敗：%s" % (label, str(e)[:120]))
        return None
    finally:
        time.sleep(1.5)
    if not isinstance(j, list):
        problems.append("%s 回傳不是清單" % label)
        return None
    return j


def ym_label(ym):
    """'11511' 或 '202611' → '2026-11'。"""
    ym = str(ym).strip()
    if re.fullmatch(r"\d{6}", ym) and ym.startswith("20"):
        return "%s-%s" % (ym[:4], ym[4:])
    if re.fullmatch(r"\d{4,5}", ym):
        return "%d-%s" % (int(ym[:-2]) + 1911, ym[-2:])
    return ""


def attn_why(x):
    """注意公告的原因縮成幾個字（最多兩項），公告原文在 data/disposal/attention.csv。"""
    w = []
    m = re.search(r"(漲|跌)幅達?\s*(\d+)", x)
    if m:
        w.append("短期%s %s%%" % (m.group(1), m.group(2)))
    elif "價差" in x:
        w.append("價差大")
    for k, t in (("當日沖銷", "當沖比率高"), ("借券賣出", "借券賣出多"), ("週轉率", "週轉率高"), ("證券公司當日|證券商", "買賣集中少數券商"), ("本益比", "本益比或股價淨值比偏高"), ("放大|日平均成交量", "爆量"), ("溢價|折價", "跟原股價差大")):
        if re.search(k, x):
            w.append(t)
    return "、".join(w[:2])


def main():
    probe = "--probe" in sys.argv
    today = market_day()
    problems = []
    first_run = not os.path.exists(STATE)
    st = {} if first_run else json.load(open(STATE, encoding="utf-8"))
    st.setdefault("tracking", {})
    for k in ("rev", "fin", "exd"):
        st.setdefault(k, {})
        st["tracking"].setdefault(k, today)

    # ---- 月營收：首次看到
    for mkt, url in REV:
        j = fetch(url, problems, mkt + "月營收")
        if probe and j:
            print("::notice::probe %s月營收 %d 筆；欄位 %s；第一筆 %s" % (mkt, len(j), list(j[0].keys()),
                                                              json.dumps(j[0], ensure_ascii=False)[:400]))
        n = 0
        for r in j or []:
            code, ym = D.pick(r, K_CODE), ym_label(D.pick(r, K_YM))
            if not code or not ym:
                continue
            n += 1
            rec = st["rev"].setdefault(code, {})
            if ym not in rec:
                yoy = num(D.pick(r, K_YOY))
                rec[ym] = ["seed" if first_run else today, None if yoy is None else round(yoy, 1)]
        if j and not n:
            problems.append("%s月營收 有 %d 筆但一筆都解析不了" % (mkt, len(j)))

    # ---- 財報：data/fin.json 某季首次出現
    try:
        fq = json.load(open(os.path.join("data", "fin.json"), encoding="utf-8")).get("q", {})
    except Exception:
        fq = {}
        problems.append("讀不到 data/fin.json")
    for code, rows in fq.items():
        rec = st["fin"].setdefault(code, {})
        for row in rows:
            key = "%dQ%d" % (int(row[0]), int(row[1]))
            if key not in rec:
                rec[key] = "seed" if first_run else today

    # ---- 除權息預告：每天累積（日期是除權息日本身，不是首次看到）
    for mkt, url in EXD:
        j = fetch(url, problems, mkt + "除權息預告")
        if probe and j:
            print("::notice::probe %s除權息預告 %d 筆；欄位 %s；第一筆 %s" % (mkt, len(j), list(j[0].keys()),
                                                                json.dumps(j[0], ensure_ascii=False)[:400]))
        n = 0
        for r in j or []:
            code, d = D.pick(r, K_CODE), D.roc(D.pick(r, K_XDATE))
            if not code or not d:
                continue
            n += 1
            kind = D.pick(r, K_XKIND)
            kind = {"息": "除息", "權": "除權", "權息": "除權息"}.get(kind, kind) or "除權息"
            cash = num(D.pick(r, K_XCASH))
            st["exd"].setdefault(code, {})[d] = [kind, cash]
        if j and not n:
            problems.append("%s除權息預告 有 %d 筆但一筆都解析不了" % (mkt, len(j)))

    if probe:
        for p in problems:
            print("::warning::重大事件：" + p)
        return

    # ---- 組合
    ev, band = {}, {}

    def add(code, d, typ, text):
        if d and d >= SINCE:
            ev.setdefault(code, []).append([d, typ, text])

    try:
        de = json.load(open(D.EVENTS, encoding="utf-8"))
    except Exception:
        de = {"attn": {}, "disp": {}}
        problems.append("讀不到 data/disposal/events.json")
    why = {}
    try:
        for r in D.read_csv(D.ATTN, D.A_HEAD):
            if r["date"] >= SINCE:
                why[(r["code"], r["date"])] = attn_why(r["info"])
    except OSError:
        pass
    for code, days in de.get("attn", {}).items():
        for d in days:
            w = why.get((code, d))
            add(code, d, "attn", "注意" + ("：" + w if w else ""))
    for code, segs in de.get("disp", {}).items():
        for s, e, mm, _ann, _why in segs:
            add(code, s, "disp", "處置至 %s%s" % (e[5:].replace("-", "/"), "・每 %d 分撮合" % mm if mm else ""))
            if e >= SINCE:
                band.setdefault(code, []).append([s, e, mm])

    seen_x = set()
    ca = os.path.join("data", "corporate_actions.csv")
    ca_last = ""                                        # 官方事件表建到哪天（不超過資料日），給頁面顯示
    if os.path.exists(ca):
        with open(ca, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                d = r["effective_date"]
                d = "%s-%s-%s" % (d[:4], d[4:6], d[6:8])
                if d <= today:
                    ca_last = max(ca_last, d)
                if d < SINCE or r["type"] not in CA_KIND:
                    continue
                txt = CA_KIND[r["type"]]
                try:
                    v = num(json.loads(r["source_row"]).get("權值+息值"))
                except Exception:
                    v = None
                if r["type"] == "ex_dividend" and v:
                    txt += " %.2f 元" % v
                add(r["code"], d, "exd", txt)
                seen_x.add((r["code"], d))
    for code, m in st["exd"].items():
        for d, (kind, cash) in m.items():
            if (code, d) in seen_x:
                continue
            add(code, d, "exd", kind + (" %.2f 元" % cash if cash and "息" in kind else ""))

    for code, m in st["rev"].items():
        for ym, (seen, yoy) in m.items():
            if seen != "seed":
                add(code, seen, "rev", "%s月營收%s" % (int(ym[5:]), "" if yoy is None else " 年增 %+.1f%%" % yoy))
    for code, m in st["fin"].items():
        for q, seen in m.items():
            if seen != "seed":
                add(code, seen, "fin", "%s 財報" % q)

    # ---- 內部人申報轉讓：同一檔同一天合併（12-24）
    ins, ins_since = {}, ""
    for r in I.load():
        ins_since = min(ins_since or r["date"], r["date"])
        if I.is_sell(r["method"]):
            g = ins.setdefault((r["code"], r["date"]), [0, r["start"], r["end"], set()])
            g[0] += int(r["shares"] or 0)
            g[1], g[2] = min(g[1], r["start"]), max(g[2], r["end"])
            g[3].add(r["method"].replace("交易", ""))
    for (code, d), (sh, s, e, how) in ins.items():
        lots = "%s 張" % format(sh // 1000, ",") if sh >= 1000 else "%d 股" % sh
        add(code, d, "ins", "申報轉讓 %s（%s），%s～%s 可賣" % (lots, "、".join(sorted(how)), s[5:].replace("-", "/"), e[5:].replace("-", "/")))

    # ---- 庫藏股、法說會、停券、重大訊息（2027-01-02）；同一檔同一天同一類文字相同只留一筆
    news, auto = N.rows(), N.load()
    done, tab = set(), {}
    try:                                                # 公開資訊觀測站彙總表（2021 起）為主，每日重大訊息補它沒有的
        for code, d, kind, text in M.events():
            add(code, d, kind, text)
            tab.setdefault((code, kind[:4]), set()).add(d)
    except Exception as e:
        problems.append("庫藏股、法說會彙總表讀取失敗：%s" % str(e)[:120])
    near = lambda a, b: abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days) <= 3
    for r in news:
        if r["kind"] in ("conf", "confi") and r["date"] in tab.get((r["code"], "conf"), ()):
            continue
        if r["kind"] == "buy" and "宣布" in r["text"] and any(near(r["date"], d) for d in tab.get((r["code"], "buy"), ())):
            continue
        k = (r["code"], r["date"], r["kind"], r["text"])
        if k not in done:
            done.add(k)
            add(r["code"], r["date"], r["kind"], r["text"])
    news_since = min((r["said"] for r in auto if r["kind"] != "cover"), default="")

    for code in ev:
        ev[code].sort()
    os.makedirs(OUT_DIR, exist_ok=True)
    out = dict(updated=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M"), asof=today,
               tracking=dict(attn=de.get("since") or "", disp=de.get("since") or "", exd="歷史到 %s；預告 " % (ca_last or "—") +
                             st["tracking"]["exd"] + " 起累積", rev=st["tracking"]["rev"], fin=st["tracking"]["fin"], ins=ins_since, news=news_since),
               ev=ev, band=band)
    for path, obj in ((STATE, st), (OUT, out)):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        os.replace(tmp, path)
    cnt = {}
    for L in ev.values():
        for x in L:
            cnt[x[1]] = cnt.get(x[1], 0) + 1
    print("::notice::重大事件：%d 檔、%s；處置帶 %d 檔%s" % (
        len(ev), "、".join("%s %d" % (k, v) for k, v in sorted(cnt.items())), len(band),
        "；問題 %d 項" % len(problems) if problems else ""))
    for p in problems:
        print("::warning::重大事件：" + p)


if __name__ == "__main__":
    main()
