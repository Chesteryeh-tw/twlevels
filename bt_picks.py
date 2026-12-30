#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""明日名單實盤回測（事先登記：preregistration/明日名單實盤回測_事先登記_20261230.md，判定照那份）

輸出 data/bt_picks.json、picks_trades.csv.gz（逐筆，給 GPT 複核，只放下載區）。用法：python bt_picks.py
"""
import csv
import glob
import gzip
import hashlib
import json
import os
import time

import numpy as np

import bt_engine as E
import monitor as M
from bt_custom import rd

PRE = "preregistration/明日名單實盤回測_事先登記_20261230.md"
OUT = "data/bt_picks.json"
SEED, NC, SIMS = 20261230, 30, int(os.environ.get("BT_SIMS", "200"))


def prcl(a, p):
    x = (len(a) - 1) * p / 100
    lo = int(x)
    return a[lo] + (a[min(lo + 1, len(a) - 1)] - a[lo]) * (x - lo)


class Zones:
    """支撐、壓力價區（monitor.key_levels）、天花板／地板（picks.ceil_floor，月線第 95 百分位）；算過的記住"""

    def __init__(self, D):
        self.D, self.z, self.cf = D, {}, {}

    def get(self, i, j):
        k = (i, j)
        if k not in self.z:
            D = self.D
            h, l = D.rH[i, max(0, j - 80):j + 1], D.rL[i, max(0, j - 80):j + 1]
            m = ~np.isnan(h)
            h, l = h[m][-60:], l[m][-60:]
            Z = M.key_levels(h.tolist(), l.tolist(), float(D.rC[i, j]))
            R = sorted((q for q in Z if q[3] == "R"), key=lambda q: q[0])
            S = sorted((q for q in Z if q[3] == "S"), key=lambda q: -q[1])
            self.z[k] = (R[0][0], R[0][1]) if R else (None, None), (S[0][0], S[0][1]) if S else (None, None)
        return self.z[k]

    def ceil_floor(self, i, j):
        k = (i, j)
        if k not in self.cf:
            D = self.D
            b = (D.C[i, :j + 1] / D.ma[20][i, :j + 1] - 1)
            b = b[~np.isnan(b)][:-1][-750:]
            P, N = np.sort(b[b > 0]), np.sort(-b[b < 0])
            m = D.ma[20][i, j] / D.K[i, j]                      # 換回當天的原始價
            if len(b) < 250 or len(P) < 30 or len(N) < 30:
                self.cf[k] = (None, None)
            else:
                a, q = prcl(P, 95), prcl(N, 95)
                self.cf[k] = (m * (1 + a) if a < .6 else None, m * (1 - q) if q < .4 else None)
        return self.cf[k]

    def vote(self, i, j, floor=.01):
        """回傳 (位置那一票, 做多停損＝支撐下緣, 做空停損＝壓力上緣)；同 picks.space"""
        p = float(self.D.rC[i, j])
        (rl, rh), (sl, sh) = self.get(i, j)
        ins = rl is not None and rl <= p
        up = rl
        if rl is None and sl is not None:
            c = self.ceil_floor(i, j)[0]
            up = c if c and c > p else None
        v = 0
        if sl is not None and (p - sl) / p <= .10 and not ins and (up is None or up - p >= 1.5 * max(p - sl, floor * p)):
            v = 1
        if rh is not None and (rh - p) / p <= .10:
            dn = sh
            if dn is None:
                f = self.ceil_floor(i, j)[1]
                dn = f if f and f < p else None
            if dn is None or p - dn >= 1.5 * max(rh - p, floor * p):
                v = -1
        return v, sl, rh


def big_vote(D):
    """集保大戶近 4 週（千張以上變動 ≥ 0.3 點、而且散戶反方向）；週五資料下週一起可用。只有約一年。"""
    import datetime as dt
    X = np.zeros((D.N, D.T))
    W = []
    for f in sorted(glob.glob("data/tdcc/*.txt")):
        m = {}
        with open(f, encoding="utf-8") as fh:
            for l in fh.read().splitlines()[1:]:
                p = l.split(",")
                if p[0] in D.cx and p[1] and p[2]:
                    m[D.cx[p[0]]] = (float(p[1]), float(p[2]))
        W.append((os.path.basename(f)[:8], m))
    first = None
    for k in range(4, len(W)):
        d0 = (dt.datetime.strptime(W[k][0], "%Y%m%d") + dt.timedelta(days=3)).strftime("%Y%m%d")
        j = next((q for q, d in enumerate(D.days) if d >= d0), None)
        if j is None:
            continue
        first = first if first is not None else j
        X[:, j:] = 0
        for a, (b, s) in W[k][1].items():
            q = W[k - 4][1].get(a)
            if q:
                db, ds = b - q[0], s - q[1]
                X[a, j:] = 0 if abs(db) < .3 or db * ds >= 0 else np.sign(db)
    return X, first


def build(D):
    K, R = D.chip(), D.rev()
    s, Q = D.season()
    if np.isnan(R["yoy"]).all():                                 # 容器沒有月營收，只能驗程式
        print("::warning title=明日名單回測::沒有月營收，營收條件略過，這次的數字不能用")
        R = dict(R, yoy=np.ones_like(R["yoy"]))
    with np.errstate(invalid="ignore"):
        U = D.base & (D.V >= 1000) & (D.bw >= 5) & ~D.disposal()
        opn = (D.bwc >= .5) & (D.sU >= 1) & (D.pos >= 0) & (D.chg >= 1) & (D.vr >= 1.5) & (D.bwmin <= 10) & (D.bw - D.bwc <= 15)
        VL = ~(R["yoy"] > 0) | (opn & ~R["nh"])
        a20 = E.roll(np.nan_to_num(D.amp), 20, np.mean)
        VS = R["nh"] | R["y3"] | (D.sU > 3) | (np.nan_to_num(K["sr"]) >= 20) | D.exdiv(3) | (a20 < 2.5)
        flip = (D.chg >= 9.5) & (K["f5"] > 0) & (K["fgn"] <= -.01 * D.V)
        hot = (D.sU >= 3) | (D.chg >= 9.5)
    U[:, :D.first] = False
    U[:, D.last + 1:] = False
    chip = K["f5"] + K["t5"]
    B_ = D.base.copy()
    B_[:, :D.first] = False
    B_[:, D.last + 1:] = False
    return dict(U=U, sL=U & (s == 1) & ~VL, sS=U & (s == -1) & ~VS, chip=chip, flip=flip, rev=B_ & hot & R["nh"])


def idx(m):
    j, i = np.nonzero(m.T)
    return i, j


def main():
    t0 = time.time()
    D = E.Data()
    Z = Zones(D)
    G = build(D)
    big, bfirst = big_vote(D)
    print("資料 %d 檔 %d 天（%s～%s），%.0f 秒" % (D.N, D.T, D.days[D.first], D.days[D.last], time.time() - t0))

    def filt(m, want, floor=.01):
        """位置那一票＝want 的留下，附停損價"""
        i, j = idx(m)
        v = [Z.vote(a, b, floor) for a, b in zip(i.tolist(), j.tolist())]
        k = np.array([q[0] == want for q in v], bool)
        st = np.array([np.nan if q[1 if want > 0 else 2] is None else q[1 if want > 0 else 2] for q in v], float)
        return i[k], j[k], st[k]

    SIG = {"L": filt(G["sL"] & (G["chip"] >= 2), 1), "S": filt(G["sS"] & (G["chip"] <= -2), -1)}
    for q in (.015, .02):
        SIG["L%g" % q] = filt(G["sL"] & (G["chip"] >= 2), 1, q)
    SIG["Lflip"] = filt(G["sL"] & (G["chip"] >= 2) & ~G["flip"], 1)
    # 近一年版：籌碼加大戶
    m = G["sL"] & (G["chip"] + big >= 2)
    m2 = G["sS"] & (G["chip"] + big <= -2)
    if bfirst:
        m[:, :bfirst] = False
        m2[:, :bfirst] = False
        SIG["Lbig"], SIG["Sbig"] = filt(m, 1), filt(m2, -1)
    # 只用四季：10% 以內有支撐用支撐，沒有就設 −10%
    i, j = idx(G["sL"])
    p = D.rC[i, j]
    st = np.array([np.nan if x is None else x for x in (Z.get(a, b)[1][0] for a, b in zip(i.tolist(), j.tolist()))], float)
    SIG["Lsea"] = i, j, np.where(np.isnan(st) | (st < p * .9), p * .9, st)
    # 隨機對照：同一天、同一批股票，也要有 10% 以內的支撐（做空：壓力）
    rng = np.random.default_rng(SEED)
    for sd in "LS":
        a, b, c = [], [], []
        for q in range(D.first, D.last + 1):
            pool = np.nonzero(G["U"][:, q])[0]
            rng.shuffle(pool)
            n = 0
            for x in pool.tolist():
                if n >= NC:
                    break
                r, s = Z.get(x, q)
                v = s[0] if sd == "L" else r[1]
                pr = D.rC[x, q]
                if v is not None and abs(v / pr - 1) <= .10:
                    a.append(x); b.append(q); c.append(v)
                    n += 1
        SIG["R" + sd] = np.array(a), np.array(b), np.array(c, float)
    print("名單完成 %.0f 秒：%s" % (time.time() - t0, {k: len(v[0]) for k, v in SIG.items()}))

    MODE = {"L1": ("L", dict(side="L", entry="open", ma=20, ma_n=3, maxd=10)), "L2": ("L", dict(side="L", entry="close", ma=20, ma_n=3, maxd=10)),
            "S1": ("S", dict(side="S", entry="open", maxd=1)), "S2": ("S", dict(side="S", entry="open", maxd=5))}
    BM = {}

    def bench(kw):
        k = (kw["entry"], kw["maxd"])
        if k not in BM:
            BM[k] = E.Bench(D, *k)
        return BM[k]

    def go(sig, kw, stop=True, rep=True):
        i, j, st = SIG[sig] if isinstance(sig, str) else sig
        A = E.simulate(D, i, j, stop=st if stop else None, **kw)
        R = E.no_repeat(A) if rep else E.pick(A, A["ok"])
        return A, R, bench(kw).ex(R)

    def pack(sig, kw, stop=True, full=False, slots=10, rank=None, mask=None, sims=None):
        A, R, X = go(sig, kw, stop)
        if mask is not None:
            k = mask(R)
            R, X = E.pick(R, k), X[k]
        if len(R["I"]) < 30:
            return dict(n=int(len(R["I"])), few=True), R, X
        hl = kw["maxd"]
        o = dict(all=E.stat(D, R, X, hl=hl), miss=[int((A["miss"] == q).sum()) for q in (2, 3, 4)], signals=int(len(A["I"])),
                 acc=E.account(D, R, slots=slots, sims=sims or SIMS, rank=None if rank is None else rank[R["I"], R["J"]], curve=full))
        if full:
            f = lambda k: E.stat(D, E.pick(R, k), X[k], hl=hl)
            o["pre"], o["post"] = f(R["J"] < D.split), f(R["J"] >= D.split)
            yr = np.array([D.days[q][:4] for q in R["J"]])
            o["year"] = {y: f(yr == y) for y in sorted(set(yr.tolist()))}
            bull = (D.breadth > .5)[R["J"]]
            o["bull"], o["bear"] = f(bull), f(~bull)
            net = R["ret"] - E.cost(R)
            o["how"] = [[n, int((R["how"] == q).sum()), float(net[R["how"] == q].mean())] for q, n in ((0, "期滿"), (1, "停損"), (3, "跌破月線 3 天")) if (R["how"] == q).any()]
            o["slip3"] = [[s, float((R["ret"] - E.cost(R, s)).mean())] for s in (0., .3, .5)]
            try:
                cp = json.load(open("data/company.json", encoding="utf-8"))["c"]
                ind = {}
                for q in R["I"].tolist():
                    n = (cp.get(D.codes[q]) or ["", "", 0])[1] or "其他"
                    ind[n] = ind.get(n, 0) + 1
                o["ind"] = [[n, round(v / len(R["I"]) * 100, 1)] for n, v in sorted(ind.items(), key=lambda z: -z[1])[:5]]
            except (OSError, KeyError, ValueError):
                pass
        return o, R, X

    out, TR = dict(meta=dict(prereg=PRE, sha256=hashlib.sha256(open(PRE, "rb").read()).hexdigest() if os.path.exists(PRE) else None,
                             days=D.last - D.first + 1, start=D.days[D.first], end=D.days[D.last], split=E.SPLIT, slip=.3, slots=10, sims=SIMS,
                             made=time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 28800))), main={}, side={}, rev={}), []
    name = {"L1": "做多精選・隔天開盤買", "L2": "做多精選・隔天收紅才買", "S1": "做空精選・當天補回", "S2": "做空精選・最多抱 5 天"}
    for k, (sd, kw) in MODE.items():
        o, R, X = pack(sd, kw, full=True)
        _, Rc, Xc = go("R" + sd, kw, rep=False)
        o["name"] = name[k]
        if not o.get("few"):
            o["ctl"], o["vs"] = E.stat(D, Rc, Xc, hl=kw["maxd"]), E.versus(R, X, Rc, Xc, kw["maxd"])
            o["ctl_acc"] = E.account(D, E.no_repeat(E.simulate(D, *SIG["R" + sd][:2], stop=SIG["R" + sd][2], **kw)), sims=min(60, SIMS))
            a, p, q, v = o["all"], o["pre"], o["post"], o["vs"]
            g = lambda x: x if x is not None else -9
            o["ck"] = [bool(z) for z in (a["net"] > 0, g(a["ex"]) > 0 and g(a["t"]) >= 2, g(v["diff"]) > 0 and g(v["t"]) >= 2,
                                         bool(p) and p["net"] > 0 and g(p["ex"]) > 0 and g(p["t"]) >= 2 and bool(q) and g(q["ex"]) > 0)]
            o["judge"] = "通過" if all(o["ck"]) else "沒過"
        out["main"][k] = o
        for q in range(len(R["I"])):
            TR.append([k, D.codes[R["I"][q]], D.days[R["J"][q]], D.days[R["a"][q]], round(float(R["e"][q] / D.K[R["I"][q], R["a"][q]]), 2), D.days[R["x"][q]],
                       round(float(R["px"][q] / D.K[R["I"][q], R["x"][q]]), 2), int(R["how"][q]), int(R["n"][q]), round(float(R["ret"][q]), 3), round(float(X[q]), 3)])
        print(k, json.dumps(rd({q: o.get(q) for q in ("all", "pre", "post", "vs", "ck")}), ensure_ascii=False), "%.0f 秒" % (time.time() - t0))
    up = lambda R: (D.breadth > .5)[R["J"]]
    ALT = [("不設停損", "L", dict(stop=False)), ("停損下限 1.5%", "L0.015", {}), ("停損下限 2%", "L0.02", {}), ("只看四季（不看籌碼、位置）", "Lsea", {}), ("剔除漲停但外資轉賣", "Lflip", {}),
           ("訊號太多時先挑成交金額大的", "L", dict(rank=D.val)), ("最多抱 5 檔", "L", dict(slots=5)), ("大盤過半股票站上季線才買", "L", dict(mask=up)), ("籌碼加大戶（只有近一年）", "Lbig", {})]
    for k in ("L1", "L2"):
        L = []
        for n, sig, a in ALT:
            if sig in SIG:
                L.append(dict(name=n, **pack(sig, MODE[k][1], sims=min(60, SIMS), **a)[0]))
        out["side"][k] = L
    for k in ("S1", "S2"):
        L = [dict(name="不設停損", **pack("S", MODE[k][1], stop=False, sims=min(60, SIMS))[0])]
        if "Sbig" in SIG:
            L.append(dict(name="籌碼加大戶（只有近一年）", **pack("Sbig", MODE[k][1], sims=min(60, SIMS))[0]))
        if k == "S2":                                            # 假如平盤以下都不能空
            ab = lambda R: D.rO[R["I"], R["a"]] >= D.rC[R["I"], R["J"]] - 1e-9
            L.append(dict(name="開在昨收以上才空", **pack("S", MODE[k][1], mask=ab, sims=min(60, SIMS))[0]))
        out["side"][k] = L
    # 營收創新高：基準＝登記的做法（隔天開盤買、抱 5 天、不停損），一次只改一件事；都不判定
    i, j = idx(G["rev"])
    SIG["rev"] = i, j, np.full(len(i), np.nan)
    o5 = dict(side="L", entry="open", maxd=5)
    base = None
    for n, kw in (("登記的做法：隔天開盤買、抱 5 天", o5), ("改成跌破月線才賣，最多 20 天", dict(o5, ma=20, maxd=20)), ("隔天開高超過 5% 就不買", dict(o5, gap_max=5)),
                  ("加 8% 停損", dict(o5, stop_pct=8)), ("隔天收紅才用收盤價買", dict(o5, entry="close"))):
        o, R, X = pack("rev", kw, stop=False, full=True, sims=min(100, SIMS))
        o["name"] = n
        base = base or (R, X)
        if R is not base[0] and not o.get("few"):
            o["vs"] = E.versus(R, X, base[0], base[1], 5)
        out["rev"][n] = o
        print("營收", n, json.dumps(rd(o.get("all")), ensure_ascii=False))
    out["rev"] = list(out["rev"].values())
    out["meta"]["sec"] = round(time.time() - t0)
    os.makedirs("data", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(rd(out), f, ensure_ascii=False, separators=(",", ":"))
    with gzip.open("picks_trades.csv.gz", "wt", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow("格,代號,訊號日,進場日,進場價,出場日,出場價,出場原因(0期滿1停損3月線),抱幾天,報酬%(未扣成本),超額%".split(","))
        w.writerows(TR)
    for k, o in out["main"].items():
        a = o.get("all") or {}
        print("::notice title=明日名單 %s %s::%s 筆 %s 每筆淨 %s 中位 %s 超額 %s t %s 比隨機 %s 帳戶 %s ck %s" % (
            k, o.get("judge"), o["name"], a.get("n"), rd(a.get("net")), rd(a.get("med")), rd(a.get("ex")), rd(a.get("t")), rd(o.get("vs")), (o.get("acc") or {}).get("cagr"), o.get("ck")))
    print("完成 %.0f 秒" % (time.time() - t0))


if __name__ == "__main__":
    main()
