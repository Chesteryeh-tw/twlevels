#!/usr/bin/env python3
"""庫藏股、法說會：公開資訊觀測站官方彙總表 → data/news/buyback.csv、conf.csv（2027-01-02）。

使用者 2027-01-02：能在 GitHub 每天自動更新的就直接在 GitHub 做，不要靠人工轉貼。
來源（跟月營收同一個官方網站，POST 表單、回 HTML 表格；2021 起都查得到）：
  法說會  mopsov.twse.com.tw/mops/web/ajax_t100sb02_1   TYPEK=sii|otc、year=民國年、month=01～12 或空白（整年）
  庫藏股  mopsov.twse.com.tw/mops/web/ajax_t35sc09      TYPEK、d1／d2＝董事會決議日（民國年月日）、RD=1
請求很少：回補一次約 24 個（每市場每年各 1 個），每天 6 個；每次間隔 5 秒。
遇到驗證頁、非預期頁面或 401／403／429 就整批停，不換位址、不偽裝。

用法：
  python mops_events.py --probe         各抓一個月，印欄位與前幾筆，不寫檔
  python mops_events.py --since 2021    從 2021 年起整年整年抓（回補）
  python mops_events.py --since 2021 --buy   只回補庫藏股
  python mops_events.py                 每天：庫藏股重抓近 200 天決議的（進度會變）、法說會抓本月與前後各一月
"""
import csv
import datetime as dt
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

URL = "https://mopsov.twse.com.tw/mops/web/%s"
UA = "twlevels-mops-events (GitHub Actions; a few queries a day, 5s apart; https://github.com/Chesteryeh-tw/twlevels)"
STOP_HTTP = {401, 403, 407, 429, 451}
MKT = [("sii", "上市"), ("otc", "上櫃")]
DIR = os.path.join("data", "news")
BUY, CONF = os.path.join(DIR, "buyback.csv"), os.path.join(DIR, "conf.csv")
B_COLS = ["date", "market", "code", "name", "purpose", "plan", "low", "high", "start", "end", "done", "bought", "pct", "avg"]
C_COLS = ["date", "time", "market", "code", "name", "invited", "summary"]
NONE = ("查無資料", "查無所需資料", "查無")


class Blocked(Exception):
    pass


