#!/usr/bin/env python3
"""明日名單·精選：把各看板的判斷合起來，挑出做多、做空的標的（2026-12-28，使用者要求）→ data/picks.json、data/picks_log.csv。

母體跟 daylist.py 一樣（成交 ≥ 1 億、≥ 1,000 張、帶寬 ≥ 5%、不是一價到底、下一個交易日不在處置）。
每檔先由三個看板各判一次：1＝偏多、-1＝偏空、0＝中性
  四季（走到哪個階段）：盛夏 1；秋、冬、入秋警訊、空頭排列、跌破月線第 3 天 -1；其他 0（春、立夏不算偏多：春還沒動、立夏隔天追是反指標）；
    春（打底）又同時空頭排列＝互相矛盾，算 0（12-29）
  籌碼（誰在買賣）：外資 5 日、投信 5 日（淨買賣 ÷ 5 日量，≥ 1% 才算）、大戶（1,000 張以上近 4 週變動 ≥ 0.3 點，而且散戶反方向）
        同方向減反方向 ≥ 2 項才算 1 或 -1。網頁有匯入分點時再加「主力 5 日」一項重算；主力跟外資或投信同方向時多半是同一筆單，不另外加票（12-29）
  乖離點位與關鍵價位（還有多少空間）：做多＝到最近壓力 ÷ 跌破最近支撐 ≥ 1.5；上方沒有壓力時看天花板，也沒有就算有空間；做空反過來
        停損距離 > 10% 不算（賠太多）；不到 1% 用 1% 算（太近，隨便一震就碰到）
踩雷就剔除
  做多：營收年減或沒有營收、剛帶量開布林而且營收沒創新高（隔天追是反指標）、入秋警訊、跌破月線第 3 天
  做空：營收創 12 個月新高、年增連 3 月 > 20%、上軌斜率 > 3%、券資比 ≥ 20%、接下來 3 個交易日內除權息（12-30）
分級  精選＝三個看板同方向；候補＝兩個同方向、另一個中性。做空時近 20 天平均振幅 < 2.5% 的（12-30 由 2% 調高：近一年這種股票放空抱 5 天扣成本平均 −0.6%，比其他空頭股更差）（扣掉成本沒什麼空間）最多列候補（12-29）。
      貼上軌＋營收年增（唯一健檢通過的進場）沒湊滿也放進候補，標「回測有賺」。
三線點位不投票，這裡只算好三個價位。12-28 檢查 313 天：做多「開在交界之上」並沒有比較好（隔天開盤到收盤 −0.61%，
      開在交界之下 −0.28%），所以做多改成「隔天收盤前確認收紅才買」；做空仍參考交界（−0.26% 對 −0.48%，差別也不大）
      （算法與取整跟首頁 index.html 的 calc、roundTick 一樣，2026-12-28 使用者要求：以「三線點位」為準）。
門檻照講義或看板既有的定義，沒有用資料挑過；**整套組合沒有回測**，所以每天記進 picks_log.csv 往後追蹤（用公開資料的版本，不含主力）。
"""
import csv
import glob
import json
import os

import daylist as Y
import monitor as M

D = "data"
LOG = os.path.join(D, "picks_log.csv")
P95, WIN, MINH, MINSIDE = 95, 750, 250, 30
SLOW = 2.5                       # 做空：近 20 天平均振幅（%）低於這個算波動太小
COST = {"1": .235, "L": .386, "S": .466}          # 當沖；留倉做多；留倉做空多算融券手續費約 0.08%


def round_tick(x):
    """湊到最近的一檔，剛好在中間就往下（同 index.html roundTick；用整數算，避免小數誤差）"""
    t = 1 if x < 10 else 5 if x < 50 else 10 if x < 100 else 50 if x < 500 else 100 if x < 1000 else 500
    n = x * 100 / t
    f = int(n + 1e-7)
    return round((f + (n - f > .5 + 1e-7)) * t / 100, 2)


def prcl(a, p):
    x = (len(a) - 1) * p / 100
    lo = int(x)
    hi = min(lo + 1, len(a) - 1)
    return a[lo] + (a[hi] - a[lo]) * (x - lo)


def ceil_floor(code, R, cal):
    """天花板、地板（乖離點位頁的月線 P95，同一套算法）；歷史不夠回傳 (None, None)。"""
    b = {}
    try:
        h = Y.rd("biashist", code + ".json")
        for k, x in enumerate(h["b20"]):
            if x is not None:
                b[str(cal[h.get("i0", 0) + k])] = x / 10000
    except (OSError, KeyError, IndexError):
        pass
    C = [r[4] for r in R]
    ma = M.sma(C, 20)
    for r, m in zip(R, ma):
        if m:
            b[r[0]] = r[4] / m - 1
    w = [b[d] for d in sorted(b)][:-1][-WIN:]
    P, N = sorted(x for x in w if x > 0), sorted(-x for x in w if x < 0)
    if len(w) < MINH or len(P) < MINSIDE or len(N) < MINSIDE or not ma[-1]:
        return None, None
    a, b = prcl(P, P95), prcl(N, P95)
    return ma[-1] * (1 + a) if a < .6 else None, ma[-1] * (1 - b) if b < .4 else None      # 太離譜＝面額變更、減資造成的假乖離，不用


