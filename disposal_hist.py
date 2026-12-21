#!/usr/bin/env python3
"""注意股、處置股的歷史公告（官方網站的歷史查詢，2026-12-21，使用者要 GitHub 自己抓，不等 GPT）。

每天的抓取在 disposal_fetch.py（官方 OpenAPI，只給最近幾天）；這支補 2021 年起的歷史，
寫進同一份 data/disposal/attention.csv、disposal.csv（主鍵去重），再重建 events.json。
一次查一個月，每次間隔 3 秒；遇到網頁、驗證頁或 401／403／429 就整批停，不換位址、不偽裝。

來源（官方公開查詢，回 JSON）：
  上櫃注意  https://www.tpex.org.tw/www/zh-tw/bulletin/attention?startDate=YYYY/MM/DD&endDate=YYYY/MM/DD&response=json
  上櫃處置  https://www.tpex.org.tw/www/zh-tw/bulletin/disposal?（同上）
  上市注意  https://www.twse.com.tw/rwd/zh/announcement/notice?...&response=json
  上市處置  https://www.twse.com.tw/rwd/zh/announcement/punish?...&response=json
  上市兩支的參數先用 --probe 確認（容器連不到證交所，只能在 Actions 試）。

用法：
  python disposal_hist.py --probe             每個來源只查 2021-01 一個月，印欄位與前兩筆，不寫檔
  python disposal_hist.py 2021-01 2026-12     逐月抓、合併、寫檔
  python disposal_hist.py 2021-01,2023-07 x 上櫃   只補清單裡的月份、只抓一個市場（第二個參數不用）
"""
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.request

import disposal_fetch as D

UA = "twlevels-disposal-history (GitHub Actions; monthly queries, 3s apart; https://github.com/Chesteryeh-tw/twlevels)"
TPEX = "https://www.tpex.org.tw/www/zh-tw/bulletin/%s?startDate=%s&endDate=%s&response=json"
TWSE_CAND = {
    "attn": ["https://www.twse.com.tw/rwd/zh/announcement/notice?querytype=1&stockNo=&selectType=&startDate=%s&endDate=%s&sortKind=STKNO&response=json",
             "https://www.twse.com.tw/rwd/zh/announcement/notice?startDate=%s&endDate=%s&response=json"],
    "disp": ["https://www.twse.com.tw/rwd/zh/announcement/punish?startDate=%s&endDate=%s&queryType=3&response=json",
             "https://www.twse.com.tw/rwd/zh/announcement/punish?startDate=%s&endDate=%s&response=json"],
}
EXTRA_DATE = ("公告日期", "公布日期", "日期")


def get(url, tries=3):
    """5xx、連線中斷、逾時重試（2026-12-21 第一次回補，櫃買有 16 次 52x／中斷，都是暫時性）；被擋不重試。"""
    for k in range(tries):
        try:
            return get_once(url)
        except D.Blocked:
            raise
        except Exception as e:
            transient = (isinstance(e, urllib.error.HTTPError) and e.code >= 500) or not isinstance(e, urllib.error.HTTPError)
            if not transient or k == tries - 1:
                raise
            time.sleep(15 * (k + 1))


