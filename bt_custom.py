#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自己組合的回測（2026-12-30）：網頁 bt.html「自己組合」選好條件 → 開一張 GitHub 單子 → bt_custom.yml 跑這支 → data/bt_custom/<編號>.json。

代碼：BT2|方向|進場|出場|條件,條件…
  方向 L 做多、S 做空；進場 open 隔天開盤、close 隔天收紅（做空：收黑）用收盤價
  出場 d<天數>（一定要有，最多抱幾個交易日）、s<%>停損、t<%>停利、m<日數>跌破均線（5／10／20）、r<賺到%>-<回落%>移動停利，用 . 連起來
  例：BT2|L|open|d20.s8.m20|upband,rev_up
條件最多 5 個。只認下面表裡的代號和數字，其他一律拒絕（單子的內容不會被當成指令執行）。
用法：python bt_custom.py "<代碼>" ；python bt_custom.py --list（只輸出條件表 data/bt_custom/conds.json）
"""
import glob
import hashlib
import json
import os
import re
import sys
import time

import numpy as np

OUT = os.path.join("data", "bt_custom")
MAXC = 5
# (代號, 名稱, 組別, 算法)；組別：L 偏多、S 偏空、N 中性，跟條件回測同一套。算法吃 D、K（籌碼）、R（營收）、Q（四季）
CONDS = [
    ("ma_up", "月線上升", "L", lambda D, K, R, Q: D.s20 > 0),
    ("above", "站上月線", "L", lambda D, K, R, Q: D.pos > 0),
    ("ma_bull", "均線多頭排列（5＞20＞60）", "L", lambda D, K, R, Q: (D.ma[5] > D.ma[20]) & (D.ma[20] > D.ma[60])),
    ("above_y", "站上年線", "L", lambda D, K, R, Q: D.biasY > 0),
    ("upband", "貼上軌（位階 ≥ 8）", "L", lambda D, K, R, Q: D.pos >= 8),
    ("up_open", "上軌外開（上通斜率 ≥ 3%）", "L", lambda D, K, R, Q: D.sU >= 3),
    ("chg_up3", "當天漲 ≥ 3%", "L", lambda D, K, R, Q: D.chg >= 3),
    ("limit_up", "漲 ≥ 9.5%（一價到底的不算）", "L", lambda D, K, R, Q: D.chg >= 9.5),
    ("close_hi", "收在高點（日內位置 ≥ 0.8）", "L", lambda D, K, R, Q: D.cpos >= .8),
    ("hi20", "收盤創 20 日新高", "L", lambda D, K, R, Q: D.hi20),
    ("gap_up", "跳空漲（開盤 ＞ 昨天最高）", "L", lambda D, K, R, Q: D.gapU),
    ("run_up3", "連漲 ≥ 3 天", "L", lambda D, K, R, Q: D.runU >= 3),
    ("fgn_buy", "外資買超", "L", lambda D, K, R, Q: K["fgn"] > 0),
    ("fgn_3", "外資連買 ≥ 3 天", "L", lambda D, K, R, Q: K["fD"] >= 3),
    ("inv_buy", "投信買超", "L", lambda D, K, R, Q: K["inv"] > 0),
    ("inv_3", "投信連買 ≥ 3 天", "L", lambda D, K, R, Q: K["iD"] >= 3),
    ("inv_1st", "投信首日大買（第一天買、≥ 300 張）", "L", lambda D, K, R, Q: (K["iD"] == 1) & (K["inv"] >= 300)),
    ("f5_buy", "外資 5 日買超 ≥ 成交量 1%", "L", lambda D, K, R, Q: K["f5"] > 0),
    ("t5_buy", "投信 5 日買超 ≥ 成交量 1%", "L", lambda D, K, R, Q: K["t5"] > 0),
    ("mgn_dn", "融資減少", "L", lambda D, K, R, Q: K["mgn"] < K["mgnPrev"]),
    ("summer", "四季：盛夏", "L", lambda D, K, R, Q: Q["summer"] & ~Q["bad"]),
    ("rev_up", "營收年增 > 0", "L", lambda D, K, R, Q: R["yoy"] > 0),
    ("rev_y3", "營收連 3 月年增 > 20%", "L", lambda D, K, R, Q: R["y3"]),
    ("rev_new", "營收創 12 個月新高", "L", lambda D, K, R, Q: R["nh"]),

    ("ma_dn", "月線下彎", "S", lambda D, K, R, Q: D.s20 < 0),
    ("below", "跌破月線", "S", lambda D, K, R, Q: D.pos < 0),
    ("ma_bear", "均線空頭排列（5＜20＜60）", "S", lambda D, K, R, Q: (D.ma[5] < D.ma[20]) & (D.ma[20] < D.ma[60])),
    ("below_y", "跌破年線", "S", lambda D, K, R, Q: D.biasY < 0),
    ("loband", "貼下軌（位階 ≤ −8）", "S", lambda D, K, R, Q: D.pos <= -8),
    ("lo_open", "下軌外開（下通斜率 ≤ −3%）", "S", lambda D, K, R, Q: D.sL <= -3),
    ("chg_dn3", "當天跌 ≥ 3%", "S", lambda D, K, R, Q: D.chg <= -3),
    ("limit_dn", "跌 ≥ 9.5%（一價到底的不算）", "S", lambda D, K, R, Q: D.chg <= -9.5),
    ("close_lo", "收在低點（日內位置 ≤ 0.2）", "S", lambda D, K, R, Q: D.cpos <= .2),
    ("ush_long", "長上影（上影 ≥ 振幅一半）", "S", lambda D, K, R, Q: D.ush >= .5),
    ("lo20", "收盤創 20 日新低", "S", lambda D, K, R, Q: D.lo20),
    ("gap_dn", "跳空跌（開盤 ＜ 昨天最低）", "S", lambda D, K, R, Q: D.gapD),
    ("run_dn3", "連跌 ≥ 3 天", "S", lambda D, K, R, Q: D.runD >= 3),
    ("fgn_sell", "外資賣超", "S", lambda D, K, R, Q: K["fgn"] < 0),
    ("fgn_s3", "外資連賣 ≥ 3 天", "S", lambda D, K, R, Q: K["fD"] <= -3),
    ("inv_sell", "投信賣超", "S", lambda D, K, R, Q: K["inv"] < 0),
    ("inv_s3", "投信連賣 ≥ 3 天", "S", lambda D, K, R, Q: K["iD"] <= -3),
    ("f5_sell", "外資 5 日賣超 ≥ 成交量 1%", "S", lambda D, K, R, Q: K["f5"] < 0),
    ("t5_sell", "投信 5 日賣超 ≥ 成交量 1%", "S", lambda D, K, R, Q: K["t5"] < 0),
    ("mgn_up", "融資增加", "S", lambda D, K, R, Q: K["mgn"] > K["mgnPrev"]),
    ("fallwin", "四季：秋、冬、入秋警訊或空頭排列", "S", lambda D, K, R, Q: Q["vote"] < 0),
    ("rev_dn", "營收年增 ≤ 0", "S", lambda D, K, R, Q: R["yoy"] <= 0),

    ("squeeze", "擠壓（帶寬 < 10%）", "N", lambda D, K, R, Q: D.bw < 10),
    ("bopen", "開布林（帶寬變寬、前 10 日曾 ≤ 10%）", "N", lambda D, K, R, Q: (D.bwc >= .5) & (D.bwmin <= 10)),
    ("bias_hi", "乖離年線 > 20%", "N", lambda D, K, R, Q: D.biasY > 20),
    ("bias_lo", "乖離年線 < −20%", "N", lambda D, K, R, Q: D.biasY < -20),
    ("vol15", "帶量（均量比 ≥ 1.5）", "N", lambda D, K, R, Q: D.vr >= 1.5),
    ("vol3", "爆量（均量比 ≥ 3）", "N", lambda D, K, R, Q: D.vr >= 3),
    ("vol_low", "量縮（均量比 ≤ 0.7）", "N", lambda D, K, R, Q: D.vr <= .7),
    ("sr_hi", "券資比 ≥ 20%", "N", lambda D, K, R, Q: K["sr"] >= 20),
    ("amp5", "當天振幅 ≥ 5%", "N", lambda D, K, R, Q: D.amp >= 5),
    ("val5", "成交金額 ≥ 5 億", "N", lambda D, K, R, Q: D.val >= 5),
    ("mk_up", "大盤偏多（過半股票站上季線）", "N", lambda D, K, R, Q: np.broadcast_to(D.breadth > .5, D.C.shape)),
    ("mk_dn", "大盤偏空（沒過半）", "N", lambda D, K, R, Q: np.broadcast_to(D.breadth <= .5, D.C.shape)),
]
EX = {"d": (1, 60), "s": (2, 20), "t": (3, 100)}


def parse(code):
    """→ dict；看不懂就丟 ValueError"""
    code = (code or "").strip()
    if len(code) > 200 or not re.fullmatch(r"BT2\|[LS]\|(open|close)\|[a-z0-9.\-]+\|[a-z0-9_,]+", code):
        raise ValueError("代碼格式不對")
    _, side, entry, ex, cs = code.split("|")
    known = {c[0] for c in CONDS}
    cs = [c for c in cs.split(",") if c]
    if not cs or len(cs) > MAXC or len(set(cs)) != len(cs) or any(c not in known for c in cs):
        raise ValueError("條件要 1～%d 個，不能重複" % MAXC)
    o = dict(side=side, entry=entry, conds=sorted(cs, key=[c[0] for c in CONDS].index), d=None, s=None, t=None, m=None, r=None)
    for p in ex.split("."):
        m = re.fullmatch(r"([dstm])(\d{1,3})|r(\d{1,3})-(\d{1,2})", p)
        if not m:
            raise ValueError("出場條件看不懂")
        k = m.group(1) or "r"
        if o[k] is not None:
            raise ValueError("同一種出場條件只能有一個")
        if k == "r":
            a, b = int(m.group(3)), int(m.group(4))
            if not (3 <= a <= 100 and 2 <= b <= 30):
                raise ValueError("移動停利的數字超出範圍")
            o["r"] = (a, b)
        else:
            v = int(m.group(2))
            if k == "m" and v not in (5, 10, 20) or k in EX and not EX[k][0] <= v <= EX[k][1]:
                raise ValueError("出場條件的數字超出範圍")
            o[k] = v
    if o["d"] is None:
        raise ValueError("要有最多抱幾天")
    ex = ".".join(["d%d" % o["d"]] + ["%s%d" % (k, o[k]) for k in "stm" if o[k]] + (["r%d-%d" % o["r"]] if o["r"] else []))
    o["code"] = "BT2|%s|%s|%s|%s" % (side, entry, ex, ",".join(o["conds"]))
    o["id"] = hashlib.sha256(o["code"].encode()).hexdigest()[:12]
    return o


def rd(x, n=2):
    if isinstance(x, (float, np.floating)):
        return None if x != x or abs(x) == float("inf") else round(float(x), n)
    if isinstance(x, dict):
        return {str(k): rd(v, n) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [rd(v, n) for v in x]
    return x.item() if hasattr(x, "item") else x


def signals(D, conds):
    K, R = D.chip(), D.rev()
    v, Q = D.season()
    Q["vote"] = v
    F = {c[0]: c[3] for c in CONDS}
    m = D.base.copy()
    m[:, :D.first] = False
    m[:, D.last + 1:] = False
    with np.errstate(invalid="ignore"):
        for c in conds:
            m &= np.asarray(F[c](D, K, R, Q), bool)
    return m


def run(o, D=None):
    import bt_engine as E
    t0 = time.time()
    D = D or E.Data()
    kw = dict(side=o["side"], entry=o["entry"], stop_pct=o["s"], tp_pct=o["t"], ma=o["m"], trail=o["r"], maxd=o["d"])
    m = signals(D, o["conds"])
    J, I = np.nonzero(m.T)
    A = E.simulate(D, I, J, **kw)
    out = dict(code=o["code"], id=o["id"], side=o["side"], entry=o["entry"], conds=o["conds"], ex={k: o[k] for k in "dstmr"},
               days=int(D.last - D.first + 1), start=D.days[D.first], end=D.days[D.last], made=time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() + 28800)),
               signals=int(len(I)), sigdays=int(len(set(J.tolist()))), slip=.3, slots=10)
    R = E.no_repeat(A)
    out["miss"] = dict(limit=int((A["miss"] == 2).sum()), color=int((A["miss"] == 3).sum()), dup=int(A["ok"].sum() - len(R["I"])))
    if len(R["I"]) < 30:
        out["few"] = True
        out["n"] = int(len(R["I"]))
        return rd(out)
    Bm = E.Bench(D, o["entry"], o["d"])
    X = Bm.ex(R)
    hl = max(1, o["d"])
    out["all"] = E.stat(D, R, X, hl=hl)
    # 隨機對照：同一天從成交 ≥ 1 億的股票隨機抽 30 檔，同樣的進出場
    rng = np.random.default_rng(E.SEED)
    ci, cj = [], []
    for j in range(D.first, D.last + 1):
        b = np.nonzero(D.base[:, j])[0]
        if len(b):
            q = rng.choice(b, min(30, len(b)), replace=False)
            ci += q.tolist()
            cj += [j] * len(q)
    Rc = E.simulate(D, np.array(ci), np.array(cj), **kw)
    Rc = E.pick(Rc, Rc["ok"])
    Xc = Bm.ex(Rc)
    out["ctl"] = E.stat(D, Rc, Xc, hl=hl)
    out["vs"] = E.versus(R, X, Rc, Xc, hl)
    f = lambda k: E.stat(D, E.pick(R, k), X[k], hl=hl)
    out["pre"], out["post"] = f(R["J"] < D.split), f(R["J"] >= D.split)
    yr = np.array([D.days[j][:4] for j in R["J"]])
    out["year"] = {y: f(yr == y) for y in sorted(set(yr.tolist()))}
    bull = (D.breadth > .5)[R["J"]]
    out["bull"], out["bear"] = f(bull), f(~bull)
    nm = ["期滿", "停損", "停利", "均線", "移動停利"]
    net = R["ret"] - E.cost(R)
    out["how"] = [[nm[k], int((R["how"] == k).sum()), float(net[R["how"] == k].mean())] for k in range(5) if (R["how"] == k).any()]
    out["slip3"] = [[s, float((R["ret"] - E.cost(R, s)).mean())] for s in (0., .3, .5, 1.)]
    out["acc"] = E.account(D, R, sims=60, curve=True)
    a, p, q, v = out["all"], out["pre"], out["post"], out["vs"]
    ck = [a["net"] > 0, (a["ex"] or 0) > 0 and (a["t"] or 0) >= 3, (v["diff"] or 0) > 0 and (v["t"] or 0) >= 2,
          bool(p and p["net"] > 0 and (p["ex"] or 0) > 0 and (p["t"] or 0) >= 2), bool(q and (q["ex"] or 0) > 0)]
    out["ck"] = [bool(z) for z in ck]
    out["sec"] = round(time.time() - t0)
    return rd(out)


def conds_json():
    return dict(max=MAXC, conds=[[c[0], c[1], c[2]] for c in CONDS], ex={k: list(v) for k, v in EX.items()})


def index():
    """由結果檔重建清單（網頁「跑過的」），新的在前"""
    L = []
    for f in glob.glob(os.path.join(OUT, "*.json")):
        if os.path.basename(f) in ("conds.json", "index.json"):
            continue
        r = json.load(open(f, encoding="utf-8"))
        a = r.get("all") or {}
        L.append(dict(id=r["id"], code=r["code"], made=r["made"], n=a.get("n", r.get("n")), net=a.get("net"), t=a.get("t"),
                      cagr=(r.get("acc") or {}).get("cagr"), ok=all(r.get("ck") or [False])))
    L.sort(key=lambda x: x["made"], reverse=True)
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
        json.dump(L, f, ensure_ascii=False, separators=(",", ":"))


def main():
    if "--index" in sys.argv:
        return index()
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "conds.json"), "w", encoding="utf-8") as f:
        json.dump(conds_json(), f, ensure_ascii=False, separators=(",", ":"))
    if "--list" in sys.argv:
        return
    o = parse(sys.argv[1])
    r = run(o)
    with open(os.path.join(OUT, o["id"] + ".json"), "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, separators=(",", ":"))
    a = r.get("all") or {}
    index()
    print("::notice title=自己組合 %s::%s 筆數 %s 每筆淨 %s t %s 帳戶 %s（%s 秒）" % (o["id"], o["code"], a.get("n"), a.get("net"), a.get("t"), (r.get("acc") or {}).get("cagr"), r.get("sec")))


if __name__ == "__main__":
    main()
