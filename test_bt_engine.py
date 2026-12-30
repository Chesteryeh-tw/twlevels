#!/usr/bin/env python3
"""bt_engine／bt_custom 測試：①條件跟 bt_explore 逐檔逐日比 ②跌破月線出場跟 bt_check.walk 逐筆比 ③跳空停損、鎖死、停損先於停利 ④帳戶守恆、滑價單調 ⑤代碼檢查"""
import os
import sys
os.environ.setdefault("BT_END", "20261130")
import numpy as np
import backtest as B
import bt_engine as E
import bt_custom as U

bad = 0
def ck(n, ok, info=""):
    global bad
    bad += not ok
    print(("✓ " if ok else "✗ ") + n, info)

# ---- ③ 假資料
class F:
    pass
def fake(bars, pc=100.):
    d = F(); T = 60
    z = np.tile(np.array([[pc]]), (1, T)).astype(float)
    d.O, d.H, d.L, d.C = z.copy(), z + 1, z - 1, z.copy()
    for k, b in enumerate(bars):
        d.O[0, 5 + k], d.H[0, 5 + k], d.L[0, 5 + k], d.C[0, 5 + k] = b
    d.rO, d.rH, d.rL, d.rC = d.O, d.H, d.L, d.C
    d.K, d.T = np.ones((1, T)), T
    p = E.lag(d.rC); p[:, 0] = pc
    d.up_lim, d.dn_lim = E.limit_up(p), E.limit_dn(p)
    d.ma = {n: np.full((1, T), 50.) for n in (5, 10, 20)}
    return d
S = lambda d, **k: {a: (v[0] if isinstance(v, np.ndarray) else v) for a, v in E.simulate(d, [0], [4], **k).items()}
r = S(fake([(100, 101, 95, 96), (90, 92, 88, 91)]), stop_pct=8, maxd=10)
ck("開盤跳空跌破停損 → 用開盤價", r["how"] == 1 and r["px"] == 90 and r["x"] == 6, r["px"])
r = S(fake([(100, 101, 91, 96)]), stop_pct=8, maxd=10)
ck("盤中碰停損 → 停損價，當天出場", r["px"] == 92 and r["x"] == 5)
r = S(fake([(100, 120, 91, 96)]), stop_pct=8, tp_pct=10, maxd=10)
ck("同一天碰停損和停利 → 先算停損", r["how"] == 1)
r = S(fake([(100, 101, 99, 100), (90, 90, 90, 90), (81, 84, 80, 82)]), stop_pct=8, maxd=10)
ck("一價跌停賣不掉 → 下一個開盤", r["px"] == 81 and r["x"] == 7 and r["how"] == 1, (r["px"], r["x"]))
r = S(fake([(110, 110, 105, 108)]), maxd=5)
ck("開盤漲停買不到", r["miss"] == 2 and not r["ok"])
r = S(fake([(100, 101, 95, 96)]), entry="close", maxd=5)
ck("沒收紅 → 不買", r["miss"] == 3)
r = S(fake([(100, 103, 99, 102), (102, 104, 101, 103)]), entry="close", maxd=2)
ck("收紅用收盤價買、第 2 個交易日收盤賣", r["e"] == 102 and r["px"] == 103 and r["x"] == 6)
r = S(fake([(100, 109, 99, 105)]), side="S", stop_pct=8, maxd=5)
ck("做空：漲過停損價", r["px"] == 108 and abs(r["ret"] + 8) < 1e-9, r["ret"])
r = S(fake([(100, 101, 99, 100), (100, 109, 100, 108), (100, 101, 99, 100)]), trail=(5, 5), maxd=10)
ck("移動停利：收盤判斷、隔天開盤賣", r["how"] == 4 and r["x"] == 8, (r["how"], r["x"]))

# ---- ⑤ 代碼
for c in ("BT2|L|open|d20|upband;rm", "BT2|L|open|s8|upband", "BT2|L|open|d20|xx", "BT2|L|open|d99|upband", "BT2|L|open|d5|ma_up,above,ma_bull,above_y,upband,hi20", "BT2|L|open|d5|ma_up,ma_up", "$(ls)"):
    try:
        U.parse(c); ck("擋掉 " + c, False)
    except ValueError:
        ck("擋掉 " + c, True)
