#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日更新要不要跑（2026-12-30）。GitHub 的排程常晚 6～10 小時才啟動，所以 update.yml 一天排很多次，先用這支看缺不缺資料，不缺就直接結束。

要跑的情況（目標日＝最近一個已經過了 16:05 的交易日，台北時間）：
  1. 行情檔還不是目標日
  2. 三大法人不齊（有外資數字的檔數不到前一天的七成）
  3. 過了當天 21:35（融資融券公布）而融資還是空的
寫進 GITHUB_OUTPUT：go=yes／no。"""
import datetime as dt
import glob
import json
import os

TPE = dt.timezone(dt.timedelta(hours=8))


def off_days():
    try:
        c = json.load(open(os.path.join("data", "market_calendar.json"), encoding="utf-8"))
        return set(c.get("holidays", [])) | set(c.get("closures", []))
    except (OSError, ValueError):
        return set()


def target(now, off):
    d = now.date() if (now.hour, now.minute) >= (16, 5) else now.date() - dt.timedelta(days=1)
    while d.weekday() > 4 or d.strftime("%Y%m%d") in off:
        d -= dt.timedelta(days=1)
    return d


def count(path):
    """(有外資數字的檔數, 有融資數字的檔數)"""
    try:
        L = open(path, encoding="utf-8").read().splitlines()
    except OSError:
        return 0, 0
    H = L[0].split(",")
    a, b = H.index("fgn"), H.index("mgn")
    R = [l.split(",") for l in L[1:]]
    ok = lambda r, k: len(r) > k and r[k] not in ("", "0")
    return sum(ok(r, a) for r in R), sum(ok(r, b) for r in R)


def decide(now, off, have, chip):
    """chip(日期) → count()；純函式，方便測試"""
    t = target(now, off)
    day = t.strftime("%Y%m%d")
    if have < day:
        return True, "行情只到 %s，缺 %s" % (have, day)
    f, m = chip(day)
    q = t - dt.timedelta(days=1)
    while q.weekday() > 4 or q.strftime("%Y%m%d") in off:
        q -= dt.timedelta(days=1)
    pf, pm = chip(q.strftime("%Y%m%d"))
    if f < max(500, pf * .7):
        return True, "%s 三大法人不齊（%d 檔，前一天 %d 檔）" % (day, f, pf)
    if now >= dt.datetime.combine(t, dt.time(21, 35), TPE) and m < max(500, pm * .7):
        return True, "%s 融資融券還沒補（%d 檔）" % (day, m)
    return False, "%s 的資料已經齊了，或融資融券還沒到公布時間" % day


def main():
    head = open(os.path.join("data", "market.txt"), encoding="utf-8").readline().split("|")
    go, why = decide(dt.datetime.now(TPE), off_days(), head[1], lambda d: count(os.path.join("data", "chip", d + ".txt")))
    if os.environ.get("FORCE") == "1":
        go, why = True, "手動執行"
    print("::notice title=每日更新::%s：%s" % ("要跑" if go else "跳過", why))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write("go=%s\n" % ("yes" if go else "no"))


if __name__ == "__main__":
    main()
