#!/usr/bin/env python3
"""公司簡稱、產業別、殖利率、本益比、股價淨值比（2026-12-22，四季頁的「春」要殖利率、族群要產業別）。

來源：官方 OpenAPI（政府資料開放授權），一天一次、四個請求；被擋就停，沿用上一次的檔。
  上市  openapi.twse.com.tw  opendata/t187ap03_L（公司基本資料）、exchangeReport/BWIBBU_ALL（本益比、殖利率、淨值比）
  上櫃  www.tpex.org.tw      mopsfin_t187ap03_O、tpex_mainboard_peratio_analysis
輸出 data/company.json {"date": 殖利率資料日, "c": {代號: [簡稱, 產業別, 殖利率%, 本益比, 淨值比]}}
  這次沒出現的代號（下市、資料暫缺）保留舊的簡稱與產業別，殖利率等三欄清成 null。
產業別是證交所、櫃買的官方分類（水泥、半導體…），不是 AI、散熱這種題材分類。

用法：python company_fetch.py          抓、寫檔
      python company_fetch.py --tpex   只抓上櫃（容器連不到證交所，測解析用），不寫檔
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

UA = "twlevels-company (GitHub Actions; daily; https://github.com/Chesteryeh-tw/twlevels)"
OUT = os.path.join("data", "company.json")
T = "https://openapi.twse.com.tw/v1/"
O = "https://www.tpex.org.tw/openapi/v1/"
IND = {"01": "水泥", "02": "食品", "03": "塑膠", "04": "紡織纖維", "05": "電機機械", "06": "電器電纜", "08": "玻璃陶瓷",
       "09": "造紙", "10": "鋼鐵", "11": "橡膠", "12": "汽車", "14": "建材營造", "15": "航運", "16": "觀光餐旅",
       "17": "金融保險", "18": "貿易百貨", "20": "其他", "21": "化學", "22": "生技醫療", "23": "油電燃氣", "24": "半導體",
       "25": "電腦週邊", "26": "光電", "27": "通信網路", "28": "電子零組件", "29": "電子通路", "30": "資訊服務",
       "31": "其他電子", "32": "文化創意", "33": "農業科技", "34": "電子商務", "35": "綠能環保", "36": "數位雲端",
       "37": "運動休閒", "38": "居家生活", "80": "管理股票", "91": "存託憑證"}


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read().decode("utf-8-sig")
    if body.lstrip().startswith("<"):
        raise RuntimeError("回的是網頁，不是資料")
    j = json.loads(body)
    if not isinstance(j, list) or not j:
        raise RuntimeError("沒有資料列")
    return j


def pick(r, *ks):
    for k in ks:
        if r.get(k) not in (None, ""):
            return str(r[k]).strip()
    return ""


def num(s):
    try:
        return float(str(s).replace(",", ""))
    except ValueError:
        return None


def iso(s):
    s = "".join(ch for ch in str(s) if ch.isdigit())
    if len(s) == 7:
        s = str(int(s[:3]) + 1911) + s[3:]
    return "%s-%s-%s" % (s[:4], s[4:6], s[6:8]) if len(s) == 8 else ""


def basics(url):
    out = {}
    for r in get(url):
        c = pick(r, "公司代號", "SecuritiesCompanyCode")
        ind = pick(r, "產業別", "SecuritiesIndustryCode")
        if c:
            out[c] = (pick(r, "公司簡稱", "CompanyAbbreviation"), IND.get(ind.zfill(2), ind))
    return out


def ratios(url):
    out, d = {}, ""
    for r in get(url):
        c = pick(r, "Code", "SecuritiesCompanyCode")
        d = d or iso(pick(r, "Date"))
        if c:
            out[c] = (pick(r, "Name", "CompanyName"), num(pick(r, "DividendYield", "YieldRatio")),
                      num(pick(r, "PEratio", "PriceEarningRatio")), num(pick(r, "PBratio", "PriceBookRatio")))
    return out, d


def main():
    tpex_only = "--tpex" in sys.argv
    try:
        old = json.load(open(OUT, encoding="utf-8"))
    except Exception:
        old = {"date": "", "c": {}}
    B, R, date, bad = {}, {}, "", []
    jobs = [("上櫃基本", basics, O + "mopsfin_t187ap03_O"), ("上櫃殖利率", ratios, O + "tpex_mainboard_peratio_analysis")]
    if not tpex_only:
        jobs += [("上市基本", basics, T + "opendata/t187ap03_L"), ("上市殖利率", ratios, T + "exchangeReport/BWIBBU_ALL")]
    got = {}
    for name, fn, url in jobs:
        try:
            x = fn(url)
            if fn is ratios:
                R.update(x[0])
                date = max(date, x[1])
                got[name] = len(x[0])
            else:
                B.update(x)
                got[name] = len(x)
        except Exception as e:
            bad.append(name)
            print("::warning::%s 失敗：%s" % (name, str(e)[:150]))
        time.sleep(2)
    # 殖利率少了一個市場就沿用那個市場的舊值，避免整批變空
    keep_ratio = any("殖利率" in b for b in bad)
    c = {}
    for k in set(old["c"]) | set(B) | set(R):
        o = old["c"].get(k, ["", "", None, None, None])
        nm = (B.get(k) or ("", ""))[0] or (R.get(k) or ("",))[0] or o[0]
        ind = (B.get(k) or ("", ""))[1] or o[1]
        rt = list(R[k][1:]) if k in R else (o[2:5] if keep_ratio else [None, None, None])
        c[k] = [nm, ind] + rt
    unk = sorted({v[1] for v in c.values() if v[1].isdigit()})
    print("::notice::公司資料 %s：%s；共 %d 檔、有殖利率 %d、沒對到的產業代碼 %s" % (
        date, got, len(c), sum(1 for v in c.values() if v[2] is not None), unk))
    if tpex_only:
        print([(k, c[k]) for k in ("5483", "6488", "8069", "3105", "5347") if k in c])
        return
    if not got:
        sys.exit(1)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"date": date or old["date"], "c": dict(sorted(c.items()))}, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
