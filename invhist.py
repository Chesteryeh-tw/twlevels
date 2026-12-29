#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
投信持股（估計）：官方每日投信買賣超從最早一天一路累加，扣到 0 為止就停在 0。（2026-12-27）

官方沒有公布「投信持股」，各網站的投信持股比率也是這樣估的。抓到的歷史越長越準：
只要投信在這段期間內曾經出清過，累加值就會跟實際一致；一直沒出清過的會偏低（早年就持有的部分算不到）。

來源：證交所 T86、櫃買「三大法人買賣明細資訊」（官方、可指定日期）
產出：data/invhist/<年>.csv.gz   date,code,net（張；只留 4 碼股票、不為 0 的）
      chipstock.py 用 holds() 接上 data/chip 的每日買賣超，寫進每檔的「# trust」段

用法：python invhist.py fetch 2025 2018   從 2025 年往回抓到 2018 年；已有的日子不重抓，連續失敗就停
"""
import csv, datetime, glob, gzip, io, os, sys, time

import twse as T

DIR = os.path.join(T.DATA, "invhist")
PAUSE = 2.0


def first_chip_day():
    """data/chip 從這天開始有每日買賣超，更早的才需要這裡補。"""
    return min(os.path.basename(f)[:8] for f in glob.glob(os.path.join(T.DATA, "chip", "*.txt")))


def _net(rows, iC, iN):
    out = {}
    for r in rows:
        c = T.clean(r[iC]); v = T.pn(r[iN])
        if len(c) == 4 and c.isdigit() and v:
            out[c] = v / 1000
    return out


def twse_day(d):
    """None＝連線失敗；{}＝當天休市；其他＝{代號: 張}。"""
    j = T.get_json("https://www.twse.com.tw/rwd/zh/fund/T86?response=json&date=%s&selectType=ALLBUT0999" % d)
    if j is None:
        return None
    if j.get("stat") != "OK" or not j.get("data"):
        return {} if "沒有符合" in str(j.get("stat")) or j.get("stat") == "OK" else None
    if str(j.get("date")) != d:
        return None
    f = [T.clean(x) for x in j["fields"]]
    iC, iN = T.idx(f, "證券代號"), T.idx(f, "投信買賣超股數")
    return None if min(iC, iN) < 0 else _net(j["data"], iC, iN)


def tpex_day(d):
    j = T.get_json("https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date=%s%%2F%s%%2F%s&id=&response=json" % (d[:4], d[4:6], d[6:]))
    if j is None:
        return None
    for t in j.get("tables") or []:
        f = [T.clean(x) for x in t.get("fields") or []]
        if t.get("date") != "%d/%s/%s" % (int(d[:4]) - 1911, d[4:6], d[6:]) or not t.get("data"):
            continue
        if "投信淨買股數" in f:                       # 2018-01-14 以前的格式
            return _net(t["data"], 0, f.index("投信淨買股數"))
        if len(f) == 24 and f[13] == "買賣超股數":     # 之後的格式欄名重複，投信是第 5 組（跟 chips.py 的 I_INV 同一欄）
            return _net(t["data"], 0, 13)
    return {}


def path(y):
    return os.path.join(DIR, "%s.csv.gz" % y)


def read(y):
    """{日期: {代號: 張}}；沒有投信買賣的交易日也會有一列空代號，才知道抓過了。"""
    out = {}
    if os.path.exists(path(y)):
        with gzip.open(path(y), "rt", encoding="utf-8") as fh:
            for d, c, v in csv.reader(fh):
                if d != "date":
                    out.setdefault(d, {})
                    if c:
                        out[d][c] = float(v)
    return out


def write(y, days):
    os.makedirs(DIR, exist_ok=True)
    s = io.StringIO(); s.write("date,code,net\n")
    for d in sorted(days):
        s.write("%s,,\n" % d)
        for c in sorted(days[d]):
            s.write("%s,%s,%g\n" % (d, c, round(days[d][c], 3)))
    with open(path(y), "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", mtime=0, filename="") as g:
        g.write(s.getvalue().encode("utf-8"))


def fetch_year(y, stop):
    days, bad, seq = read(y), [], 0
    d = min(datetime.date(y, 12, 31), stop - datetime.timedelta(days=1))
    todo = []
    while d.year == y:
        s = d.strftime("%Y%m%d")
        if d.weekday() < 5 and s not in days:
            todo.append(s)
        d -= datetime.timedelta(days=1)
    for rnd in (todo, bad):
        for s in list(rnd):
            a = twse_day(s); b = tpex_day(s) if a else a
            if a is None or b is None or (a and not b):
                seq += 1; print("  %s 失敗（上市 %s、上櫃 %s）" % (s, a and len(a), b and len(b)))
                if rnd is todo:
                    bad.append(s)
                if seq >= 5:
                    write(y, days); print("連續失敗 5 次，停止"); return False
                time.sleep(20); continue
            seq = 0
            if a:
                days[s] = dict(a, **b)
            time.sleep(PAUSE)
    write(y, days)
    print("%d：%d 個交易日，沒抓到 %s" % (y, len(days), [s for s in bad if s not in days]))
    return True


def factors():
    """面額變更、彌補虧損減資、大比例配股（1 股變 1.5 股以上，等於分割）：{代號: [(生效日, 張數倍數)]}。
    現金減資、一般配股沒調整（影響小，公開網站的估計也沒調）。"""
    out = {}
    p = os.path.join(T.DATA, "corporate_actions.csv")
    if os.path.exists(p):
        with open(p, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                a, b = T.pn(r["prev_close"]), T.pn(r["ref_price"])
                if a and b and (r["type"] == "par_change" or (r["type"] == "capital_reduction" and "虧損" in r["reason"]) or (r["type"] == "ex_right" and a >= 1.5 * b)):
                    out.setdefault(r["code"], []).append((r["effective_date"], a / b))
    return out


def holds(daily, codes=None):
    """daily＝{代號: [(日期, 投信買賣超)]}（data/chip）→ {代號: [(日期, 估計持股張數)]}，只回傳 daily 有的日期。"""
    F, h, last, used = factors(), {}, {}, set()

    def step(c, d, v):
        x = h.get(c, 0.0)
        for e, k in F.get(c, ()):
            if last.get(c, "0") < e <= d:
                x *= k
        h[c] = max(0.0, x + (v or 0)); last[c] = d
    first = min((r[0][0] for r in daily.values() if r), default="99999999")
    for f in sorted(glob.glob(os.path.join(DIR, "*.csv.gz"))):
        for d, m in sorted(read(int(os.path.basename(f)[:4])).items()):
            if d < first:
                used.add(d)
                for c, v in m.items():
                    if not codes or c in codes:
                        step(c, d, v)
    out = {}
    for c, rows in daily.items():
        for d, v in rows:
            step(c, d, v)
            out.setdefault(c, []).append((d, h[c]))
    return out, (min(used) if used else first)


if __name__ == "__main__":
    if sys.argv[1:2] == ["fetch"]:
        a, b = int(sys.argv[2]), int(sys.argv[3])
        stop = datetime.datetime.strptime(first_chip_day(), "%Y%m%d").date()
        for y in range(a, b - 1, -1):
            if not fetch_year(y, stop):
                sys.exit(1)
            os.system("%s || true" % os.environ.get("AFTER_YEAR", "true"))
