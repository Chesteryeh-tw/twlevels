#!/usr/bin/env python3
"""把回測標籤濃縮成 data/bt_tags.json，讓主站在選股當下就看得到「反指標」。

判準完全沿用 btreport.auto_tag()，不另寫一套 —— 報告和主站的標籤永遠一致。
每次 finmind.yml 跑完 backtest.py → btreport.py 之後跑這支。
"""
import json, os
import btreport as R

def main(src="backtest.json", dst=os.path.join("data", "bt_tags.json")):
    with open(src, encoding="utf-8") as fh:
        d = json.load(fh)
    out = {"days": d.get("days"), "from": d.get("from"), "to": d.get("to"), "tags": {}}
    for r in d.get("rows", []):
        k = r.get("key")
        is_ctl = k in getattr(R, "CONTROL", set()) or str(k).startswith("rnd")
        if is_ctl:
            continue
        tag, css, h, why, net = R.auto_tag(r, False)
        x = (r.get("h") or {}).get(h) or {}
        out["tags"][k] = {"name": r.get("name"), "side": r.get("side"), "tag": tag, "cls": css,
                          "h": h, "t": x.get("t"), "excess": x.get("excess"),
                          "net": net, "net_d": R.net_daily(r, h) if net is not None else None, "why": why,
                          # 2026-10-26 加給「事件」頁：照方向的勝率、賺賠比、最大回落、筆數
                          "win": x.get("win_dir"), "payoff": x.get("payoff"),
                          "mdd": x.get("mdd"), "n": x.get("n"),
                          "avg_picks": r.get("avg_picks"),
                          # 2026-12-29：每個持有期照方向的 [超額, t, 淨]，「未達標準」才看得出為什麼
                          "hz": {q: [R.sgn(r["side"]) * v["excess"], None if v.get("t") is None else R.sgn(r["side"]) * v["t"],
                                     R.sgn(r["side"]) * v["mean"] - R.cost(r["side"], q),
                                     # 12-30：後面三個是 每天平均的超額（t 值用的就是它）、勝率、筆數
                                     None if v.get("excess_d") is None else R.sgn(r["side"]) * v["excess_d"], v.get("win_dir"), v.get("n")]
                                 for q, v in (r.get("h") or {}).items() if v and v.get("excess") is not None and q in R.COST}}
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    print("bt_tags：%d 個情境（%s 天）" % (len(out["tags"]), out["days"]))

if __name__ == "__main__":
    main()