def space(p, zones, ceil, flr):
    """回傳 (方向, 上方目標, 做多停損, 下方目標, 做空停損)；價區定義同籌碼看板「空間 ÷ 風險」。"""
    R = sorted((z for z in zones if z[3] == "R"), key=lambda z: z[0])
    S = sorted((z for z in zones if z[3] == "S"), key=lambda z: -z[1])
    rl, rh = (R[0][0], R[0][1]) if R else (None, None)
    sl, sh = (S[0][0], S[0][1]) if S else (None, None)
    inside = rl is not None and rl <= p                              # 正在壓力區裡：做多沒有空間
    up = p if inside else rl if rl is not None else ceil if ceil and ceil > p else None
    dn = sh if sh is not None else flr if flr and flr < p else None
    v = 0
    if sl is not None and (p - sl) / p <= .10 and not inside and (up is None or (up - p) >= 1.5 * max(p - sl, .01 * p)):
        v = 1
    if rh is not None and (rh - p) / p <= .10 and (dn is None or (p - dn) >= 1.5 * max(rh - p, .01 * p)):
        v = -1
    return v, None if inside else up, sl, dn, rh


def chip_vote(m):
    s = sum(m)
    return 1 if s >= 2 else -1 if s <= -2 else 0


def tier(v, side, veto, key, slow=False):
    """2＝精選、1＝候補、0＝不列"""
    if veto:
        return 0
    k = [x * side for x in v]
    if k == [1, 1, 1]:
        return 1 if slow else 2
    return 1 if (sum(k) == 2 and min(k) == 0) or key else 0


