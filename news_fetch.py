#!/usr/bin/env python3
"""每日重大訊息、停資停券預告 → data/news/news.csv（2027-01-02；使用者要看板加庫藏股等事件）。

來源：官方 OpenAPI（政府資料開放授權，可公開），一天一次、四個請求；被擋就停，不換位址。
  重大訊息  上市 opendata/t187ap04_L          上櫃 mopsfin_t187ap04_O
  停資停券  上市 exchangeReport/BFI84U        上櫃 tpex_margin_trading_term（上櫃不給原因）
官方只給最新一批 → 每天累積，以「市場＋代號＋發言日期時間＋主旨」去重。只留下面幾類，其他（董監異動、自結比率…）不存：
  buy   庫藏股（決議買回、買到一定量、執行完畢）     日期＝發言日
  conf  法人說明會（自己開的）                      日期＝開會日，所以會先出現在「即將發生」
  confi 受邀參加券商的法說、論壇（常重複，只列清單、不畫在 K 線上）
  cover 停券（起日前融券要回補）                    日期＝停券起日
  news  現金增資、可轉債、私募、減資、併購、暫停交易、退票、重整、資安、火災停工等
分類只看主旨的字，可能漏或誤分；畫面顯示原主旨，以公告原文為準。
data/news/manual.csv＝人工補登的舊事件（官方只給當天，以前的抓不到），每筆附來源。

用法：python news_fetch.py            抓、寫檔
      python news_fetch.py --tpex     只抓上櫃並印出來，不寫檔（容器連不到證交所，測解析用）
"""
import csv
import html
import os
import re
import sys
import time

import disposal_fetch as D
import insider_fetch as I

