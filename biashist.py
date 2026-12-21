#!/usr/bin/env python3
"""乖離點位分頁用的「舊乖離」（一次性產生，2026-12-19）→ data/biashist/<代號>.json。

為什麼要這個：天花板／地板門檻＝前 750 個交易日（不含當天）的乖離百分位（bt_floor.py 同一套定義，研究_EP86與處置股 第 2 節）。
網站 repo 的日線只從 2025-08-14 起（約 330 天），瀏覽器自己算只夠畫最後幾十天。這裡用 Actions 快取裡 2021 起的完整日線，
把 2025-08-14 以前（以及 repo 日線還算不出均線的前 60 天）的每日乖離先算好存起來；網站把它接在 repo 自己算的乖離前面，
就能每天都用滿 750 天。這些舊日子的乖離不會再變，所以只要產生一次。

乖離＝(收盤 − MA)／MA，MA20、MA60 用收盤簡單平均；**價格沒有還原除權息**（網站 K 線也沒還原；回測 bt_floor.py 用還原價，
除權息附近兩邊會有小差異，網站註明）。只輸出 data/stock 有的代號（現行清單）。
數字只有乖離（萬分之一的整數），不含價格與成交量，不是 FinMind 原始資料。

格式：data/biashist/dates.json＝所有代號聯集的交易日 [YYYYMMDD...]；
      （檔名不用底線開頭：GitHub Pages 的 Jekyll 會略過「_」開頭的檔案，2026-12-21 因此改名）
      <代號>.json＝{"i0": 第一天在 dates 的位置, "b20": [整數或 null...], "b60": [...]}，跟 dates 從 i0 起逐日對齊，
      那天沒交易（停牌、還沒上市）放 null；乖離 × 10000 四捨五入。
用法：python biashist.py <完整日線資料夾> <repo 日線資料夾> <輸出資料夾>
"""
import json
import os
import sys

FROM = 20220701          # repo 日線 2025-08-14 起，往前 750 個交易日約到 2022-07
UNTIL = 20251231         # 跟 repo 日線重疊一段：repo 前 60 天算不出 MA60，用這裡的補


def closes(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        if not line.strip() or line.startswith("#"):
            continue
        p = line.strip().split(",")
        try:
            d, c = int(p[0]), float(p[4])
        except (ValueError, IndexError):
            continue
        if c > 0:
            out[d] = c
    return out


def bias(ds, cs, n):
    res, s = [None] * len(cs), 0.0
    for i, c in enumerate(cs):
        s += c
        if i >= n:
            s -= cs[i - n]
        if i >= n - 1:
            ma = s / n
            res[i] = round((c - ma) / ma * 10000)
    return res


def main():
    full, repo, out = sys.argv[1], sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)
    codes = sorted(fn[:-4] for fn in os.listdir(repo) if fn.endswith(".txt") and not fn.startswith("_"))
    n_ok = n_short = n_missing = 0
    per, cal = {}, set()
    for code in codes:
        fp = os.path.join(full, code + ".txt")
        if not os.path.exists(fp):
            n_missing += 1
            continue
        m = closes(fp)
        for d, c in closes(os.path.join(repo, code + ".txt")).items():   # 快取之後的日子用 repo 的補上，均線才連續
            m.setdefault(d, c)
        ds = sorted(m)
        cs = [m[d] for d in ds]
        b20, b60 = bias(ds, cs, 20), bias(ds, cs, 60)
        keep = {ds[i]: (b20[i], b60[i]) for i, d in enumerate(ds) if FROM <= d <= UNTIL}
        if len(keep) < 60:
            n_short += 1
            continue
        per[code] = keep
        cal.update(keep)
    dates = sorted(cal)
    pos = {d: i for i, d in enumerate(dates)}
    with open(os.path.join(out, "dates.json"), "w", encoding="utf-8") as f:
        json.dump(dates, f, separators=(",", ":"))
    for code, keep in per.items():
        i0, i1 = pos[min(keep)], pos[max(keep)]
        b20 = [keep.get(dates[i], (None, None))[0] for i in range(i0, i1 + 1)]
        b60 = [keep.get(dates[i], (None, None))[1] for i in range(i0, i1 + 1)]
        with open(os.path.join(out, code + ".json"), "w", encoding="utf-8") as f:
            json.dump(dict(i0=i0, b20=b20, b60=b60), f, separators=(",", ":"))
        n_ok += 1
    total = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out))
    print("::notice::舊乖離：寫出 %d 檔（%.1f MB）；快取沒有 %d 檔、2022～2025 不到 60 天 %d 檔" % (
        n_ok, total / 1e6, n_missing, n_short))
    if n_ok < 1000:
        print("::error::寫出的檔數太少（%d），可能快取沒還原到完整日線" % n_ok)
        sys.exit(1)


if __name__ == "__main__":
    main()
