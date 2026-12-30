#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""矩陣版回測引擎（2026-12-30）：bt_custom.py（自己組合）與 bt_picks.py（明日名單）共用。

- 每檔一列、每個交易日一欄；均線、布林、報酬都用還原價，漲跌停與「開盤買不到」用原始價。
- 訊號日收盤後選股，最快隔天開盤進場。收盤才判斷得出來的出場，隔天開盤才賣。
- 停損、停利在盤中觸發；開盤就跳過停損價的用開盤價成交。同一天停損、停利都碰到，當作先碰停損。
"""
import bisect
import csv
import os
from collections import Counter, defaultdict

import numpy as np

import backtest as B
import chips as C

END = os.environ.get("BT_END", "20260918")            # 訊號日最晚到這天（跟 bt_explore、bt_check 相同）；之後的資料留給前瞻登記，不看
START = os.environ.get("BT_START", "20210224")
SPLIT = "20250901"
COST = {"day": .235, "L": .386, "S": .466}
SEED = 20261230


def tick(p):
    return np.select([p < 10, p < 50, p < 100, p < 500, p < 1000], [.01, .05, .1, .5, 1.], 5.)


def limit_up(pc):
    u = pc * 1.1
    t = tick(u)
    return np.floor(u / t + 1e-6) * t


def limit_dn(pc):
    u = pc * .9
    t = tick(u)
    return np.ceil(u / t - 1e-6) * t


def lag(X, k=1):
    o = np.full_like(X, np.nan)
    o[:, k:] = X[:, :-k]
    return o


def roll(X, n, f):
    o = np.full_like(X, np.nan)
    if X.shape[1] >= n:
        o[:, n - 1:] = f(np.lib.stride_tricks.sliding_window_view(X, n, axis=1), axis=2)
    return o


def run_len(cond):
    """到今天為止連續成立幾天"""
    o = np.zeros(cond.shape, np.int32)
    k = np.zeros(cond.shape[0], np.int32)
    for j in range(cond.shape[1]):
        k = np.where(cond[:, j], k + 1, 0)
        o[:, j] = k
    return o


class Data:
    def __init__(self, adjust=True):
        B.ADJUST = adjust
        al = B.load_stocks()
        st = {c: s for c, s in al.items() if len(c) == 4 and c.isdigit() and c[0] != "0"}
        cnt = Counter(d for s in st.values() for d in s["dates"])
        self.days = sorted(d for d, n in cnt.items() if n > len(st) * .5)
        self.ix = {d: i for i, d in enumerate(self.days)}
        self.codes = sorted(st)
        self.cx = {c: i for i, c in enumerate(self.codes)}
        N, T = len(self.codes), len(self.days)
        self.N, self.T = N, T
        self.idx50 = np.full(T, np.nan)                                       # 0050 還原價，當大盤比較
        if "0050" in al:
            q = al["0050"]
            for d, c, k in zip(q["dates"], q["c"], q.get("adj") or [1.] * len(q["c"])):
                if d in self.ix:
                    self.idx50[self.ix[d]] = c * k
        z = lambda: np.full((N, T), np.nan)
        self.rO, self.rH, self.rL, self.rC, self.V, self.val, self.K = (z() for _ in range(7))
        for a, c in enumerate(self.codes):
            s = st[c]
            gi = np.array([self.ix.get(d, -1) for d in s["dates"]])
            ok = gi >= 0
            f = lambda v: np.array([np.nan if x is None or x <= 0 else x for x in v], float)[ok]
            g = gi[ok]
            self.rO[a, g], self.rH[a, g], self.rL[a, g], self.rC[a, g] = f(s["o"]), f(s["h"]), f(s["l"]), f(s["c"])
            self.V[a, g] = np.array([x or 0 for x in s["lot"]], float)[ok]
            self.val[a, g] = np.array([np.nan if x is None else x / 1e4 for x in s["wan"]], float)[ok]
            cum = np.array(s.get("adj") or [1.] * len(gi), float)
            self.K[a, g] = cum[ok]
        # 停牌的日子：係數沿用前一天（只用來換算價格）
        for j in range(1, T):
            m = np.isnan(self.K[:, j])
            self.K[m, j] = self.K[m, j - 1]
        self.O, self.H, self.L, self.C = (x * self.K for x in (self.rO, self.rH, self.rL, self.rC))
        # 停牌會在市場日曆上留洞：指標一律在「只留有交易的日子、靠右排」的矩陣上算，算完放回原位
        self.pr, self.pc = np.nonzero(~np.isnan(self.rC))
        cnt = np.bincount(self.pr, minlength=N)
        start = np.concatenate(([0], np.cumsum(cnt)[:-1]))
        self.pd = T - cnt[self.pr] + (np.arange(len(self.pr)) - start[self.pr])
        pc = self.unpack(lag(self.pack(self.rC)))
        with np.errstate(invalid="ignore"):
            self.up_lim, self.dn_lim = limit_up(pc), limit_dn(pc)
        self._ind()
        self.last = bisect.bisect_right(self.days, END) - 1
        self.first = bisect.bisect_left(self.days, START)
        self.split = bisect.bisect_left(self.days, SPLIT)
        self._chip = self._rev = None

    def pack(self, X):
        o = np.full((self.N, self.T), np.nan)
        o[self.pr, self.pd] = X[self.pr, self.pc]
        return o

    def unpack(self, Y):
        o = np.zeros((self.N, self.T), Y.dtype) if Y.dtype != float else np.full((self.N, self.T), np.nan)
        o[self.pr, self.pc] = Y[self.pr, self.pd]
        return o

    # -------------------------------------------------------- 指標（跟 indicators.py 同一套定義）
    def _ind(self):
        keep = self.O, self.H, self.L, self.C, self.V
        self.O, self.H, self.L, self.C, self.V = (self.pack(x) for x in keep)
        before = set(self.__dict__)
        C_, V = self.C, self.V
        with np.errstate(all="ignore"):
            self.ma = {n: roll(C_, n, np.mean) for n in (5, 10, 20, 60, 240)}
            sd = roll(C_, 20, np.std)
            m = self.ma[20]
            self.up, self.lo = m + 2 * sd, m - 2 * sd
            self.s20, self.s60 = (m / lag(m) - 1) * 100, (self.ma[60] / lag(self.ma[60]) - 1) * 100
            self.sU, self.sL = (self.up / lag(self.up) - 1) * 100, (self.lo / lag(self.lo) - 1) * 100
            self.pos = np.where(self.up > m, (C_ - m) / (self.up - m) * 10, 0.)
            self.pos[np.isnan(m)] = np.nan
            self.bw = np.where(self.lo > 0, (self.up / self.lo - 1) * 100, np.nan)
            self.bwc = self.bw - lag(self.bw)
            self.bwmin = lag(roll(np.where(np.isnan(self.bw), np.inf, self.bw), 10, np.min))
            self.biasY = (C_ / self.ma[240] - 1) * 100
            self.vr = V / lag(roll(V, 20, np.mean))
            pc = lag(C_)
            self.chg = (C_ / pc - 1) * 100
            self.amp = (self.H - self.L) / pc * 100
            a = self.H - self.L
            self.cpos = np.where(a > 0, (C_ - self.L) / a, np.nan)
            self.ush = np.where(a > 0, (self.H - np.fmax(self.O, C_)) / a, np.nan)
            self.runU, self.runD = run_len(C_ > pc), run_len(C_ < pc)
            self.hi20 = C_ > lag(roll(C_, 20, np.max))
            self.lo20 = C_ < lag(roll(C_, 20, np.min))
        self._sea = self._season()
        self.gapU, self.gapD = self.O > lag(self.H), self.O < lag(self.L)
        for k in set(self.__dict__) - before - {"ma", "_sea"}:
            setattr(self, k, self.unpack(getattr(self, k)))
        self.ma = {n: self.unpack(x) for n, x in self.ma.items()}
        self._sea = (self.unpack(self._sea[0]), {k: self.unpack(x) for k, x in self._sea[1].items()})
        self.O, self.H, self.L, self.C, self.V = keep
        with np.errstate(all="ignore"):
            self.base = (self.val >= 1) & (self.rH > self.rL)                 # 母體：成交 ≥ 1 億、不是一價到底
            self.breadth = np.nansum(np.where(np.isnan(self.ma[60]), 0, C_ > self.ma[60]), 0) / np.maximum(1, (~np.isnan(self.ma[60] + C_)).sum(0))

    # -------------------------------------------------------- 籌碼、營收、處置
    def chip(self):
        if self._chip is None:
            K = ("fgn", "inv", "dlrSelf", "dlrHedge", "mgn", "mgnPrev", "shrt")
            X = {k: np.full((self.N, self.T), np.nan) for k in K}
            for d in C.chip_days():
                j = self.ix.get(d)
                if j is None:
                    continue
                for code, r in C.read_day(d).items():
                    a = self.cx.get(code)
                    if a is not None:
                        for k in K:
                            v = r.get(k)
                            if v is not None:
                                X[k][a, j] = v
            X["fD"], X["iD"] = (np.where(run_len(X[k] > 0) > 0, run_len(X[k] > 0), -run_len(X[k] < 0)) for k in ("fgn", "inv"))
            with np.errstate(all="ignore"):
                X["sr"] = np.where(X["mgn"] > 0, X["shrt"] / X["mgn"] * 100, np.nan)
                v5 = roll(np.nan_to_num(self.V), 5, np.sum)
                for k, n in (("fgn", "f5"), ("inv", "t5")):
                    x = roll(np.nan_to_num(X[k]), 5, np.sum) / v5
                    X[n] = np.where(np.isnan(x) | (np.abs(x) < .01), 0, np.sign(x))
            self._chip = X
        return self._chip

    def rev(self):
        """隔天開盤看得到的最近一期營收：yoy、創 12 個月新高（且年增 > 0）、連 3 個月年增 > 20%、是不是第一天看得到"""
        if self._rev is None:
            R = B.load_revenue()
            yoy = np.full((self.N, self.T), np.nan)
            nh, y3, fst = (np.zeros((self.N, self.T), bool) for _ in range(3))
            nxt = self.days[1:] + ["99999999"]
            for code, v in R.items():
                a = self.cx.get(code)
                if a is None:
                    continue
                cuts = [x[0] for x in v]
                ym = [int(c[:4]) * 12 + int(c[4:6]) for c in cuts]
                for j, d in enumerate(self.days):
                    k = bisect.bisect_right(cuts, nxt[j]) - 1
                    if k < 0 or nxt[j] == "99999999":
                        continue
                    yoy[a, j] = v[k][1] * 100
                    nh[a, j] = v[k][2] and v[k][1] > 0
                    y3[a, j] = k >= 2 and ym[k] - ym[k - 1] == 1 and ym[k - 1] - ym[k - 2] == 1 and min(v[q][1] for q in (k - 2, k - 1, k)) > .2
                    fst[a, j] = cuts[k] > d
            self._rev = dict(yoy=yoy, nh=nh, y3=y3, first=fst)
        return self._rev

    def disposal(self):
        """[檔, 訊號日]：隔天在處置，而且當天晚上以前已經公告"""
        X = np.zeros((self.N, self.T), bool)
        p = os.path.join("data", "disposal", "disposal.csv")
        with open(p, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                a = self.cx.get(r["code"])
                if a is None or not r["start"] or not r["end"]:
                    continue
                s, e, an = (r[k].replace("-", "") for k in ("start", "end", "announced"))
                i, k = bisect.bisect_left(self.days, s), bisect.bisect_right(self.days, e) - 1
                q = bisect.bisect_left(self.days, an)
                if k >= max(i, q + 1):
                    X[a, max(i - 1, q, 0):k] = True
        return X

    def exdiv(self, n=3):
        """[檔, 訊號日]：接下來 n 個交易日內除權息"""
        X = np.zeros((self.N, self.T), bool)
        with open(os.path.join("data", "corporate_actions.csv"), encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                a = self.cx.get(r["code"])
                j = self.ix.get(r["effective_date"])
                if a is not None and j is not None and r["type"].startswith("ex_"):
                    X[a, max(0, j - n):j] = True
        return X

    # -------------------------------------------------------- 四季（跟 monitor.py 同一套；春要殖利率，沒有歷史，不算）
    def season(self):
        v, q = self._sea
        return v, dict(q)

    def _season(self):
        C_, m20, s20, sU = self.C, self.ma[20], self.s20, self.sU
        with np.errstate(all="ignore"):
            summer = (s20 > .5) & (sU > 1)
            autumn = (s20 >= -1) & (s20 <= 0) & (self.biasY > 30)
            winter = (s20 < -.5) & (sU < -.5) & (self.sL < -.5)
            cr = (lag(C_) >= lag(m20)) & (C_ < m20)
            c20 = roll(cr.astype(float), 20, np.sum)
            fall = (c20 >= 2) & ((s20 < 0) | (self.s60 < 0)) & (self.biasY > 10)
            bl = C_ < m20
            exit3 = bl & lag(bl.astype(float)).astype(bool) & (lag(bl.astype(float), 2) == 1) & (lag(C_, 3) >= lag(m20, 3)) & (lag(bl.astype(float)) == 1)
            bear = (C_ < self.ma[10]) & (self.ma[10] < m20) & (m20 < self.ma[60])
            # 60 日新高起算的跌破月線次數
            hi = self.H >= lag(roll(self.H, 60, np.max)) * (1 - 1e-5)
            e = 1e-5
            down = (lag(C_) >= lag(m20) * (1 - e)) & (C_ < m20 * (1 - e))
        k, seen = np.zeros(self.N), np.zeros(self.N, bool)
        wave = np.zeros((self.N, self.T))
        for j in range(self.T):
            k = np.where(hi[:, j], 0, k + (down[:, j] & seen))
            seen |= hi[:, j]
            wave[:, j] = k
        with np.errstate(all="ignore"):
            fw60 = (wave >= 2) & (s20 <= .1) & (self.biasY > 10)
        bad = fall | fw60 | exit3
        s = np.where(summer & ~bad, 1, np.where(autumn | winter | bad | bear, -1, 0))
        return s, dict(summer=summer, autumn=autumn, winter=winter, bear=bear, bad=bad)


# ================================================================ 出場模擬
def simulate(D, I, J, side="L", entry="open", stop=None, stop_pct=None, tp_pct=None, trail=None, ma=None, ma_n=1, maxd=10, gap_max=None):
    """I、J＝檔、訊號日（陣列）。回傳 dict：ok（買得到而且走得完）、a 進場欄、x 出場欄、px 出場價（還原）、e 進場價、ret 沒扣成本 %、how、n 抱幾天、miss。
    stop＝每筆的停損價（訊號日基準的原始價）；stop_pct＝離進場價幾 %；trail＝(賺到幾 %, 從最高點回落幾 %)；ma＝跌破（做空：站上）幾日線、連續 ma_n 天。
    how：0 期滿 1 停損 2 停利 3 均線 4 移動停利"""
    I, J = np.asarray(I), np.asarray(J)
    n = len(I)
    sg = 1 if side == "L" else -1
    a = J + 1
    T = D.T
    ok = a + maxd + 6 < T
    a = np.minimum(a, T - 1)
    O, H, L, C_ = D.O, D.H, D.L, D.C
    e = (O if entry == "open" else C_)[I, a].copy()
    miss = np.zeros(n, np.int8)                                   # 1 沒成交資料 2 漲跌停買不到 3 沒收紅或已破停損 4 開太高放棄
    nan = np.isnan(e) | np.isnan(D.rC[I, J])
    lim = D.up_lim[I, a] if side == "L" else D.dn_lim[I, a]
    p = (D.rO if entry == "open" else D.rC)[I, a]
    with np.errstate(invalid="ignore"):
        lock = (p >= lim - 1e-6) if side == "L" else (p <= lim + 1e-6)
        color = np.zeros(n, bool) if entry == "open" else ((D.rC[I, a] - D.rO[I, a]) * sg <= 0)
    miss[color] = 3
    if gap_max:                                                   # 開高（做空：開低）超過幾 % 就放棄
        with np.errstate(invalid="ignore"):
            miss[(O[I, a] / C_[I, J] - 1) * sg * 100 > gap_max] = 4
    miss[lock] = 2
    miss[nan] = 1
    alive = ok & (miss == 0)
    filled = alive.copy()
    S = np.full(n, np.nan)
    if stop is not None:
        S = np.asarray(stop, float) * D.K[I, J]
    if stop_pct:
        q = e * (1 - sg * stop_pct / 100)
        S = np.where(np.isnan(S), q, np.fmax(S, q) if side == "L" else np.fmin(S, q))
    if stop is not None:                                          # 要買的時候已經跌破停損價：不進場
        with np.errstate(invalid="ignore"):
            bad = (e - S) * sg <= 0
        miss[bad & filled] = 3
        alive &= ~bad
        filled &= ~bad
    TP = e * (1 + sg * tp_pct / 100) if tp_pct else np.full(n, np.nan)
    x, px, how = np.full(n, -1), np.full(n, np.nan), np.zeros(n, np.int8)
    pend, ph = np.zeros(n, bool), np.zeros(n, np.int8)
    best, below = e.copy(), np.zeros(n, int)
    M = D.ma[ma] if ma else None

    def out(m, price, t, h):
        nonlocal alive
        x[m], px[m], how[m] = t[m], price[m], h[m] if isinstance(h, np.ndarray) else h
        alive = alive & ~m

    with np.errstate(invalid="ignore"):
        for k in range(0, maxd + 40):
            if not alive.any():
                break
            t = np.minimum(a + k, T - 1)
            o, h, l, c = O[I, t], H[I, t], L[I, t], C_[I, t]
            has = ~np.isnan(c)
            rl, rh, rc = D.rL[I, t], D.rH[I, t], D.rC[I, t]
            stuck = (rh == rl) & ((rc <= D.dn_lim[I, t] + 1e-6) if side == "L" else (rc >= D.up_lim[I, t] - 1e-6))
            out(alive & pend & has & ~stuck & ~np.isnan(o), o, t, ph)
            first = k == 0
            if not (first and entry == "close"):
                live = alive & has & ~pend
                gap = live & ((o - S) * sg <= 0) & (not first)
                hit = live & ~gap & (((l if side == "L" else h) - S) * sg <= 0)
                m = (gap | hit) & stuck
                pend |= m
                ph[m] = 1
                out(gap & ~stuck, o, t, 1)
                out(hit & ~stuck, S, t, 1)
                live = alive & has & ~pend
                g2 = live & ((o - TP) * sg >= 0) & (not first)
                h2 = live & ~g2 & (((h if side == "L" else l) - TP) * sg >= 0)
                out(g2, o, t, 2)
                out(h2, TP, t, 2)
            # 收盤判斷
            live = alive & has & ~pend
            last = live & (k >= maxd - 1)
            out(last & ~stuck, c, t, 0)
            pend |= last & stuck
            live = alive & has & ~pend
            best = np.where(live, np.fmax(best, c) if side == "L" else np.fmin(best, c), best)
            if ma:
                br = (c - M[I, t]) * sg < 0
                below = np.where(live, np.where(br, below + 1, 0), below)
                m = live & (below >= ma_n)
                pend |= m
                ph[m] = 3
            if trail:
                m = live & ~pend & ((best / e - 1) * sg * 100 >= trail[0]) & ((c / best - 1) * sg * 100 <= -trail[1])
                pend |= m
                ph[m] = 4
    done = filled & (x >= 0)
    ret = np.where(done, sg * (px / e - 1) * 100, np.nan)
    return dict(I=I, J=J, ok=done, a=a, x=x, px=px, e=e, ret=ret, how=how, n=x - a + 1, miss=np.where(ok, miss, 9), side=side, entry=entry)


def pick(R, m):
    return {k: (v[m] if isinstance(v, np.ndarray) else v) for k, v in R.items()}


def cost(R, slip=.3):
    c = np.full(len(R["I"]), COST[R["side"]])
    c[R["x"] == R["a"]] = COST["day"]
    return c + slip


def no_repeat(R):
    """同一檔還沒賣掉以前不再買（只留買得到的）"""
    od = np.lexsort((R["a"], R["I"]))
    keep = np.zeros(len(od), bool)
    ci, end = -1, -1
    for q in od:
        if not R["ok"][q]:
            continue
        if R["I"][q] != ci:
            ci, end = R["I"][q], -1
        if R["a"][q] > end:
            keep[q] = True
            end = R["x"][q]
    r = pick(R, keep)
    od = np.lexsort((r["I"], r["J"]))
    return pick(r, od)


class Bench:
    """同一天、同樣進場方式、抱到同一天的全市場（成交 ≥ 1 億）平均報酬"""

    def __init__(self, D, entry, maxd):
        self.o, self.c = np.full((D.T, maxd + 45), np.nan), np.full((D.T, maxd + 45), np.nan)
        with np.errstate(all="ignore"):
            for j in range(max(D.first, 0), min(D.last + 1, D.T - 1)):
                b = D.base[:, j]
                e = (D.O if entry == "open" else D.C)[b, j + 1]
                for n in range(maxd + 6):
                    t = j + 1 + n
                    if t >= D.T:
                        break
                    self.o[j, n], self.c[j, n] = np.nanmean(D.O[b, t] / e), np.nanmean(D.C[b, t] / e)

    def ex(self, R):
        sg = 1 if R["side"] == "L" else -1
        n = np.minimum(R["n"] - 1, self.o.shape[1] - 1)
        # 隔天開盤賣的跟開盤比，其他跟收盤比
        opened = np.isin(R["how"], (3, 4))
        b = np.where(opened, self.o[R["J"], n], self.c[R["J"], n])
        return R["ret"] - sg * (b - 1) * 100


def daily(J, v):
    s, c = defaultdict(float), Counter()
    for j, q in zip(J.tolist(), v.tolist()):
        if q == q:
            s[j] += q
            c[j] += 1
    return {j: s[j] / c[j] for j in s}


def nw(v, hl):
    return B.nw_t([float(q) for q in v], hl)


def stat(D, R, X, slip=.3, hl=10):
    """R 已經過 no_repeat；X＝超額"""
    if not len(R["I"]):
        return None
    net = R["ret"] - cost(R, slip)
    d = daily(R["J"], X)
    s = [d[j] for j in sorted(d)]
    w, l = net[net > 0], net[net <= 0]
    return dict(n=int(len(net)), nd=len(s), hold=float(R["n"].mean()), net=float(net.mean()), med=float(np.median(net)), win=float((net > 0).mean() * 100),
                aw=float(w.mean()) if len(w) else None, al=float(l.mean()) if len(l) else None, p5=float(np.percentile(net, 5)), worst=float(net.min()), best=float(net.max()),
                ex=float(np.mean(s)) if s else None, t=nw(s, hl))


def versus(R, X, Rc, Xc, hl=10):
    a, b = daily(R["J"], X), daily(Rc["J"], Xc)
    k = sorted(set(a) & set(b))
    v = [a[j] - b[j] for j in k]
    return dict(diff=float(np.mean(v)) if v else None, t=nw(v, hl), nd=len(v))


def account(D, R, slots=10, sims=200, slip=.3, rank=None, curve=False):
    """最多同時 slots 檔；每筆投入當時資產的 1/slots；訊號太多隨機挑（rank 給分數就照分數高的先挑）。成本在出場時扣。
    開盤出場的錢當天可以再用；盤中、收盤出場的隔天才用。"""
    sg = 1 if R["side"] == "L" else -1
    net = R["ret"] - cost(R, slip)
    by = defaultdict(list)
    for q, a in enumerate(R["a"].tolist()):
        by[a].append(q)
    at_open = np.isin(R["how"], (3, 4))
    j0, j1 = D.first + 1, int(R["x"].max()) if len(net) else D.last
    out, paths, chk = [], [], True
    for s in range(1 if rank is not None else sims):
        rng = np.random.default_rng(SEED + s)
        cash, hold, eq, peak, mdd, cnt, used, full, w, wmax, P = 1., [], 1., 1., 0., 0, 0, 0, 0, 0, []
        for j in range(j0, j1 + 1):
            keep = []
            for amt, q in hold:
                if R["x"][q] == j and at_open[q]:
                    cash += amt * (1 + net[q] / 100)
                else:
                    keep.append((amt, q))
            hold = keep
            mv = lambda t: sum(amt * (1 + sg * (D.C[R["I"][q], t] / R["e"][q] - 1)) if D.C[R["I"][q], t] == D.C[R["I"][q], t] else amt for amt, q in hold)
            todo = by.get(j)
            if todo:
                todo = list(todo)
                if rank is not None:
                    todo.sort(key=lambda q: -rank[q])
                else:
                    rng.shuffle(todo)
                base = cash + (mv(j - 1) if hold else 0)
                own = {R["I"][q] for _, q in hold}
                for q in todo:
                    if len(hold) >= slots or cash < base / slots * .5:
                        full += 1
                        continue
                    if R["I"][q] in own:
                        continue
                    amt = min(base / slots, cash)
                    cash -= amt
                    hold.append((amt, q))
                    own.add(R["I"][q])
                    cnt += 1
            used += len(hold) / slots
            keep = []
            for amt, q in hold:
                if R["x"][q] == j and not at_open[q]:
                    cash += amt * (1 + net[q] / 100)
                else:
                    keep.append((amt, q))
            hold = keep
            eq = cash + (mv(j) if hold else 0)
            chk = chk and cash > -1e-9 and len(hold) <= slots
            if eq >= peak:
                peak, w = eq, 0
            else:
                w += 1
                wmax = max(wmax, w)
            mdd = min(mdd, eq / peak - 1)
            P.append(eq)
        y = (j1 - j0 + 1) / 245
        out.append(((eq ** (1 / y) - 1) * 100 if eq > 0 else -100., mdd * 100, cnt, used / (j1 - j0 + 1) * 100, full, wmax))
        paths.append(P)
    v = np.array(out)
    band = lambda k: [round(float(z), 1) for z in np.percentile(v[:, k], (10, 50, 90))]
    r = dict(cagr=band(0), mdd=band(1), n=int(np.median(v[:, 2])), used=round(float(np.median(v[:, 3]))), full=int(np.median(v[:, 4])), wait=int(np.median(v[:, 5])), ok=bool(chk))
    if curve:
        mid = int(np.argsort(v[:, 0])[len(v) // 2])
        P = paths[mid]
        ks = list(range(0, len(P), 10)) + ([len(P) - 1] if (len(P) - 1) % 10 else [])
        r["curve"] = [round(P[k] * 100, 1) for k in ks]
        r["cdates"] = [D.days[j0 + k] for k in ks]
        z = D.idx50[j0:j1 + 1]
        if np.isfinite(z[0]):
            r["c50"] = [None if z[k] != z[k] else round(float(z[k] / z[0]) * 100, 1) for k in ks]
    return r