def get_once(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read().decode("utf-8-sig")
    except urllib.error.HTTPError as e:
        if e.code in D.STOP_HTTP:
            raise D.Blocked("HTTP %d" % e.code)
        raise
    s = body.lstrip()
    if s.startswith("<") or "安全性考量" in s[:500]:
        raise D.Blocked("回的是網頁，不是資料")
    return json.loads(body)


def to_dicts(j):
    """官方查詢頁的兩種格式：{"tables":[{"fields","data"}]} 或 {"fields","data"} → [{欄位: 值}]。"""
    tabs = j.get("tables") if isinstance(j, dict) else None
    if not tabs and isinstance(j, dict) and "fields" in j:
        tabs = [j]
    out = []
    for t in tabs or []:
        f = [str(x).strip() for x in (t.get("fields") or [])]
        for row in t.get("data") or []:
            r = {f[i]: ("" if v is None else str(v)) for i, v in enumerate(row) if i < len(f)}
            if "證券名稱" in r:
                r["證券名稱"] = re.sub(r"\(.*?\)$", "", r["證券名稱"]).strip()   # 櫃買名稱後面帶連結
            for k in EXTRA_DATE:                                            # parse() 用「公布日期／日期」，注意表叫「公告日期」
                if r.get(k):
                    r.setdefault("日期", r[k])
                    r.setdefault("公布日期", r[k])
                    break
            out.append(r)
    return out


def months(a, b):
    y, m = map(int, a.split("-"))
    y2, m2 = map(int, b.split("-"))
    while (y, m) <= (y2, m2):
        first = dt.date(y, m, 1)
        last = (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))
        yield first, min(last, dt.date.today())
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def fetch_month(kind, market, a, b, twse_url):
    if market == "上櫃":
        url = TPEX % ("attention" if kind == "attn" else "disposal", a.strftime("%Y/%m/%d"), b.strftime("%Y/%m/%d"))
    else:
        url = twse_url % (a.strftime("%Y%m%d"), b.strftime("%Y%m%d"))
    return to_dicts(get(url)), url


def probe():
    a, b = dt.date(2021, 1, 4), dt.date(2021, 1, 29)
    for kind in ("attn", "disp"):
        for market in ("上櫃", "上市"):
            cands = [None] if market == "上櫃" else TWSE_CAND[kind]
            for c in cands:
                try:
                    rows, url = fetch_month(kind, market, a, b, c)
                    keep = [r for r in rows if r.get("證券代號")]
                    print("::notice::probe %s%s %s：%d 列（有代號 %d）；欄位 %s；前兩筆 %s" % (
                        market, kind, url[:110], len(rows), len(keep), list(rows[0].keys()) if rows else [],
                        json.dumps(keep[:2], ensure_ascii=False)[:700]))
                    parsed, bad = D.parse(kind, market, keep)
                    print("::notice::probe 解析 %s%s：%d 筆、失敗 %d；第一筆 %s" % (
                        market, kind, len(parsed), bad, json.dumps(parsed[:1], ensure_ascii=False)[:400]))
                except Exception as e:
                    print("::warning::probe %s%s 失敗：%s" % (market, kind, str(e)[:200]))
                time.sleep(3)


def main():
    if "--probe" in sys.argv:
        return probe()
    start, end = sys.argv[1], sys.argv[2]
    mk = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] in ("上市", "上櫃") else ""
    if "," in start or start == end:      # 補漏：start 可以是逗號分隔的月份清單
        mlist = [m for x in start.split(",") if x.strip() for m in months(x.strip(), x.strip())]
    else:
        mlist = list(months(start, end))
    twse = {"attn": TWSE_CAND["attn"][0], "disp": TWSE_CAND["disp"][0]}
    got = {"attn": [], "disp": []}
    bad_total, n = 0, 0
    for a, b in mlist:
        for kind in ("attn", "disp"):
            for market in ([mk] if mk else ("上市", "上櫃")):
                try:
                    rows, _ = fetch_month(kind, market, a, b, twse[kind])
                except D.Blocked as e:
                    print("::error::%s%s %s 被擋（%s），整批停止；已抓到的照樣寫入" % (market, kind, a, e))
                    return D.save(got, ["歷史回補在 %s 被擋" % a])
                except Exception as e:
                    print("::warning::%s%s %s 失敗：%s" % (market, kind, a, str(e)[:150]))
                    time.sleep(3)
                    continue
                parsed, bad = D.parse(kind, market, [r for r in rows if r.get("證券代號")])
                bad_total += bad
                got[kind] += parsed
                n += 1
                time.sleep(3)
        print("%s：注意累計 %d、處置累計 %d" % (a.strftime("%Y-%m"), len(got["attn"]), len(got["disp"])), flush=True)
    print("::notice::歷史回補 %s～%s：查詢 %d 次、注意 %d 筆、處置 %d 筆、解析失敗 %d" % (
        start, end, n, len(got["attn"]), len(got["disp"]), bad_total))
    D.save(got, [])


if __name__ == "__main__":
    main()