def evaluate(day, iso, nxt):
    _, daily = Y.table(os.path.join(D, "daily.txt"))
    chead, chips = Y.table(os.path.join(D, "chips.txt"))
    if chead.split("|")[1] != day:
        print("::warning title=明日名單精選::法人資料還不是 %s，跳過" % day)
        return None
    mon, ev, kl, rf = Y.rd("monitor.json"), Y.rd("events", "events.json"), Y.rd("keylevels.json")["kl"], Y.rd("rev_flags.json")
    dl = {x["c"]: x for x in Y.rd("daylist.json")["list"]}
    nh, y3, yp, yn = (set(rf.get(k, [])) for k in ("new_high", "yoy3", "yoy_pos", "yoy_neg"))
    ind = {g[0]: g[4] for g in mon["inds"]}                          # 族群站上月線 %
    cal = Y.rd("biashist", "dates.json")
    files = sorted(glob.glob(os.path.join(D, "chip", "*.txt")))[-5:]
    c5 = [Y.table(f)[1] for f in files]
    d5 = [os.path.basename(f)[:8] for f in files]
    tf = sorted(glob.glob(os.path.join(D, "tdcc", "*.txt")))
    t0, t4 = (Y.table(tf[-1])[1], Y.table(tf[-5])[1]) if len(tf) >= 5 else ({}, {})
    out = []
    fac = M.factors_today(day)
    nx3 = Y.next_day(Y.next_day(nxt))                    # 接下來 3 個交易日；做空可能抱幾天，不只看明天
    for code, d in daily.items():
        r = mon["rows"].get(code)
        if len(code) != 4 or code.startswith("00") or not r:
            continue
        R = M.adj_rows(M.load_rows(os.path.join(D, "stock", code + ".txt")), fac.get(code))       # 還原權息（12-29；不然面額變更、除權息會算出假的天花板）
        if len(R) < 61 or R[-1][0] != day:
            continue
        o, h, l, c, v = R[-1][1:6]
        with open(os.path.join(D, "stock", code + ".txt"), encoding="utf-8") as f:
            val = float(f.read().rstrip().rsplit("\n", 1)[-1].split(",")[6] or 0) / 1e4
        g = lambda k: Y.num(d[k])
        bw, su, s20, pos, by, vr = g("bbW"), g("slopeUp"), g("slope20"), g("bbPos"), g("biasY"), g("vr20")
        if val < 1 or v < 1000 or bw is None or bw < 5 or None in (su, s20, pos) or h == l:
            continue
        if any(a <= nxt <= b for a, b, _ in ev["band"].get(code, [])):
            continue
        sea, fl = r[10], r[11]
        bad = [x for x in fl if x in ("fallwarn", "fw60", "exit3")]
        s = 1 if "summer" in sea and not bad else -1 if set(sea) & {"autumn", "winter"} or bad or ("bear" in fl and "spring" not in sea) else 0
        # 籌碼
        vol = {x[0]: x[5] for x in R[-8:]}
        v5 = sum(vol.get(x, 0) for x in d5)
        net = lambda k: sum(Y.num(t.get(code, {}).get(k)) or 0 for t in c5)
        f5, t5 = net("fgn"), net("inv")
        mk = lambda x: 0 if not v5 or abs(x) < .01 * v5 else 1 if x > 0 else -1
        td = lambda k: (lambda a, b: None if a is None or b is None else a - b)(Y.num(t0.get(code, {}).get(k)), Y.num(t4.get(code, {}).get(k)))
        bg, sm = td("big"), td("small")
        mb = 0 if bg is None or abs(bg) < .3 or bg * (sm or 0) >= 0 else 1 if bg > 0 else -1
        m3 = [mk(f5), mk(t5), mb]
        ce, fo = ceil_floor(code, R, cal)
        z, up, sl, dn, rh = space(c, kl.get(code, []), ce, fo)
        vote = [s, chip_vote(m3), z]
        k = chips.get(code, {})
        x = dl.get(code, {"S": [], "L": [], "W": []})
        exd = any(nxt <= q[0] <= nx3 and q[1] == "exd" for q in ev["ev"].get(code, []))
        W = x["W"]
        VL = [n for n, t in (("yn", code in yn or code not in yp), ("open", "open" in W and code not in nh),
                             ("fall", bool(set(bad) - {"exit3"})), ("exit3", "exit3" in bad)) if t]
        VS = [n for n, t in (("nh", code in nh), ("y3", code in y3), ("up3", su > 3), ("sq", (Y.num(k.get("sr")) or 0) >= 20), ("exd", exd)) if t]
        a20 = sum((q[2] - q[3]) / p0[4] for p0, q in zip(R[-21:-1], R[-20:])) / 20 * 100      # 近 20 天平均振幅 %
        slow, blk = a20 < SLOW, c < o and (c / R[-2][4] - 1) * 100 <= -3      # blk 只影響排序和「藏起來」，不剔除（近一年試過剔除沒有比較好）
        key = pos >= 8 and su >= 3 and code in yp
        tl, ts = tier(vote, 1, VL, key), tier(vote, -1, VS, False, slow)
        A = h - l
        rnd = lambda q, n=2: None if q is None else round(q, n)
        out.append(dict(c=code, n=r[0], i=r[13], p=c, g=rnd((c / R[-2][4] - 1) * 100), b=rnd(val, 1), v=int(v), v5=int(v5),
                        vote=vote, m=m3, f5=int(f5), t5=int(t5), bg=rnd(bg), sm=rnd(sm), sea=sea, fl=fl, s20=s20, su=su, pos=pos, by=by,
                        up=rnd(up), inr=bool(up is None and rh is not None), sl=sl, dn=rnd(dn), rh=rh, ce=rnd(ce), fo=rnd(fo), ind=ind.get(r[13]),
                        rev=2 if code in nh else 1 if code in y3 else 0, key=key, VL=VL, VS=VS, W=W, a20=rnd(a20, 1), slow=slow, blk=blk, vr=vr, S=[q for q in x["S"] if q != "red"], L=x["L"],
                        ln=[round_tick(c - .75 * A), round_tick((h + l + 2 * c) / 4), round_tick(c + .75 * A)], ma=g("ma20"), g5=rnd((c / R[-6][4] - 1) * 100, 1), sr=rnd(Y.num(k.get("sr")), 1),
                        d1=[int(Y.num(c5[-1].get(code, {}).get(q)) or 0) for q in ("fgn", "inv")], T=[tl, ts]))
    out.sort(key=lambda q: -q["b"])
    return out


def ceil_log(day, L):
    """天花板＋爆量的前瞻登記（preregistration/天花板爆量_前瞻登記_20261230.md）：只記日期、代號、收盤，中途只看筆數"""
    p, old = os.path.join(D, "ceil_log.csv"), []
    if day < "20261231":                # 登記的起始日
        return
    if os.path.exists(p):
        old = [l for l in open(p, encoding="utf-8").read().splitlines()[1:] if l and not l.startswith(day)]
    old += ["%s,%s,%s" % (day, x["c"], x["p"]) for x in L if x["ce"] and x["p"] > x["ce"] and (x["vr"] or 0) > 2]
    with open(p, "w", encoding="utf-8") as f:
        f.write("date,code,close\n" + "\n".join(sorted(old)) + "\n")


