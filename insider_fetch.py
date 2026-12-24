#!/usr/bin/env python3
"""內部人持股轉讓事前申報 → data/insider/transfer.csv（2026-12-24；規格_四季v2盤點 第 3 節）。

來源：官方 OpenAPI（政府資料開放授權，可公開），一天一次、兩個請求；被擋就停，不換位址。
  上市  openapi.twse.com.tw  opendata/t187ap12_L        上櫃  www.tpex.org.tw  mopsfin_t187ap12_O
官方只給最新一天 → 每天累積；同一市場同一出表日整批取代（重跑不會重複）。
欄位：date 出表日、market、code、name、role 申請人身分、method 轉讓方式、shares 預定轉讓總股數（自有＋信託保留）、
      hold 目前持有、after 轉讓後持有、start／end 有效轉讓期間（官方表上直接有，不自己加 3 天）。
不存申報人姓名（用不到）。
SELL＝會在市場上賣的方式：一般交易、盤後定價、鉅額；贈與、信託、洽特定人不算。

用法：python insider_fetch.py           抓、寫檔
      python insider_fetch.py --tpex    只抓上櫃並印出來，不寫檔（容器連不到證交所，測解析用）
"""
import csv
import os
import re
import sys
import time

import disposal_fetch as D

OUT = os.path.join("data", "insider", "transfer.csv")
COLS = ["date", "market", "code", "name", "role", "method", "shares", "hold", "after", "start", "end"]
SRC = [("上市", "https://openapi.twse.com.tw/v1/opendata/t187ap12_L"),
       ("上櫃", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap12_O")]
SELL = ("一般交易", "盤後定價", "鉅額")


def is_sell(method):
    return any(k in method for k in SELL)


def pick(r, *keys):
    """欄名兩個市場略有不同（全形、空白）；去掉空白後比對。"""
    m = {re.sub(r"\s", "", k): v for k, v in r.items()}
    for k in keys:
        if m.get(k) not in (None, ""):
            return str(m[k]).strip()
    return ""


def iso(s):
    s = re.sub(r"\D", "", str(s))
    if len(s) == 7:
        s = str(int(s[:3]) + 1911) + s[3:]
    return "%s-%s-%s" % (s[:4], s[4:6], s[6:8]) if len(s) == 8 else ""


def qty(s):
    s = re.sub(r"[^\d]", "", str(s))
    return int(s) if s else 0


def parse(j, market):
    out = []
    for r in j:
        d, c = iso(pick(r, "Date", "出表日期")), pick(r, "SecuritiesCompanyCode", "公司代號")
        if not d or not c:
            continue
        per = re.split(r"[~～]", pick(r, "有效轉讓期間"))
        both = lambda k: qty(pick(r, k + "-自有持股")) + qty(pick(r, k + "-保留運用決定權信託股數"))
        out.append(dict(date=d, market=market, code=c, name=pick(r, "CompanyName", "公司名稱"), role=pick(r, "申請人身分", "申報人身分", "身分"),
                        method=pick(r, "預定轉讓方式及股數-轉讓方式"), shares=both("預定轉讓總股數"),
                        hold=both("目前持有股數"), after=both("預定轉讓後持股"),
                        start=iso(per[0]) if per else "", end=iso(per[1]) if len(per) > 1 else ""))
    return out


def load():
    if not os.path.exists(OUT):
        return []
    with open(OUT, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main():
    only = "--tpex" in sys.argv
    old, bad = load(), 0
    for market, url in SRC:
        if only and market == "上市":
            continue
        try:
            j = D.get(url)
            new = parse(j, market) if isinstance(j, list) else []
            if j and not new:
                raise RuntimeError("有 %d 筆但一筆都解析不了，欄位可能改了：%s" % (len(j), list(j[0])[:6]))
        except Exception as e:
            bad += 1
            print("::warning::申報轉讓 %s 失敗：%s" % (market, str(e)[:150]))
            continue
        if only:
            for r in new:
                print(r)
            return
        days = {r["date"] for r in new}
        old = [r for r in old if not (r["market"] == market and r["date"] in days)] + new
        print("::notice::申報轉讓 %s %s：%d 筆，會在市場賣的 %d 筆" % (market, "、".join(sorted(days)), len(new), sum(is_sell(r["method"]) for r in new)))
        time.sleep(2)
    if bad == len(SRC):
        sys.exit(1)
    old.sort(key=lambda r: (r["date"], r["market"], r["code"], str(r["shares"])))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(old)
    print("申報轉讓累積 %d 筆" % len(old))


if __name__ == "__main__":
    main()