class Tables(HTMLParser):
    """把所有表格的列攤平成 [[格, 格, …], …]；只要文字。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, a):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(re.sub(r"\s+", " ", "".join(self.cell)).strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row:
                self.rows.append(self.row)
            self.row = None

    def handle_data(self, d):
        if self.cell is not None:
            self.cell.append(d)


def post(page, form, tries=3):
    body = urllib.parse.urlencode(dict(encodeURIComponent="1", step="1", firstin="1", off="1", **form)).encode()
    for k in range(tries):
        try:
            req = urllib.request.Request(URL % page, data=body, method="POST",
                                         headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in STOP_HTTP:
                raise Blocked("HTTP %d" % e.code)
            if e.code < 500 or k == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if k == tries - 1:
                raise
        time.sleep(20 * (k + 1))


def table(page, form, must):
    """回傳資料列；查無資料回空清單；看不到該有的表頭就停（可能是驗證頁或改版）。"""
    h = post(page, form)
    time.sleep(5)
    if must not in re.sub(r"\s|<br\s*/?>", "", h):
        if any(x in h for x in NONE):
            return []
        raise Blocked("%s 回的不是預期頁面：%s" % (page, re.sub(r"<[^>]+>|\s+", " ", h)[:160].strip()))
    p = Tables()
    p.feed(h)
    return p.rows


def iso(s):
    m = re.search(r"(\d{2,3})/(\d{1,2})/(\d{1,2})", s or "")
    return "%d-%02d-%02d" % (int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3))) if m else ""


def num(s):
    s = re.sub(r"[^\d.]", "", s or "")
    return s.rstrip(".") if s else ""


def buybacks(typek, market, a, b):
    roc = lambda d: "%03d%02d%02d" % (d.year - 1911, d.month, d.day)
    out = []
    for r in table("ajax_t35sc09", {"TYPEK": typek, "d1": roc(a), "d2": roc(b), "RD": "1"}, "預定買回"):
        # 前面：序號 代號 名稱 決議日 目的 總金額上限 預定股數 最低 最高 起 迄 是否執行完畢；
        # 後面從右邊數：原因 占發行% 均價 總金額 占預定% 已註銷轉讓 已買股數（中間有按鈕欄，所以從右邊數）
        if len(r) < 19 or not r[0].isdigit() or not re.fullmatch(r"\w{4,6}", r[1]) or not iso(r[3]):
            continue
        bought, pct, av = num(r[-7]), num(r[-5]), num(r[-3])
        if bought and pct and abs(float(bought) / float(num(r[6])) * 100 - float(pct)) > 1:
            raise Blocked("庫藏股表的欄位對不上（%s %s：%s 股、%s%%），可能改版" % (r[1], r[3], bought, pct))
        out.append(dict(date=iso(r[3]), market=market, code=r[1], name=r[2], purpose=r[4], plan=num(r[6]), low=num(r[7]), high=num(r[8]),
                        start=iso(r[9]), end=iso(r[10]), done=r[11], bought=bought, pct=pct, avg=av))
    return out


def conferences(typek, market, year, month=""):
    out = []
    for r in table("ajax_t100sb02_1", {"TYPEK": typek, "year": str(year - 1911), "month": month, "co_id": ""}, "召開法人說明會日期"):
        if len(r) < 6 or not re.fullmatch(r"\w{4,6}", r[0]) or not iso(r[2]):
            continue
        s = re.sub(r"\s+", "", r[5])
        out.append(dict(date=iso(r[2]), time=r[3][:5], market=market, code=r[0], name=r[1],
                        invited="1" if re.search(r"受邀|應邀|獲邀|邀請", s + r[4]) else "", summary=s[:80]))
    return out


def load(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def save(path, cols, rows):
    os.makedirs(DIR, exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, cols)
        w.writeheader()
        w.writerows(rows)
    os.replace(path + ".tmp", path)


def w2(n):
    """股數 → 張"""
    n = int(float(n or 0))
    return "%s 張" % format(n // 1000, ",") if n >= 1000 else "%d 股" % n


STRONG = re.compile(r"受邀|應邀|獲邀|受.{1,20}邀請|應.{1,20}之?邀|(參加|出席|參與).{0,40}(舉辦|主辦|召開|舉行|論壇|會議|conference)", re.I)
OWN = re.compile(r"公布.{0,3}本公司|本公司將?(舉辦|舉行|召開)|本公司.{0,14}季.{0,10}(財務|營運|業績|法人說明會)|investorday|自辦", re.I)
WEAK = re.compile(r"conference|forum|summit|corporate\s*day|\bday\b|corpday|trip|tour|ndr|roadshow|symposium|week|access|論壇|高峰會|科技日|投資人.{0,4}會議|海外|券商|(證券|投顧|銀行).{0,12}(舉辦|主辦|召開)", re.I)


def invited(r):
    """券商、外資的論壇不是公司自己的法說會：看摘要文字判斷（官方表沒有這一欄），可能有少數誤判。
    官方摘要的固定寫法「參加方式」「欲參加者」不算受邀（01-02 曾把台積電、聯發科的季度法說會誤判成受邀）。"""
    t = r["summary"]
    if STRONG.search(t):
        return True
    return False if OWN.search(t) else bool(WEAK.search(t))


def events():
    """給 events_build.py：[(代號, 日期, 類別, 文字)]。"""
    md = lambda d: d[5:].replace("-", "/")
    out, today = [], dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()
    for r in load(BUY):
        out.append((r["code"], r["date"], "buy", "宣布買庫藏股 %s，%g～%g 元，到 %s" % (
            w2(r["plan"]), float(r["low"] or 0), float(r["high"] or 0), md(r["end"]))))
        if r["bought"] != "" and r["end"] and r["end"] <= today:
            out.append((r["code"], r["end"], "buy", "庫藏股結束：買了 %s（%s%%）" % (w2(r["bought"]), "%.0f" % float(r["pct"] or 0))))
    day = {}
    for r in load(CONF):                      # 同一天好幾場只留一筆，自己開的優先
        k = (r["code"], r["date"])
        day.setdefault(k, []).append((invited(r), r["time"]))
    for (c, d), L in day.items():
        inv, t = min(L)
        out.append((c, d, "confi" if inv else "conf", ("受邀法說（券商場）" if inv else "法說會") + (" " + t if t else "")))
    return out


def main():
    a = sys.argv[1:]
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    if "--probe" in a:
        for tk, mk in MKT:
            for f in (lambda: buybacks(tk, mk, dt.date(2026, 12, 1), today), lambda: conferences(tk, mk, 2026, "07")):
                x = f()
                print("::notice::probe %s %d 筆；%s" % (mk, len(x), x[:2]))
        return
    jobs = []
    if "--since" in a:
        for y in range(int(a[a.index("--since") + 1]), today.year + 1):
            jobs.append((y, ""))
        spans = [(dt.date(y, 1, 1), min(today, dt.date(y, 12, 31))) for y, _ in jobs]
    else:
        m0 = today.replace(day=1)
        for d in (m0 - dt.timedelta(days=1), m0, m0 + dt.timedelta(days=32)):
            jobs.append((d.year, "%02d" % d.month))
        spans = [(today - dt.timedelta(days=200), today)]
    B = {(r["code"], r["date"]): r for r in load(BUY)}
    C = {(r["code"], r["date"], r["time"]): r for r in load(CONF)}
    nb = nc = 0
    if "--buy" in a:
        jobs = []
    try:
        for tk, mk in MKT:
            for s, e in spans:
                for r in buybacks(tk, mk, s, e):
                    B[r["code"], r["date"]] = r
                    nb += 1
            for y, m in jobs:
                new = conferences(tk, mk, y, m)
                if new:          # 這個月整批換掉（會改期、取消）
                    pre = "%d-%s" % (y, m)
                    C = {k: r for k, r in C.items() if not (r["market"] == mk and r["date"].startswith(pre))}
                for r in new:
                    C[r["code"], r["date"], r["time"]] = r
                    nc += 1
    except Blocked as e:
        print("::warning::公開資訊觀測站：%s，已停止" % e)
    if nb or nc:
        save(BUY, B_COLS, sorted(B.values(), key=lambda r: (r["date"], r["code"])))
        save(CONF, C_COLS, sorted(C.values(), key=lambda r: (r["date"], r["code"], r["time"])))
    print("::notice::庫藏股這次 %d 筆、累積 %d；法說會這次 %d 筆、累積 %d" % (nb, len(B), nc, len(C)))
    if not nb and not nc:
        sys.exit(1)


if __name__ == "__main__":
    main()