def read_log():
    if not os.path.exists(LOG):
        return []
    with open(LOG, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def track(log):
    """入選隔天開盤進：當天收盤、第 5、第 10 個交易日收盤；減同一段全市場等權平均。做空的正負號已反過來。win、r 已扣成本（COST），ex 沒扣。
    做多另有 c5、c10＝隔天收紅才在收盤買，抱到同一天。"""
    px = {}
    for path in glob.glob(os.path.join(D, "stock", "*.txt")):
        c = os.path.basename(path)[:-4]
        if len(c) == 4 and not c.startswith("00"):
            px[c] = {r[0]: (r[1], r[4]) for r in M.load_rows(path)[-60:]}
    days = sorted(px.get("2330", {}))
    out = {}

    def ret(c, a, b):
        p = px.get(c, {})
        return (p[b][1] / p[a][0] - 1) * 100 if a in p and b in p and p[a][0] else None
    mkt = {}
    for r in log:
        if r["date"] not in days:
            continue
        i, sg = days.index(r["date"]) + 1, 1 if r["side"] == "L" else -1
        for n in (1, 5, 10):
            if i + n - 1 >= len(days):
                continue
            a, b = days[i], days[i + n - 1]
            if (a, b) not in mkt:
                q = [y for y in (ret(c, a, b) for c in px) if y is not None]
                mkt[(a, b)] = sum(q) / len(q)
            q = px.get(r["code"], {})
            if n > 1 and sg == 1 and a in q and b in q and q[a][1] > q[a][0]:      # 做多另記「隔天收紅才在收盤買」
                if ("c", a, b) not in mkt:
                    w = [(z[b][1] / z[a][1] - 1) * 100 for z in px.values() if a in z and b in z and z[a][1]]
                    mkt[("c", a, b)] = sum(w) / len(w)
                y = (q[b][1] / q[a][1] - 1) * 100
                out.setdefault(r["side"] + r["tier"], {}).setdefault("c%d" % n, []).append((r["date"], y - COST["L"], y - mkt[("c", a, b)]))
            y = ret(r["code"], a, b)
            if y is not None:
                out.setdefault(r["side"] + r["tier"], {}).setdefault(str(n), []).append((r["date"], sg * y - (COST["1"] if n == 1 else COST[r["side"]]), sg * (y - mkt[(a, b)])))
    res = {}
    for k, v in out.items():
        res[k] = {n: dict(n=len(q), d=len({x[0] for x in q}), win=round(100 * sum(x[1] > 0 for x in q) / len(q)),
                          r=round(sum(x[1] for x in q) / len(q), 2), ex=round(sum(x[2] for x in q) / len(q), 2)) for n, q in v.items()}
    return res


def main():
    dlj = Y.rd("daylist.json")
    iso, nxt = dlj["date"], dlj["next"]
    day = iso.replace("-", "")
    head = open(os.path.join(D, "daily.txt"), encoding="utf-8").readline()
    if head.split("|")[1] != day or Y.rd("monitor.json")["date"] != iso or Y.rd("keylevels.json")["date"] != iso:
        print("::warning title=明日名單精選::日期對不上，跳過")
        return
    A = evaluate(day, iso, nxt)
    if A is None:
        return
    ceil_log(day, A)
    log = [r for r in read_log() if r["date"] != day]
    for x in A:
        for side, t in zip("LS", x["T"]):
            if t:
                log.append(dict(date=day, code=x["c"], side=side, tier=str(t), key=str(int(x["key"])), close=str(x["p"])))
    with open(LOG, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, ["date", "code", "side", "tier", "key", "close"], lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(log, key=lambda r: (r["date"], r["side"], -int(r["tier"]), r["code"])))
    keep = A                                       # 母體全部都給：網頁加主力重算、籌碼看板的多空檢核卡都要用
    br = Y.rd("breadth.json")
    with open(os.path.join(D, "picks.json"), "w", encoding="utf-8") as f:
        json.dump(dict(date=iso, next=nxt, n=len(A), days=dlj["days"][-5:], tdcc=dlj["tdcc"], mk=[br["above"][-1], br["up"][-1]],
                       since=min(r["date"] for r in log) if log else "", track=track(log), list=keep), f, ensure_ascii=False, separators=(",", ":"))
    cnt = lambda i, t: sum(1 for x in A if x["T"][i] == t)
    print("::notice title=明日名單精選::%s → %s：母體 %d；做多精選 %d、候補 %d；做空精選 %d、候補 %d" % (
        iso, nxt, len(A), cnt(0, 2), cnt(0, 1), cnt(1, 2), cnt(1, 1)))


if __name__ == "__main__":
    main()