DIR = os.path.join("data", "news")
OUT, MANUAL = os.path.join(DIR, "news.csv"), os.path.join(DIR, "manual.csv")
COLS = ["date", "kind", "code", "text", "said", "time", "market", "title"]
MSG = [("上市", "https://openapi.twse.com.tw/v1/opendata/t187ap04_L"),
       ("上櫃", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O")]
COV = [("上市", "https://openapi.twse.com.tw/v1/exchangeReport/BFI84U"),
       ("上櫃", "https://www.tpex.org.tw/openapi/v1/tpex_margin_trading_term")]
CONF = re.compile(r"法人說明會|法說會|投資人說明會|業績說明會|營運說明會")
BUY = re.compile(r"庫藏股|買回.{0,6}(股份|普通股)|買回股份")
NOT_BUY = re.compile(r"轉讓|註銷|員工認購|認股基準|限制員工")      # 庫藏股賣給員工、註銷，不是進場買
NEWS = [("暫停交易", r"暫停交易|停止買賣"), ("恢復交易", r"恢復交易"), ("退票", r"退票|拒絕往來"), ("重整破產", r"重整|破產"),
        ("資安", r"資通安全|資安|網路攻擊|駭客"), ("災害停工", r"火災|爆炸|停工|嚴重減產"), ("搜索", r"搜索|檢調"),
        ("減資", r"減資"), ("可轉債", r"轉換公司債"), ("現金增資", r"現金增資"), ("私募", r"私募"),
        ("併購", r"公開收購|合併案|吸收合併|股份轉換|收購.{0,12}(股權|股份)|併購")]
NOISE = re.compile(r"合併(營收|財務|財報)|子公司.{0,30}(現金增資|減資)|收足|募集期間|受託|專戶|付息|停止轉換|換發")


def clean(s):
    return re.sub(r"\s+", "", html.unescape(str(s or "")))


def lots(s):
    n = I.qty(s)
    return "%s 張" % format(n // 1000, ",") if n >= 1000 else "%d 股" % n


def field(body, name):
    m = re.search(r"\d+\.\s*" + name + r"[^:：\n]*[:：]\s*([^\n\r]+)", body)
    return m.group(1).strip() if m else ""


def classify(title, body):
    """回傳 (類別, 事件日或空字串, 顯示文字) 或 None。"""
    t = clean(title)
    if CONF.search(t):
        d = re.search(r"說明會之?日期[:：]\s*(\d{2,3}/\d{1,2}/\d{1,2})", body) or re.search(r"(\d{2,3}[/年]\d{1,2}[/月]\d{1,2})日?", t)
        day = iso2(d.group(1)) if d else ""
        hm = re.search(r"時間[:：]\s*(\d{1,2})\s*[時:：]\s*(\d{1,2})?", body)
        inv = bool(re.search(r"受邀|應邀|獲邀|邀請參加", t + clean(body)[:400]))
        txt = ("受邀法說（券商場）" if inv else "法說會") + (" %d:%02d" % (int(hm.group(1)), int(hm.group(2) or 0)) if hm else "")
        return ("confi" if inv else "conf"), day, txt
    if BUY.search(t) and not NOT_BUY.search(t):
        per, px = field(body, "預定買回之期間"), field(body, "買回區間價格")
        q = field(body, "預定買回之數量")
        if re.search(r"執行完畢|執行情形|期間屆滿|執行結果", t) or "本次已買回股份數量" in body:
            a, b = field(body, "本次已買回股份數量"), field(body, "原預定買回之數量")
            return "buy", "", "庫藏股買完 %s%s" % (lots(a) if a else "", "（原訂 %s）" % lots(b) if b else "")
        if re.search(r"累積達|三億元|百分之二", t):
            a = field(body, r"本次買回股份數量\(股\)")
            return "buy", "", "庫藏股已買 %s" % (lots(a) if a else "達公告門檻")
        if q or per:
            p = [iso2(x) for x in re.split(r"[~～至]", per)][:2]
            per = "，%s～%s" % tuple(x[5:].replace("-", "/") for x in p) if len(p) == 2 and all(p) else ""
            m = re.search(r"([\d.,]+)\s*元?\s*[~～至]\s*([\d.,]+)", px)
            return "buy", "", "宣布買庫藏股 %s%s%s" % (lots(q), "，%g～%g 元" % tuple(float(x.replace(",", "")) for x in m.groups()) if m else "", per)
        return "buy", "", "庫藏股：" + t[:30]
    if NOISE.search(t):
        return None
    for name, pat in NEWS:
        if re.search(pat, t):
            return "news", "", "%s：%s" % (name, re.sub(r"^(公告)?本公司之?", "", t)[:36])
    return None


def iso2(s):
    m = re.search(r"(\d{2,3})[/年](\d{1,2})[/月](\d{1,2})", str(s))
    return "%d-%02d-%02d" % (int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3))) if m else ""


def messages(j, market):
    out, n = [], 0
    for r in j:
        code, said, title = I.pick(r, "公司代號", "SecuritiesCompanyCode"), I.iso(I.pick(r, "發言日期")), I.pick(r, "主旨")
        if not code or not said or not title:
            continue
        n += 1
        k = classify(title, html.unescape(I.pick(r, "說明")))
        if k:
            out.append(dict(date=k[1] or said, kind=k[0], code=code, text=k[2], said=said, time=I.pick(r, "發言時間").zfill(6),
                            market=market, title=clean(title)[:120]))
    return out, n


def covers(j, market):
    out, n = [], 0
    for r in j:
        code = I.pick(r, "Code", "SecuritiesCompanyCode")
        s, e = I.iso(I.pick(r, "StartDate", "ShortSaleSuspensionStartDate")), I.iso(I.pick(r, "EndDate", "ShortSaleSuspensionEndDate"))
        if not code or not s:
            continue
        n += 1
        why = I.pick(r, "Reason")
        out.append(dict(date=s, kind="cover", code=code, text="停券至 %s%s，融券要先回補" % (e[5:].replace("-", "/"), "（%s）" % why if why else ""),
                        said=s, time="", market=market, title=""))
    return out, n


def load(path=OUT):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def rows():
    """給 events_build.py 用：每天累積的＋人工補登的。"""
    return load() + load(MANUAL)


def main():
    only, bad = "--tpex" in sys.argv, 0
    key = lambda r: (r["market"], r["code"], r["kind"], r["said"], r["time"], r["title"])
    acc = {key(r): r for r in load()}
    for src, parse, label in ((MSG, messages, "重大訊息"), (COV, covers, "停資停券")):
        for market, url in src:
            if only and market == "上市":
                continue
            try:
                j = D.get(url)
                new, n = parse(j, market) if isinstance(j, list) else ([], 0)
                if j and not n:
                    raise RuntimeError("有 %d 筆但一筆都解析不了，欄位可能改了：%s" % (len(j), list(j[0])[:6]))
            except Exception as e:
                bad += 1
                print("::warning::%s %s 失敗：%s" % (label, market, str(e)[:150]))
                continue
            if only:
                for r in new:
                    print(r["date"], r["kind"], r["code"], r["text"], "｜", r["title"][:40])
                continue
            for r in new:
                acc[key(r)] = r
            cnt = {}
            for r in new:
                cnt[r["kind"]] = cnt.get(r["kind"], 0) + 1
            print("::notice::%s %s：官方 %d 筆，留 %s" % (label, market, n, cnt or 0))
            time.sleep(2)
    if only:
        return
    if bad == len(MSG) + len(COV):
        sys.exit(1)
    os.makedirs(DIR, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(sorted(acc.values(), key=lambda r: (r["said"], r["time"], r["market"], r["code"], r["kind"])))
    print("重大訊息累積 %d 筆" % len(acc))


if __name__ == "__main__":
    main()
