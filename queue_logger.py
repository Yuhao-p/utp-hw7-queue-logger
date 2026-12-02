#!/usr/bin/env python3
"""
HW7 排隊紀錄小工具（CIE 7021 UTP）
每隔固定時間抓一次線上叫號資料，存成CSV。只用Python內建套件，不用另外安裝。

資料來源
  hrs     : 台北市戶政櫃檯叫號進度（台北市政府官方網頁）
            https://cloud.taipei/web_hrs_getIframeContent
  sushiro : 台灣壽司郎候位資訊（非官方網站holey.cc，資料轉自壽司郎系統）
            https://holey.cc/Sushiro

用法（在Terminal裡，先cd到這個檔案所在的資料夾）
  列出可選的戶所或壽司郎門市：
    python3 queue_logger.py hrs --list
    python3 queue_logger.py sushiro --list

  開始紀錄（例：大同區戶所，每60秒一筆，記60分鐘）：
    caffeinate -i python3 queue_logger.py hrs --office 大同區 --interval 60 --minutes 60

  開始紀錄（例：壽司郎台北公館店，門市代號17）：
    caffeinate -i python3 queue_logger.py sushiro --store 17 --interval 60 --minutes 60

  開始紀錄（例：台北市全部壽司郎門市）：
    caffeinate -i python3 queue_logger.py sushiro --area 台北市 --interval 60 --minutes 60

  排定時間跑一整天（例：12/2 07:55到17:05，全部戶所一起記）：
    caffeinate -is python3 queue_logger.py hrs --start "2026-12-02 07:55" --until "2026-12-02 17:05"
    同一個資料夾裡的「HW7_明天自動紀錄.command」雙擊就是跑這一行。

  caffeinate -is 是讓Mac在紀錄期間不要睡著。中途要停按Ctrl+C，已記的資料不會不見。
"""

import argparse
import csv
import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from html.parser import HTMLParser

HRS_URL = "https://cloud.taipei/web_hrs_getIframeContent"
SUSHIRO_STORES_URL = "https://holey.cc/api/stores"
SUSHIRO_QUEUE_URL = "https://holey.cc/api/stores/{sid}/queue"
UA = {"User-Agent": "Mozilla/5.0 (NTU CIE7021 HW7 queue survey; 1 request/min)"}


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", errors="replace")


# ---------- 戶政 ----------
class HRSParser(HTMLParser):
    """把頁面整理成 [(戶所名稱, 櫃檯名稱, 叫號進度, 等待人數), ...]"""

    def __init__(self):
        super().__init__()
        self.rows = []
        self.office = None
        self.in_h3 = False
        self.in_td = False
        self.cells = []
        self.buf = ""

    def handle_starttag(self, tag, attrs):
        if tag == "h3":
            self.in_h3, self.buf = True, ""
        elif tag == "tr":
            self.cells = []
        elif tag == "td":
            self.in_td, self.buf = True, ""

    def handle_endtag(self, tag):
        if tag == "h3":
            self.in_h3 = False
            self.office = self.buf.strip()
        elif tag == "td":
            self.in_td = False
            self.cells.append(self.buf.strip())
        elif tag == "tr":
            if self.office and len(self.cells) == 3 and self.cells[0]:
                self.rows.append((self.office, *self.cells))
            self.cells = []

    def handle_data(self, data):
        if self.in_h3 or self.in_td:
            self.buf += data


def hrs_snapshot():
    p = HRSParser()
    p.feed(fetch(HRS_URL))
    return p.rows


# ---------- 壽司郎 ----------
def sushiro_stores():
    return json.loads(fetch(SUSHIRO_STORES_URL)).get("items", [])


def sushiro_queue(sid):
    """回傳 (目前叫到的號碼，用 | 分隔, 原始叫號資料JSON)"""
    d = json.loads(fetch(SUSHIRO_QUEUE_URL.format(sid=sid)))
    q = d.get("queue", {})
    nums = []
    for k in ("store_queue", "store_booth_queue", "store_counter_queue", "mixed_queue"):
        nums += [str(x) for x in q.get(k, [])]
    return "|".join(nums), json.dumps(d.get("raw", q), ensure_ascii=False, separators=(",", ":"))


