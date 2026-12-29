#!/usr/bin/env python3
"""把「一天一檔」的籌碼資料轉成「一檔股票一個檔」，給籌碼看板用。

輸入：data/chip/<日期>.txt  （code,fgn,inv,dlrSelf,dlrHedge,mgn,mgnPrev,shrt,shrtPrev,shrtPay）
      data/tdcc/<日期>.txt  （code,big,small,holders,p1～p15）  每週一期
      data/qfii/<日期>.txt  （code,ratio,held）         外資持股（上市；<日期>_otc.txt 是上櫃）
      data/invhist/<年>.csv.gz （投信更早的買賣超，invhist.py）、data/shares.txt（股數）
輸出：data/chipstock/<代號>.txt
      # trust date,pct,held（投信持股估計：買賣超從 since 那天累加；排在 chip 前面，舊版網頁才不會誤讀）
      ...
      # chip date,fgn,inv,dlrSelf,dlrHedge,mgn,shrt,shrtPay（融券現券償還，12-24 加）
      ...
      # tdcc date,big,small,holders,p1-p15（15 個持股分級的 %）
      ...
      # qfii date,ratio,held
單位：法人買賣超為「張」（可能有小數，原樣保留）；融資、融券餘額為張；集保為 %、人。
空值保留空白（= 未知），不補 0。
"""
import os, sys, glob

def main(data_dir, codes=None):
    chip = {}   # code -> list[(date, row)]
    for f in sorted(glob.glob(os.path.join(data_dir, "chip", "*.txt"))):
        d = os.path.basename(f)[:8]
        with open(f, encoding="utf-8") as fh:
            head = fh.readline().strip().split(",")
            ix = {k: i for i, k in enumerate(head)}
            for line in fh:
                p = line.rstrip("\n").split(",")
                c = p[0]
                if codes and c not in codes:
                    continue
                g = lambda k: p[ix[k]] if k in ix and ix[k] < len(p) else ""
                chip.setdefault(c, []).append(
                    (d, [g("fgn"), g("inv"), g("dlrSelf"), g("dlrHedge"), g("mgn"), g("shrt"), g("shrtPay")]))
    tdcc = {}
    for f in sorted(glob.glob(os.path.join(data_dir, "tdcc", "*.txt"))):
        d = os.path.basename(f)[:8]
        with open(f, encoding="utf-8") as fh:
            fh.readline()
            for line in fh:
                p = line.rstrip("\n").split(",")
                if codes and p[0] not in codes:
                    continue
                tdcc.setdefault(p[0], []).append((d, p[1:19]))
    qfii = {}
    for f in sorted(glob.glob(os.path.join(data_dir, "qfii", "*.txt"))):
        d = os.path.basename(f)[:8]
        with open(f, encoding="utf-8") as fh:
            fh.readline()
            for line in fh:
                p = line.rstrip("\n").split(",")
                if codes and p[0] not in codes:
                    continue
                qfii.setdefault(p[0], []).append((d, p[1:3]))
    trust = {}
    try:
        import invhist
        shares = {}
        with open(os.path.join(data_dir, "shares.txt"), encoding="utf-8") as fh:
            for line in fh:
                p = line.strip().split(",")
                if len(p) >= 2 and p[1].isdigit() and int(p[1]):
                    shares[p[0]] = int(p[1])
        if glob.glob(os.path.join(data_dir, "invhist", "*.gz")):
            H, since = invhist.holds({c: [(d, float(r[1] or 0)) for d, r in v] for c, v in chip.items() if c in shares}, codes)
            F = invhist.factors()

            def later(c, d):                  # 分割、大比例配股之前的張數，換成現在的股數再除
                k = 1.0
                for e, x in F.get(c, ()):
                    if e > d:
                        k *= x
                return k
            trust = {c: [(d, "%.2f" % (h * later(c, d) / shares[c] * 100), "%d" % round(h)) for d, h in v] for c, v in H.items() if any(h for _, h in v)}
            print("投信持股估計：%d 檔，從 %s 開始累加" % (len(trust), since))
    except Exception as e:                    # 估計值失敗不影響其他籌碼
        print("::warning::投信持股估計失敗：%s" % e)
    out = os.path.join(data_dir, "chipstock")
    os.makedirs(out, exist_ok=True)
    n = 0
    for c in sorted(set(chip) | set(tdcc) | set(qfii)):
        with open(os.path.join(out, c + ".txt"), "w", encoding="utf-8") as fh:
            if c in trust:
                fh.write("# trust date,pct,held since %s\n" % since)
                for r in trust[c]:
                    fh.write(",".join(r) + "\n")
            fh.write("# chip date,fgn,inv,dlrSelf,dlrHedge,mgn,shrt,shrtPay\n")
            for d, r in chip.get(c, []):
                fh.write(d + "," + ",".join(r) + "\n")
            fh.write("# tdcc date,big,small,holders,p1-p15\n")
            for d, r in tdcc.get(c, []):
                fh.write(d + "," + ",".join(r) + "\n")
            if c in qfii:
                fh.write("# qfii date,ratio,held\n")
                for d, r in qfii[c]:
                    fh.write(d + "," + ",".join(r) + "\n")
        n += 1
    print("chipstock: 寫出 %d 檔" % n)

def market_codes(data_dir):
    """只做網站上有的股票（data/market.txt），權證、債券等不做。"""
    with open(os.path.join(data_dir, "market.txt"), encoding="utf-8") as fh:
        fh.readline()
        return {l.split(",", 1)[0] for l in fh if l.strip()}

if __name__ == "__main__":
    main(sys.argv[1], set(sys.argv[2:]) or market_codes(sys.argv[1]))
