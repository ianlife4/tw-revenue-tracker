"""
2026-12-26 REV-8：每週重抓兩份名單 (monitor.yml 每班都呼叫，沒到期就直接跳過)
- data/stock_list.csv     ：FinMind TaiwanStockInfo (上市/上櫃/興櫃，含創新板標記) -> 監控標記創新板用
- data/stock_futures.txt  ：期交所開放資料 openapi.taifex.com.tw /v1/SSFLists (股票期貨交易標的) -> 「有股票期貨」篩選用
  (期交所官網 2026-12-25 起擋程式，只能用 openapi)
上次更新日期記在 data/lists_meta.json。抓到的筆數明顯少於舊檔 (< 80%) 視為抓失敗，保留舊檔。

用法：python refresh_lists.py [--force]
"""
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

import requests

from config import DATA_DIR

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("refresh_lists")

META_PATH = os.path.join(DATA_DIR, "lists_meta.json")
REFRESH_DAYS = 7
MIN_KEEP_RATIO = 0.8
TAIFEX_SSF = "https://openapi.taifex.com.tw/v1/SSFLists"


def _today() -> str:
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")


def _load_meta() -> dict:
    try:
        with open(META_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _due(meta: dict, key: str, force: bool) -> bool:
    if force:
        return True
    last = meta.get(key, {}).get("date", "")
    try:
        age = (datetime.strptime(_today(), "%Y-%m-%d") - datetime.strptime(last, "%Y-%m-%d")).days
    except ValueError:
        return True
    return age >= REFRESH_DAYS


def _count_lines(path: str) -> int:
    try:
        with open(path, encoding="utf-8-sig") as f:
            return sum(1 for ln in f if ln.strip())
    except OSError:
        return 0


def refresh_stock_futures() -> int:
    resp = requests.get(TAIFEX_SSF, headers={"accept": "application/json"}, timeout=30)
    resp.raise_for_status()
    rows = resp.json()
    ids = sorted({str(r.get("StockCode", "")).strip() for r in rows if str(r.get("StockCode", "")).strip()})
    path = os.path.join(DATA_DIR, "stock_futures.txt")
    old = _count_lines(path)
    if len(ids) < max(100, old * MIN_KEEP_RATIO):
        raise RuntimeError(f"期交所股票期貨標的只有 {len(ids)} 檔 (舊檔 {old} 檔)，視為抓失敗，保留舊檔")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(ids) + "\n")
    log.info(f"stock_futures.txt: {old} -> {len(ids)} 檔")
    return len(ids)


def refresh_stock_list() -> int:
    from scraper import get_stock_list
    path = os.path.join(DATA_DIR, "stock_list.csv")
    old = max(_count_lines(path) - 1, 0)
    df = get_stock_list(force=True, save=False)
    if df is None or df.empty or len(df) < max(1000, old * MIN_KEEP_RATIO):
        raise RuntimeError(f"FinMind 股票清單只有 {0 if df is None else len(df)} 檔 (舊檔 {old} 檔)，視為抓失敗，保留舊檔")
    cols = [c for c in ["industry_category", "stock_id", "stock_name", "type", "date", "is_tib"] if c in df.columns]
    df = df[cols].sort_values("stock_id")
    df.to_csv(path, index=False, encoding="utf-8-sig", lineterminator="\n")
    log.info(f"stock_list.csv: {old} -> {len(df)} 檔")
    return len(df)


def main(force: bool = False) -> int:
    meta = _load_meta()
    failed = 0
    for key, fn in (("stock_futures", refresh_stock_futures), ("stock_list", refresh_stock_list)):
        if not _due(meta, key, force):
            log.info(f"{key}: 上次更新 {meta[key]['date']}，未滿 {REFRESH_DAYS} 天，跳過")
            continue
        try:
            n = fn()
            meta[key] = {"date": _today(), "count": n}
        except Exception as e:  # 名單抓不到不影響營收監控，下一班再試
            failed += 1
            log.warning(f"{key} 更新失敗: {e}")
    with open(META_PATH, "w", encoding="utf-8", newline="\n") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return failed


if __name__ == "__main__":
    sys.exit(1 if main(force="--force" in sys.argv) else 0)
