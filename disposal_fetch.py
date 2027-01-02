#!/usr/bin/env python3
"""注意股、處置股公告（官方 OpenAPI，政府資料開放授權，可公開）→ data/disposal/（2026-12-19，使用者 12-18 要每天自動抓）。

來源（都是官方 OpenAPI，不用 www 網頁）：
  上市注意  https://www.twse.com.tw/rwd/zh/announcement/notice（官方歷史查詢，每次查最近 14 天，只送 1 次）
            2027-01-02 前用 openapi 的 announcement/notice，它只給當天、晚上又清成空白，12-22～12-31 上市注意全漏，改掉
  上市處置  https://openapi.twse.com.tw/v1/announcement/punish
  上櫃注意  https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information
  上櫃處置  https://www.tpex.org.tw/openapi/v1/tpex_disposal_information
每支只給最近幾天，所以每天跑、累積起來；重疊的日子用主鍵去重，漏跑一兩天下次會補到。
處置的撮合間隔一律讀每筆公告文字（「約每 N 分鐘撮合一次」），不寫死（研究_EP86與處置股 第 3 節）。
出關日用公告的起訖日；2026-12-18 起處置可以提前終止，提前終止公告這裡還沒抓（網站標「以官方公告為準」）。

輸出（都可公開，只有官方公告內容）：
  data/disposal/attention.csv   日期、市場、代號、名稱、注意交易資訊
  data/disposal/disposal.csv    公布日、市場、代號、名稱、起日、迄日、處置原因、撮合分鐘、處置措施全文
  data/disposal/events.json     網站用：{"updated", "attn": {代號: [日期...]}, "disp": {代號: [[起, 迄, 撮合分鐘, 公布日, 原因], ...]}}
                                同一檔重疊或相連的處置期間合併成一段（撮合取最長、原因串起來）
遇到網頁、驗證頁或 401／403／429 就停止該來源，不換位址、不偽裝。

用法：
  python disposal_fetch.py           抓四個來源、合併、寫檔
  python disposal_fetch.py --probe   只印每個來源的欄位名稱與第一筆（::notice::），不寫檔
"""
import csv
import datetime as dt
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request

OUT = os.path.join("data", "disposal")
ATTN = os.path.join(OUT, "attention.csv")
DISP = os.path.join(OUT, "disposal.csv")
EVENTS = os.path.join(OUT, "events.json")
UA = "twlevels-disposal (GitHub Actions; once a day; https://github.com/Chesteryeh-tw/twlevels)"
SOURCES = [
    ("attn", "上市", "TWSE_NOTICE_14D"),
    ("disp", "上市", "https://openapi.twse.com.tw/v1/announcement/punish"),
    ("attn", "上櫃", "https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information"),
    ("disp", "上櫃", "https://www.tpex.org.tw/openapi/v1/tpex_disposal_information"),
]
STOP_HTTP = {401, 403, 407, 429, 451}
A_HEAD = ["date", "market", "code", "name", "info"]
D_HEAD = ["announced", "market", "code", "name", "start", "end", "reason", "kind", "match_min", "measure"]

K_CODE = ("Code", "SecuritiesCompanyCode", "證券代號", "StockNo")
K_NAME = ("Name", "CompanyName", "證券名稱", "StockName")
K_DATE = ("Date", "公布日期", "日期", "AnnouncementDate")
K_PERIOD = ("DispositionPeriod", "處置起迄時間", "處置起訖時間", "處置期間")
K_REASON = ("ReasonsOfDisposition", "DispositionReasons", "處置條件", "處置原因")
K_MEASURE = ("Detail", "DisposalCondition", "處置內容", "DispositionMeasures", "處置措施")
K_KIND = ("DispositionMeasures", "處置措施")
K_INFO = ("TradingInfoForAttention", "TradingInformation", "注意交易資訊", "TradingInfo")


class Blocked(Exception):
    pass


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            if r.geturl().split("?")[0] != url.split("?")[0]:
                raise Blocked("被重新導向到 %s" % r.geturl()[:80])
            body = r.read().decode("utf-8-sig")
    except urllib.error.HTTPError as e:
        if e.code in STOP_HTTP:
            raise Blocked("HTTP %d" % e.code)
        raise
    s = body.lstrip()
    if s.startswith("<") or "安全性考量" in s[:500]:
        raise Blocked("回的是網頁，不是資料")
    return json.loads(body)


def twse_notice(days):
    """上市注意：官方歷史查詢頁查最近幾天（跟 disposal_hist.py 同一個網址與解析）。"""
    import disposal_hist as H
    b = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    rows, _ = H.fetch_month("attn", "上市", b - dt.timedelta(days=days), b, H.TWSE_CAND["attn"][0])
    return [r for r in rows if r.get("證券代號")]