# ---------- 主程式 ----------
def main():
    ap = argparse.ArgumentParser(description="HW7 queue logger")
    ap.add_argument("source", choices=["hrs", "sushiro"])
    ap.add_argument("--list", action="store_true", help="列出可選的戶所或門市")
    ap.add_argument("--office", default="", help="戶所名稱關鍵字，例如 大同區；不填就全部記")
    ap.add_argument("--store", default="", help="壽司郎門市代號，可用逗號列多間，例如 17,1,5；用 --list 查")
    ap.add_argument("--area", default="", help="壽司郎縣市，例如 台北市；會記錄該縣市全部門市")
    ap.add_argument("--interval", type=int, default=60, help="幾秒記一次（預設60，請不要低於30）")
    ap.add_argument("--minutes", type=float, default=60, help="總共記幾分鐘（預設60）")
    ap.add_argument("--start", default="", help="幾點開始，例如 \"2026-12-02 07:55\"；不填就馬上開始")
    ap.add_argument("--until", default="", help="幾點結束，例如 \"2026-12-02 17:05\"；有填就不看 --minutes")
    ap.add_argument("--out", default="", help="輸出檔名；不填會自動取名，存在這個程式旁邊")
    a = ap.parse_args()

    if a.list:
        if a.source == "hrs":
            for office, counter, *_ in hrs_snapshot():
                print(f"{office}  /  {counter}")
        else:
            for s in sushiro_stores():
                print(f"{s['store_id']:>4}  {s['area']}  {s['name']}")
        return

    if a.source == "sushiro" and not (a.store or a.area):
        sys.exit("請用 --store 指定門市代號，或用 --area 指定縣市，先用 --list 查。")
    want = set(x.strip() for x in a.store.split(",") if x.strip())
    interval = max(a.interval, 30)

    fmt = "%Y-%m-%d %H:%M"
    if a.start:
        start = datetime.strptime(a.start, fmt)
        if start > datetime.now():
            print(f"等待中，{a.start} 會自動開始紀錄。視窗不要關，Mac不要闔上或關機。")
            try:
                while datetime.now() < start:
                    time.sleep(min(30, (start - datetime.now()).total_seconds() + 0.5))
            except KeyboardInterrupt:
                print("\n已取消，還沒開始紀錄。")
                return

    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    tag = a.office or a.area or a.store.replace(",", "-") or "all"
    here = os.path.dirname(os.path.abspath(__file__))
    out = a.out or os.path.join(here, f"queue_{a.source}_{tag}_{stamp}.csv")
    if os.path.dirname(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
    new = not os.path.exists(out)
    f = open(out, "a", newline="", encoding="utf-8-sig")  # utf-8-sig：Excel打開中文不會亂碼
    w = csv.writer(f)
    if new:
        if a.source == "hrs":
            w.writerow(["time", "office", "counter", "now_serving", "waiting"])
        else:
            w.writerow(["time", "store_id", "store", "status", "waiting_groups", "waiting_table",
                        "waiting_counter", "est_wait_min", "called_numbers", "queue_raw"])

    if a.until:
        end = datetime.strptime(a.until, fmt).timestamp()
    else:
        end = time.time() + a.minutes * 60
    print(f"開始紀錄，存到 {os.path.abspath(out)}，按Ctrl+C可提前結束。")
    try:
        while time.time() < end:
            t0 = time.time()
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            try:
                if a.source == "hrs":
                    rows = [r for r in hrs_snapshot() if a.office in r[0]]
                    if not rows:
                        print(f"{now}  找不到含「{a.office}」的戶所，請用 --list 確認名稱")
                    for office, counter, serving, waiting in rows:
                        w.writerow([now, office, counter, serving, waiting])
                        print(f"{now}  {office} {counter}  叫號 {serving}  等待 {waiting}", flush=True)
                else:
                    picked = [x for x in sushiro_stores()
                              if str(x["store_id"]) in want or (a.area and x.get("area") == a.area)]
                    if not picked:
                        print(f"{now}  找不到指定的門市", flush=True)
                    for x in picked:
                        called, raw = "", ""
                        # 有人排隊或有指定的門市才去抓叫號，避免對網站送太多請求
                        if x["waiting_groups"] or str(x["store_id"]) in want:
                            called, raw = sushiro_queue(x["store_id"])
                        w.writerow([now, x["store_id"], x["name"], x["store_status"], x["waiting_groups"],
                                    x["waiting_groups_table"], x["waiting_groups_counter"],
                                    x["wait_minutes"], called, raw])
                    busy = sorted(picked, key=lambda x: -x["waiting_groups"])[:3]
                    print(f"{now}  記錄 {len(picked)} 間，最多：" +
                          "、".join(f"{x['name']} {x['waiting_groups']}組" for x in busy), flush=True)
                f.flush()
            except Exception as e:  # 網路斷掉就記下來，下一輪再試
                print(f"{now}  這一筆抓取失敗：{e}")
            time.sleep(max(0, interval - (time.time() - t0)))
    except KeyboardInterrupt:
        print("\n已手動停止。")
    finally:
        f.close()
        print(f"資料存在 {os.path.abspath(out)}")


if __name__ == "__main__":
    main()
