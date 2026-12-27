#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
集保股權分散表：大戶持股比率、散戶持股比率、集保戶數。每週更新一次。

產出
  data/tdcc/<YYYYMMDD>.txt   一期一個檔：code,big,small,holders,p1～p15
                             p1～p15＝官方 15 個持股分級各占集保庫存的 %（12-27 加，網站可以自己選大戶、散戶的張數門檻）

定義（照權證小哥 12 大籌碼分析）
  大戶 = 持股 1,000 張以上          → 分級 15（1,000,001 股以上）
  散戶 = 持股 100 張以下            → 分級 1~9（1 ~ 100,000 股）
  集保戶數 = 分級 17（合計）的人數

來源 https://opendata.tdcc.com.tw/getOD.ashx?id=1-5
     原始欄位：資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%
     這支 API 只給「最新一期」，所以要每週跑、自己累積歷史。
漏週  最近幾期如果中間空超過 10 天，會到 GitHub 上的集保開放資料備份找那一週補回來（fill_gaps），平常不會用到。

舊週回補（2026-12-27）：20251219～20260911 不是當週自己抓的，是用 GitHub 上集保開放資料的備份補的
（ZCWUB/00631l-holders、wirelessr/tdcc-opendata-archive；資料來源：臺灣集中保管結算所，政府資料開放授權條款第 1 版）。
兩份備份互相比對、以及跟本站自己抓的 15 週比對，都沒有不同。更早的 20251205、20251212 檔數不完整，沒放。
"""

import datetime
import os
import urllib.request

import twse as T

URL = "https://opendata.tdcc.com.tw/getOD.ashx?id=1-5"
TDCC_DIR = os.path.join(T.DATA, "tdcc")

BIG_TIERS = {"15"}                                   # 千張以上
SMALL_TIERS = {str(i) for i in range(1, 10)}         # 百張以下
TOTAL_TIER = "17"

HEAD = "code,big,small,holders," + ",".join("p%d" % i for i in range(1, 16))
BACKUP = "https://raw.githubusercontent.com/wirelessr/tdcc-opendata-archive/main/snapshots/%s/%s-%s-%s.csv"


def fetch_text(url=URL, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": T.UA,
                "Accept": "text/csv, text/plain, */*",
            })
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read().decode("utf-8-sig", "replace")
        except Exception as e:
            if i == tries - 1:
                print("  集保取得失敗：%s" % e)
    return None


def parse(text):
    """回傳 (資料日期, {code: {big, small, holders}})。"""
    if not text:
        return None, {}
    lines = text.strip().split("\n")
    if len(lines) < 2:
        return None, {}

    date = None
    agg = {}
    for line in lines[1:]:
        p = line.strip().split(",")
        if len(p) < 6:
            continue
        d, code, tier = p[0].strip(), p[1].strip(), p[2].strip()
        people, ratio = T.pn(p[3]), T.pn(p[5])
        if not code:
            continue
        if date is None and len(d) == 8:
            date = d
        a = agg.setdefault(code, {"big": None, "small": 0.0, "holders": None, "lv": [None] * 15})
        if ratio is not None and tier.isdigit() and 1 <= int(tier) <= 15:
            a["lv"][int(tier) - 1] = ratio
        if tier in BIG_TIERS and ratio is not None:
            a["big"] = (a["big"] or 0.0) + ratio
        elif tier in SMALL_TIERS and ratio is not None:
            a["small"] += ratio
        elif tier == TOTAL_TIER and people is not None:
            a["holders"] = people

    # 已下市或當期沒有庫存的代號，三個欄位都會是 0/None，留著只是雜訊
    out = {}
    for code, a in agg.items():
        if not a["big"] and not a["small"] and not a["holders"]:
            continue
        out[code] = {"big": a["big"], "small": a["small"],
                     "holders": a["holders"], "lv": a["lv"]}
    return date, out


def write(date, rows):
    os.makedirs(TDCC_DIR, exist_ok=True)
    path = os.path.join(TDCC_DIR, date + ".txt")
    lines = [HEAD]
    for code in sorted(rows):
        r = rows[code]
        lines.append("%s,%s,%s,%s,%s" % (
            code,
            "" if r["big"] is None else "%.2f" % r["big"],
            "" if r["small"] is None else "%.2f" % r["small"],
            T.fmt(r["holders"]),
            ",".join("" if v is None else "%g" % v for v in r["lv"]),
        ))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


def fill_gaps(today=None, get=fetch_text):
    """最近 8 期（含到今天為止）中間空超過 10 天，就去備份找那一週。日期、檔數不對就不寫。"""
    ds = sorted(fn[:8] for fn in os.listdir(TDCC_DIR) if fn.endswith(".txt"))[-8:]
    P = lambda s: datetime.datetime.strptime(s, "%Y%m%d").date()
    pts = [P(d) for d in ds] + [(today or datetime.date.today()) + datetime.timedelta(days=3)]
    n = 0
    for a, b in zip(pts, pts[1:]):
        if (b - a).days <= 10:
            continue
        for k in range(4, (b - a).days - 3):
            d = a + datetime.timedelta(days=k)
            if d.weekday() > 4 or d.weekday() < 2:       # 資料日是每週最後一個交易日，只試週三～週五
                continue
            s = d.strftime("%Y%m%d")
            date, rows = parse(get(BACKUP % (s[:4], s[:4], s[4:6], s[6:]), 1))
            if date == s and len(rows) > 2000 and "2330" in rows:
                write(s, rows); n += 1
                print("  漏掉的 %s 已從備份補回：%d 檔" % (s, len(rows)))
    return n


def main():
    latest()
    if os.path.isdir(TDCC_DIR):
        fill_gaps()


def latest():
    print("抓集保股權分散表 ...")
    date, rows = parse(fetch_text())
    if not date or not rows:
        print("沒有拿到資料，這次跳過（下次排程會再試）。")
        return
    path = os.path.join(TDCC_DIR, date + ".txt")
    if os.path.exists(path):
        print("  %s 這一期已經有了，不重寫。" % date)
        return
    write(date, rows)
    n_big = sum(1 for r in rows.values() if r["big"] is not None)
    print("  已寫入 %s：%d 檔（其中 %d 檔有千張大戶）" % (path, len(rows), n_big))

    kept = sorted(fn for fn in os.listdir(TDCC_DIR) if fn.endswith(".txt"))
    print("  已累積 %d 期（%s ~ %s）" % (len(kept), kept[0][:-4], kept[-1][:-4]))


if __name__ == "__main__":
    main()
