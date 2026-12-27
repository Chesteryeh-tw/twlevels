#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
外資及陸資持股比率（上市＋上櫃）。

來源：上市＝證交所 MI_QFIIS（外資及陸資投資持股統計）；上櫃＝櫃買「僑外資及陸資持股比例排行表」（12-27 加，可指定日期，實測 2021 起都有）。每日盤後公布
產出：data/qfii/<日期>.txt（上市）、data/qfii/<日期>_otc.txt（上櫃）
      code,ratio,held
      ratio = 全體外資及陸資持股比率（%）
      held  = 全體外資及陸資持有股數 ÷ 1000（張，取整）

這是外資的「庫存」（官方持股），不是每日買賣超的累加。
跟集保的「大戶」不同：這是所有外資合計占發行股數；大戶是單一股東持股 1,000 張以上的合計，不分外資或本國。

用法：
  python qfii.py        抓 data/meta.json 記錄的最新交易日（已存在就略過）
  python qfii.py 20     往回補最近 20 個交易日（依 data/days.json）
"""
import os, sys, time, json

import twse as T

DIR = os.path.join(T.DATA, "qfii")


def parse(j):
    """MI_QFIIS 的 JSON → [(代號, 比率, 張)]。"""
    out = []
    if not j or j.get("stat") != "OK":
        return out
    f = [T.clean(x) for x in j.get("fields", [])]
    iC = T.idx(f, "證券代號")
    iR = T.idx(f, "全體外資及陸資持股比率")
    iH = T.idx(f, "全體外資及陸資持有股數")
    if min(iC, iR, iH) < 0:
        return out
    for r in j.get("data", []):
        code = T.clean(r[iC])
        if len(code) != 4:
            continue
        ratio, held = T.pn(r[iR]), T.pn(r[iH])
        if ratio is None:
            continue
        out.append((code, ratio, None if held is None else round(held / 1000)))
    return out


def fetch_day(d):
    url = ("https://www.twse.com.tw/fund/MI_QFIIS"
           "?response=json&date=%s&selectType=ALLBUT0999" % d)
    return parse(T.get_json(url))


def parse_otc(j, d):
    """櫃買 insti/qfii 的 JSON → [(代號, 比率, 張)]；日期對不上就當沒有。"""
    t = (j or {}).get("tables") or [{}]
    t = t[0]
    if t.get("date") != "%d/%s/%s" % (int(d[:4]) - 1911, d[4:6], d[6:]):
        return []
    f = [T.clean(x) for x in t.get("fields", [])]
    iC, iR, iH = T.idx(f, "代號"), T.idx(f, "僑外資及陸資持股比率"), T.idx(f, "僑外資及陸資持有股數")
    if min(iC, iR, iH) < 0:
        return []
    out = []
    for r in t.get("data", []):
        code = T.clean(r[iC])
        ratio, held = T.pn(str(r[iR]).replace("%", "")), T.pn(r[iH])
        if len(code) == 4 and ratio is not None:
            out.append((code, ratio, None if held is None else round(held / 1000)))
    return out


def fetch_day_otc(d):
    return parse_otc(T.get_json("https://www.tpex.org.tw/www/zh-tw/insti/qfii?date=%s%%2F%s%%2F%s&response=json" % (d[:4], d[4:6], d[6:])), d)


def save(d, rows, tail=""):
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, d + tail + ".txt"), "w", encoding="utf-8") as fh:
        fh.write("code,ratio,held\n")
        for c, r, h in rows:
            fh.write("%s,%s,%s\n" % (c, T.fmt(r), "" if h is None else h))


def trading_days():
    try:
        with open(T.DAYS, encoding="utf-8") as fh:
            days = json.load(fh)
        return sorted(k for k, v in days.items() if isinstance(v, list))
    except Exception:
        return []


def main(n=1, otc_only=False):
    if n == 1:
        try:
            with open(T.META, encoding="utf-8") as fh:
                todo = [json.load(fh)["date"]]
        except Exception:
            print("讀不到 meta.json，先跑 fetch.py"); return
    else:
        todo = trading_days()[-n:]
    done = 0
    for d in todo:
        for tail, get, name in (("", fetch_day, "上市"), ("_otc", fetch_day_otc, "上櫃")):
            if (otc_only and not tail) or os.path.exists(os.path.join(DIR, d + tail + ".txt")):
                continue
            rows = get(d)
            if len(rows) < 500:          # 太少代表還沒公布或抓失敗，不寫半套檔
                print("  %s %s：只有 %d 檔，略過（可能還沒公布）" % (d, name, len(rows)))
            else:
                save(d, rows, tail); done += 1
                print("  %s %s：%d 檔" % (d, name, len(rows)))
            time.sleep(1.5)
    print("qfii：新增 %d 個檔" % done)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 1, "otc" in sys.argv)      # 第二個參數 otc＝只補上櫃（容器連不到證交所時用）