def pick(r, keys):
    for k in keys:
        if k in r and r[k] is not None and str(r[k]).strip() != "":
            return str(r[k]).strip()
    return ""


def roc(s):
    """'1151218'、'115/12/18'、'115年12月18日'、'2026-12-18' → '2026-12-18'；看不懂回空字串。"""
    s = (s or "").strip()
    m = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"^(\d{2,3})\D?(\d{2})\D?(\d{2})\D?$", s) or re.match(r"^(\d{2,3})年(\d{1,2})月(\d{1,2})日$", s)
        if not m:
            return ""
        y, mo, d = int(m.group(1)) + 1911, int(m.group(2)), int(m.group(3))
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return ""


def period(s, text=""):
    """'1151221~1151228'、'115/12/21~115/12/28' → (起, 迄)；欄位沒有就從全文「(115年12月21日至115年12月28日)」找。"""
    parts = re.split(r"\s*[~～至\-－]\s*", (s or "").strip()) if s else []
    if len(parts) == 2 and roc(parts[0]) and roc(parts[1]):
        return roc(parts[0]), roc(parts[1])
    m = re.search(r"(\d{2,3}年\d{1,2}月\d{1,2}日)\s*至\s*(\d{2,3}年\d{1,2}月\d{1,2}日)", text or "")
    if m:
        return roc(m.group(1)), roc(m.group(2))
    return "", ""