ck("順序不同是同一組", U.parse("BT2|L|open|m20.d20|upband,ma_up")["id"] == U.parse("BT2|L|open|d20.m20|ma_up,upband")["id"])
if "--quick" in sys.argv:
    sys.exit(bad > 0)

# ---- ① 條件
import bt_explore as X
D = E.Data(adjust=False)
conds, ev = X.evaluator()
key = [c[0] for c in conds]
mine = {c[0]: c[3] for c in U.CONDS}
K, R = D.chip(), D.rev(); v, Q = D.season(); Q["vote"] = v
with np.errstate(invalid="ignore"):
    M = {k: np.asarray(mine[k](D, K, R, Q), bool) for k in mine if k in key}
diff = {k: [0, 0] for k in M}
def collect(day, rows, bm, krows):
    j = D.ix[day]
    for code, mkt, base, d, fwd, i, st in rows:
        a = D.cx.get(code)
        if a is None or base["valE"] is None or base["valE"] < 1:
            continue
        b = ev(base, d, krows.get(code), st, i, code, day)
        for k in M:
            y = bool(b[key.index(k)])
            diff[k][0] += y
            diff[k][1] += y != bool(M[k][a, j])
s = B.PRESETS, B.NEED_CHIP, B.NEED_MA240
B.PRESETS, B.NEED_CHIP, B.NEED_MA240 = {}, set(), set()
B.run(limit_days=40, verbose=False, collect=collect)
B.PRESETS, B.NEED_CHIP, B.NEED_MA240 = s
w = {k: x for k, x in diff.items() if x[1] > max(2, .003 * x[0])}
ck("條件 %d 個跟 bt_explore 一致" % len(M), not w, w)
print("  零星差異", {k: x for k, x in diff.items() if x[1]})

# ---- ② 跌破月線出場
import bt_check as H
D = E.Data()
n = same = 0; ex = []
def col2(day, rows, bm, krows):
    global n, same
    j = D.ix[day]
    L = [(D.cx[r[0]], r) for r in rows if r[0] in D.cx and B.passes(H.B4, r[2], r[3], None)]
    if not L:
        return
    A = E.simulate(D, [a for a, _ in L], [j] * len(L), ma=20, maxd=20)
    for q, (a, r) in enumerate(L):
        w = H.walk(r[6], r[5], ("MA", 20))
        if w is None or w["nofill"] or not A["ok"][q] or A["how"][q] == 0:      # 期滿：舊的隔天開盤賣、新的當天收盤賣，不比
            continue
        n += 1
        ok = abs(w["retx"] - A["ret"][q]) < .02
        same += ok
        if not ok and len(ex) < 4:
            ex.append((r[0], day, round(w["retx"], 2), round(float(A["ret"][q]), 2)))
B.PRESETS, B.NEED_CHIP, B.NEED_MA240 = {}, set(), set()
B.run(limit_days=120, verbose=False, collect=col2)
B.PRESETS, B.NEED_CHIP, B.NEED_MA240 = s
ck("跌破月線出場跟 bt_check 逐筆一致 ≥ 95%%（%d 筆；月線一個用原始價、一個用還原價，會有少數不同）" % n, n > 100 and same >= .95 * n, (same, ex))

# ---- ④ 帳戶
o = U.parse("BT2|L|open|d10.s8|upband")
J, I = np.nonzero(U.signals(D, o["conds"]).T)
R1 = E.no_repeat(E.simulate(D, I, J, stop_pct=8, maxd=10))
a = [E.account(D, R1, sims=20, slip=s) for s in (0, .3, .5)]
ck("帳戶守恆：持股不超過 10 檔、現金不為負", all(x["ok"] for x in a))
ck("滑價越高越差", a[0]["cagr"][1] > a[1]["cagr"][1] > a[2]["cagr"][1], [x["cagr"][1] for x in a])
g = [(i, x, y) for i, x, y in zip(R1["I"], R1["a"], R1["x"])]
g.sort()
ck("同一檔不重複持有", all(not (p[0] == q[0] and q[1] <= p[2]) for p, q in zip(g, g[1:])))
print("全部通過" if not bad else "有 %d 項沒過" % bad)
sys.exit(bad > 0)
