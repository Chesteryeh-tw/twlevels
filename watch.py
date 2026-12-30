#!/usr/bin/env python3
"""今天的「強勢＋營收創 12 個月新高」名單 → data/watch.json（2026-10-29，事先登記前瞻 A，標探索、未驗證）。

強勢＝上通斜率 ≥ 3%（上軌外開；含貼上軌強勢走）或 當天漲 ≥ 9.5%（一價到底的不算）；成交金額 ≥ 1 億。
營收旗標讀 data/rev_flags.json（每月 11 日更新）。update.yml 每天跑。
篩選條件已事先登記，2027 年 5 月判定前不能改。2026-12-29 多給三個只供顯示的欄位：oc（收盤比開盤 %）、yoy（最新月營收年增 %）、ym（哪個月）；
並把每天的名單記進 data/watch_log.csv（只有日期、代號、收盤，照登記只看筆數、中途不看報酬）。
"""
import glob
import json
import os

import indicators as I
import twse as T

LOG = os.path.join("data", "watch_log.csv")


def raw_slope(code):
    """上軌單日斜率 %（原始價，同 bt_explore；四捨五入到小數 2 位，同原本的 daily.txt）"""
    p = os.path.join("data", "stock", code + ".txt")
    c = [float(l.split(",")[4]) for l in open(p, encoding="utf-8") if l[:1].isdigit() and float(l.split(",")[4] or 0) > 0]
    if len(c) < 21:
        return None
    return round(I.pct_change(I.boll(c)[1], I.boll(c[:-1])[1]), 2)


_C5 = []


def chip5(code, day):
    """外資、投信近 5 個交易日方向 [1／0／-1, 同左]，淨買賣不到 5 日量 1% 算 0（跟明日名單同一個門檻）。只供顯示。"""
    if not _C5:
        for f in sorted(glob.glob(os.path.join("data", "chip", "*.txt")))[-5:]:
            with open(f, encoding="utf-8") as fh:
                _C5.append((os.path.basename(f)[:8], {l.split(",")[0]: l.split(",")[1:3] for l in fh.read().splitlines()[1:]}))
    if len(_C5) < 5 or _C5[-1][0] != day:
        return None
    with open(os.path.join("data", "stock", code + ".txt"), encoding="utf-8") as fh:
        vol = {l.split(",")[0]: float(l.split(",")[5] or 0) for l in fh if l[:1].isdigit()}
    v = sum(vol.get(d, 0) for d, _ in _C5)
    out = []
    for k in (0, 1):
        x = sum(float((t.get(code) or ["", ""])[k] or 0) for _, t in _C5)
        out.append(0 if not v or abs(x) < .01 * v else 1 if x > 0 else -1)
    return out


def last_two(code):
    p = os.path.join("data", "stock", code + ".txt")
    if not os.path.exists(p):
        return None
    rows = [l.strip().split(",") for l in open(p, encoding="utf-8") if l[:1].isdigit()]
    return rows[-2:] if len(rows) >= 2 else None


def main():
    if not os.path.exists("data/rev_flags.json"):
        print("::warning title=名單::沒有 data/rev_flags.json，跳過")
        return
    rf = json.load(open("data/rev_flags.json", encoding="utf-8"))
    nh = set(rf.get("new_high", []))
    lines = open(os.path.join("data", "daily.txt"), encoding="utf-8").read().splitlines()
    head = lines[0].split("|")
    day = head[1]
    cols = head[-1].split(",")
    names = {}
    if os.path.exists(T.MARKET):
        for l in open(T.MARKET, encoding="utf-8").read().splitlines()[1:]:
            p = l.split(",")
            if len(p) > 1:
                names[p[0]] = p[1]
    try:                                          # 官方月營收彙總表的年增率（events_build.py 每天讀）
        rev = json.load(open("data/events/state.json", encoding="utf-8")).get("rev", {})
    except (OSError, ValueError):
        rev = {}
    out = []
    for l in lines[1:]:
        p = l.split(",")
        code = p[0]
        if code not in nh:
            continue
        r = last_two(code)
        if not r or r[-1][0] != day:
            continue
        (d0, o0, h0, l0, c0, v0, w0), (d1, o1, h1, l1, c1, v1, w1) = [x[:7] for x in r]
        c0, c1, h1, l1 = float(c0), float(c1), float(h1), float(l1)
        val = float(w1 or 0) / 1e4          # 萬元 → 億
        if val < 1 or c0 <= 0:
            continue
        chg = (c1 / c0 - 1) * 100
        su = raw_slope(code)                      # 登記的定義用原始價；daily.txt 12-29 起改成還原價，所以自己算
        why = []
        if su is not None and su >= 3:
            why.append("上軌外開")
        if chg >= 9.5 and h1 > l1:
            why.append("漲 ≥ 9.5%")
        if why:
            m = rev.get(code) or {}
            c5 = chip5(code, day)
            ym = max(m) if m else None
            out.append({"code": code, "name": names.get(code, ""), "close": c1, "chg": round(chg, 2),
                        "val": round(val, 1), "why": why, "oc": round((c1 / float(o1) - 1) * 100, 2) if float(o1 or 0) else None,
                        "go": round((float(o1) / c0 - 1) * 100, 2) if float(o1 or 0) else None,
                        "m": c5, "ym": ym, "yoy": m[ym][1] if ym else None})
    out.sort(key=lambda x: -x["chg"])
    with open(os.path.join("data", "watch.json"), "w", encoding="utf-8") as fh:
        json.dump({"date": day, "rev_usable_from": rf.get("usable_from"), "list": out}, fh,
                  ensure_ascii=False, separators=(",", ":"))
    old = []
    if os.path.exists(LOG):
        old = [l for l in open(LOG, encoding="utf-8").read().splitlines()[1:] if l and not l.startswith(day)]
    old += ["%s,%s,%s" % (day, x["code"], x["close"]) for x in out]
    with open(LOG, "w", encoding="utf-8") as fh:
        fh.write("date,code,close\n" + "\n".join(sorted(old)) + "\n")
    print("::notice title=強勢＋營收創新高::%s 共 %d 檔" % (day, len(out)))


if __name__ == "__main__":
    main()