CN = {"零": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def cn_num(s):
    """'5'、'２０'、'五'、'二十'、'四十五'、'十' → 整數；看不懂回 None。"""
    s = unicodedata.normalize("NFKC", s or "").strip()
    if s.isdigit():
        return int(s)
    if not s or any(ch not in CN and ch != "十" for ch in s):
        return None
    if "十" in s:
        a, _, b = s.partition("十")
        return (CN[a] if a else 1) * 10 + (CN[b] if b else 0)
    return CN.get(s)


def match_min(text):
    t = unicodedata.normalize("NFKC", text or "")
    m = re.search(r"每\s*([0-9零一二兩三四五六七八九十]+)\s*分鐘", t)
    return cn_num(m.group(1)) if m else None


def kind_of(r, text):
    k = pick(r, K_KIND)
    if re.fullmatch(r"第.{1,3}次處置", k):
        return k
    m = re.search(r"第[0-9一二三四五六七八九十]+次處置", unicodedata.normalize("NFKC", text or ""))
    return m.group(0) if m else ""


def clean_text(s):
    return re.sub(r"\s+", " ", re.sub(r"<br\s*/?>", " ", s or "")).strip()


def read_csv(path, head):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    return [{k: r.get(k, "") for k in head} for r in rows]


def write_csv(path, head, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=head, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())
    os.replace(tmp, path)


def parse(kind, market, rows):
    out, bad = [], 0
    for r in rows if isinstance(rows, list) else []:
        code = pick(r, K_CODE)
        name = pick(r, K_NAME)
        if not code and not name:
            continue                    # 證交所沒有公告的日子回一筆空白列（例：2026-12-19 週六）
        if kind == "attn":
            d = roc(pick(r, K_DATE))
            if not code or not d:
                bad += 1
                continue
            out.append(dict(date=d, market=market, code=code, name=name, info=clean_text(pick(r, K_INFO))))
        else:
            measure = clean_text(pick(r, K_MEASURE))
            a = roc(pick(r, K_DATE))
            s, e = period(pick(r, K_PERIOD), measure)
            if not code or not s or not e:
                bad += 1
                continue
            mm = match_min(measure)
            out.append(dict(announced=a, market=market, code=code, name=name, start=s, end=e,
                            reason=clean_text(pick(r, K_REASON)), kind=kind_of(r, measure),
                            match_min="" if mm is None else str(mm),
                            measure=measure))
    return out, bad


def merge_periods(disp):
    """同一檔的處置期間：重疊或相連（下一段起日 ≤ 上一段迄日的隔天）合併。"""
    by = {}
    for r in disp:
        by.setdefault(r["code"], []).append(r)
    res = {}
    for code, rs in by.items():
        rs.sort(key=lambda x: (x["start"], x["end"]))
        segs = []
        for r in rs:
            mm = int(r["match_min"]) if r["match_min"] else None
            if segs:
                last = segs[-1]
                nxt = (dt.date.fromisoformat(last[1]) + dt.timedelta(days=1)).isoformat()
                if r["start"] <= nxt:
                    last[1] = max(last[1], r["end"])
                    if mm is not None:
                        last[2] = mm if last[2] is None else max(last[2], mm)
                    if r["reason"] and r["reason"] not in last[4]:
                        last[4] = (last[4] + "；" + r["reason"]).strip("；")
                    continue
            segs.append([r["start"], r["end"], mm, r["announced"], r["reason"]])
        res[code] = segs
    return res


def main():
    probe = "--probe" in sys.argv
    got = {"attn": [], "disp": []}
    problems = []
    for kind, market, url in SOURCES:
        try:
            j = twse_notice(14) if url == "TWSE_NOTICE_14D" else get(url)
        except Blocked as e:
            problems.append("%s%s 被擋（%s），已停止這個來源" % (market, "注意" if kind == "attn" else "處置", e))
            continue
        except Exception as e:
            problems.append("%s%s 取得失敗：%s" % (market, "注意" if kind == "attn" else "處置", str(e)[:120]))
            continue
        finally:
            time.sleep(1.5)
        if probe:
            first = j[0] if isinstance(j, list) and j else j
            print("::notice::probe %s%s：%s 筆；欄位 %s；第一筆 %s" % (
                market, kind, len(j) if isinstance(j, list) else "非清單",
                list(first.keys()) if isinstance(first, dict) else type(first).__name__,
                json.dumps(first, ensure_ascii=False)[:600]))
        rows, bad = parse(kind, market, j)
        if not isinstance(j, list):
            problems.append("%s%s 回傳不是清單" % (market, kind))
        elif bad and not rows:
            problems.append("%s%s 有 %d 筆但一筆都解析不了（欄位名稱可能變了）" % (market, kind, len(j)))
        elif bad:
            problems.append("%s%s 有 %d 筆解析不了" % (market, kind, bad))
        got[kind] += rows
        if probe and rows:
            print("::notice::probe 解析後 %s%s 第一筆：%s" % (market, kind, json.dumps(rows[0], ensure_ascii=False)[:400]))
            if kind == "disp":
                for x in rows[:8]:
                    i = x["measure"].find("分鐘")
                    print("::notice::probe 撮合 %s %s %s：%s｜%s" % (market, x["code"], x["kind"], x["match_min"] or "沒抓到",
                                                                x["measure"][max(0, i - 40):i + 10] if i >= 0 else "全文沒有「分鐘」"))
    for p in problems:
        print("::warning::注意處置：" + p)
    if probe:
        return
    save(got, problems)
    if not got["attn"] and not got["disp"]:
        sys.exit(1)


def save(got, problems):
    """把這次取得的注意、處置併進 CSV（主鍵去重），重建 events.json。disposal_hist.py 也用這個。"""
    os.makedirs(OUT, exist_ok=True)
    attn = {(r["date"], r["market"], r["code"]): r for r in read_csv(ATTN, A_HEAD)}
    n0 = len(attn)
    for r in got["attn"]:
        attn[(r["date"], r["market"], r["code"])] = r
    disp = {(r["market"], r["code"], r["start"], r["announced"]): r for r in read_csv(DISP, D_HEAD)}
    m0 = len(disp)
    for r in got["disp"]:
        disp[(r["market"], r["code"], r["start"], r["announced"])] = r
    arows = sorted(attn.values(), key=lambda r: (r["date"], r["market"], r["code"]))
    drows = sorted(disp.values(), key=lambda r: (r["start"], r["market"], r["code"], r["announced"]))
    write_csv(ATTN, A_HEAD, arows)
    write_csv(DISP, D_HEAD, drows)

    by_attn = {}
    for r in arows:
        by_attn.setdefault(r["code"], []).append(r["date"])
    # 哪個市場好幾天沒有注意股就叫出來（12-22～12-31 上市全漏、沒人發現；平常兩市每天都有十幾檔）
    for m in ("上市", "上櫃"):
        last = max([r["date"] for r in arows if r["market"] == m] or [""])
        other = sorted({r["date"] for r in arows if r["date"] > last})
        if len(other) >= 2:
            print("::error title=注意股漏抓::%s 最新只到 %s，另一個市場已經有 %s" % (m, last, "、".join(other[-3:])))
    ev = dict(updated=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).strftime("%Y-%m-%d %H:%M"),
              note="官方 OpenAPI 每日累積；處置迄日以公告為準，2026-12-18 起可提前終止（提前終止公告尚未串接）",
              since=min([r["date"] for r in arows] + [r["start"] for r in drows] or [""]),
              attn={c: sorted(set(v)) for c, v in by_attn.items()},
              disp=merge_periods(drows))
    tmp = EVENTS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ev, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, EVENTS)
    print("::notice::注意處置：注意 %d 筆（新增 %d）、處置 %d 筆（新增 %d）；本次取得注意 %d、處置 %d%s" % (
        len(arows), len(arows) - n0, len(drows), len(drows) - m0, len(got["attn"]), len(got["disp"]),
        "；問題 %d 項" % len(problems) if problems else ""))


if __name__ == "__main__":
    main()
