"""
營收即時監控系統
每次執行時：
1. 從 MOPS 下載當期營收 CSV（上市/上櫃/興櫃）
2. 比對已知的申報名單，找出新增的公司
3. 記錄每家公司的首次偵測時間（first_seen）
4. 生成即時 HTML 頁面
5. 推送到 GitHub Pages

設計參考：chengwaye.com/realtime-rev
"""

import os
import io
import json
import time
import random
import logging
import urllib3
from datetime import datetime, timezone, timedelta

TW_TZ = timezone(timedelta(hours=8))

import requests
import pandas as pd

from config import DATA_DIR, OUTPUT_DIR, HEADERS, HISTORY_YEARS, get_current_period
from analyzer import format_revenue
from html_generator import save_html

urllib3.disable_warnings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger(__name__)

MOPS_DL_URL = "https://mopsov.twse.com.tw/server-java/FileDownLoad"
MARKETS = ["sii", "otc", "rotc", "pub"]
STATE_FILE = os.path.join(DATA_DIR, "monitor_state.json")
CACHE_FILE = os.path.join(DATA_DIR, "all_revenue_mops.csv")

COL_MAP = {
    "公司代號": "stock_id",
    "公司名稱": "stock_name",
    "產業別": "industry",
    "營業收入-當月營收": "revenue",
    "營業收入-上月營收": "prev_month_revenue",
    "營業收入-去年當月營收": "prev_year_revenue",
    "營業收入-上月比較增減(%)": "mom_pct",
    "營業收入-去年同月增減(%)": "yoy_pct",
    "累計營業收入-前期比較增減(%)": "ytd_yoy_pct",
    "出表日期": "publish_date",
    "資料年月": "period",
    "備註": "remark",
}


def load_state() -> dict:
    """載入監控狀態"""
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "period_year": 0,
        "period_month": 0,
        "stocks": {},  # {stock_id: {"first_seen": "2026-04-01 20:04", "market": "sii"}}
        "last_check": "",
        "last_new_filing": "",
        "total_filed": 0,
    }


def save_state(state: dict):
    """儲存監控狀態"""
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def fetch_current_month(roc_year: int, month: int, market: str) -> pd.DataFrame:
    """下載當月某市場的營收 CSV"""
    fpath = f"/t21/{market}/"
    fname = f"t21sc03_{roc_year}_{month}.csv"

    payload = {
        "step": "9",
        "functionName": "show_file2",
        "filePath": fpath,
        "fileName": fname,
    }

    max_retries = 3
    for attempt in range(max_retries):
        try:
            resp = requests.post(
                MOPS_DL_URL, data=payload, headers=HEADERS,
                verify=False, timeout=30,
            )
            if resp.status_code == 200 and len(resp.content) >= 600:
                resp.encoding = "utf-8-sig"
                # dtype=str：否則公發代號 000546 會被 pandas 當整數 → "546"，
                # 但同欄只要混到非數字就維持 "000546"，同一檔每次跑形式不同
                df = pd.read_csv(io.StringIO(resp.text), dtype=str)

                # 重命名欄位
                rename = {}
                for orig, new in COL_MAP.items():
                    for col in df.columns:
                        if orig in col:
                            rename[col] = new
                            break
                df = df.rename(columns=rename)

                western_year = roc_year + 1911
                df["revenue_year"] = western_year
                df["revenue_month"] = month
                market_map = {"rotc": "emerging", "pub": "pub"}
                market_internal = market_map.get(market, market)
                df["market"] = market_internal
                # 統一去前導零 (000546 → 546)，與 CSV/state/篩選清單一致
                df["stock_id"] = df["stock_id"].astype(str).str.strip().str.lstrip("0")

                # 營收轉數值 (千元 → 元)
                for col in ["revenue", "prev_month_revenue", "prev_year_revenue"]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(
                            df[col].astype(str).str.replace(",", ""), errors="coerce"
                        ) * 1000

                for col in ["yoy_pct", "mom_pct", "ytd_yoy_pct"]:
                    if col in df.columns:
                        df[col] = pd.to_numeric(
                            df[col].astype(str).str.replace(",", ""), errors="coerce"
                        )

                df = df[df["stock_id"].str.match(r"^\d{3,6}$", na=False)].copy()
                return df

            if attempt < max_retries - 1:
                time.sleep(random.uniform(1.5, 3.0))

        except Exception as e:
            logger.warning(f"  {market} {roc_year}/{month}: 錯誤 {e}")
            if attempt < max_retries - 1:
                time.sleep(random.uniform(1.5, 3.0))

    return pd.DataFrame()


def check_filings():
    """主偵測邏輯：檢查 MOPS 新申報"""
    now = datetime.now(TW_TZ)
    rev_year, rev_month = get_current_period()
    roc_year = rev_year - 1911

    logger.info(f"=== 偵測營收申報：{rev_year}/{rev_month:02d} (民國 {roc_year}/{rev_month}) ===")

    # 載入狀態
    state = load_state()

    # 如果營收期間變了，先把舊期間的 state 存檔再重置
    if state["period_year"] != rev_year or state["period_month"] != rev_month:
        if state.get("period_year") and state.get("period_month") and state.get("stocks"):
            old_y = state["period_year"]
            old_m = state["period_month"]
            archive_path = os.path.join(DATA_DIR, f"monitor_state_{old_y}_{old_m:02d}.json")
            try:
                with open(archive_path, "w", encoding="utf-8") as f:
                    json.dump(state, f, ensure_ascii=False, indent=2)
                logger.info(f"歸檔舊期間 state: {archive_path} ({len(state.get('stocks',{}))} 檔)")
            except Exception as e:
                logger.warning(f"歸檔失敗: {e}")
        logger.info(f"新營收期間 {rev_year}/{rev_month:02d}，重置監控狀態")
        state = {
            "period_year": rev_year,
            "period_month": rev_month,
            "stocks": {},
            "last_check": "",
            "last_new_filing": "",
            "total_filed": 0,
        }

    # 下載三個市場的當月 CSV
    all_dfs = []
    for market in MARKETS:
        df = fetch_current_month(roc_year, rev_month, market)
        if not df.empty:
            logger.info(f"  {market}: {len(df)} 筆")
            all_dfs.append(df)
        else:
            logger.info(f"  {market}: 尚無資料")

    if not all_dfs:
        logger.info("MOPS 尚無當期資料")
        state["last_check"] = now.strftime("%m-%d %H:%M:%S")
        save_state(state)
        return state, pd.DataFrame()

    current_df = pd.concat(all_dfs, ignore_index=True)

    # 標記創新板 (TIB)：從 stock_list.csv 讀取 is_tib 欄位
    sl_path = os.path.join(DATA_DIR, "stock_list.csv")
    if os.path.exists(sl_path):
        try:
            sl = pd.read_csv(sl_path, dtype={"stock_id": str})
            tib_ids = set(sl[sl.get("is_tib", pd.Series(dtype=bool)) == True]["stock_id"].unique())
            if not tib_ids:
                # 必須有連字號，否則會誤抓緯創(3231)、群創(3481) 等一般上市股
                tib_ids = set(sl[sl["stock_name"].str.endswith(("-創", "-KY創"), na=False)]["stock_id"].unique())
            if tib_ids:
                mask = current_df["stock_id"].isin(tib_ids)
                current_df.loc[mask, "market"] = "tib"
                logger.info(f"標記 {mask.sum()} 檔創新板股票")
        except Exception as e:
            logger.warning(f"TIB 標記失敗: {e}")

    current_ids = set(current_df["stock_id"].unique())
    known_ids = set(state["stocks"].keys())

    # 找出新增的申報
    new_ids = current_ids - known_ids
    if new_ids:
        logger.info(f"🆕 新偵測到 {len(new_ids)} 家申報！")
        for sid in new_ids:
            row = current_df[current_df["stock_id"] == sid].iloc[0]
            state["stocks"][sid] = {
                "first_seen": now.strftime("%m-%d %H:%M"),
                "market": row.get("market", ""),
                "stock_name": row.get("stock_name", ""),
            }
        state["last_new_filing"] = now.strftime("%m-%d %H:%M:%S")
    else:
        logger.info("無新增申報")

    state["last_check"] = now.strftime("%m-%d %H:%M:%S")
    state["total_filed"] = len(current_ids)

    save_state(state)

    # 將 first_seen 加入 DataFrame
    current_df["first_seen"] = current_df["stock_id"].map(
        lambda sid: state["stocks"].get(sid, {}).get("first_seen", "")
    )

    return state, current_df


def generate_realtime_html(state: dict, current_df: pd.DataFrame, full_df: pd.DataFrame = None):
    """生成即時營收頁面"""
    from html_realtime import generate_realtime_page
    from t1_analysis import generate_prefiling_alerts
    rev_year = state["period_year"]
    rev_month = state["period_month"]

    # 載入歷史資料 (用於比對新高和圖表)
    if full_df is None and os.path.exists(CACHE_FILE):
        full_df = pd.read_csv(CACHE_FILE, dtype={"stock_id": str})

    # 生成預警清單 (申報前就能看到)
    # 2026-12-26 優化24：頁面預設不顯示 (config.SHOW_T1_PREFILING)；程式與 t1_cache.json 保留
    from config import SHOW_T1_PREFILING
    prefiling_alerts = []
    if not SHOW_T1_PREFILING:
        logger.info("T-1 預警清單：頁面開關關閉 (SHOW_T1_PREFILING)，不顯示")
    elif full_df is not None and not full_df.empty:
        # 已申報且創新高的 stock_id (從歷史月報取)
        filed_high_ids = set()
        # 從 current_df 找出已申報的 stock_id
        if not current_df.empty:
            filed_high_ids = set(current_df["stock_id"].unique())
        try:
            prefiling_alerts = generate_prefiling_alerts(
                full_df, rev_month, filed_ids=filed_high_ids
            )
            if prefiling_alerts:
                logger.info(f"📋 預警清單: {len(prefiling_alerts)} 檔 "
                           f"(已申報: {sum(1 for a in prefiling_alerts if a['filed'])})")
        except Exception as e:
            logger.warning(f"預警清單生成失敗: {e}")

    html = generate_realtime_page(state, current_df, full_df, rev_year, rev_month,
                                   prefiling_alerts=prefiling_alerts)
    path = save_html(html, "index.html")
    logger.info(f"即時頁面已更新: {path}")
    return path


FILED_COMPLETE_THRESHOLD = 1500  # 超過此數視為申報完成
COMPARE_YEARS = 5  # 同期新高比對年數 (與 batch_scrape years_back、網頁「近 5 年」一致)

def generate_period_high_report(state: dict, current_df: pd.DataFrame, full_df: pd.DataFrame = None):
    """生成當期營收創同期新高報表 (歷史月報)"""
    from analyzer import find_revenue_new_highs
    from html_generator import generate_html, save_html as save_report

    rev_year = state["period_year"]
    rev_month = state["period_month"]

    if current_df.empty:
        return

    filed_count = len(current_df["stock_id"].unique())

    # 載入歷史資料
    if full_df is None and os.path.exists(CACHE_FILE):
        full_df = pd.read_csv(CACHE_FILE, dtype={"stock_id": str})

    if full_df is None or full_df.empty:
        logger.warning("無歷史資料，跳過歷史月報生成")
        return

    # 建立 history dict：同月份各年度資料
    # 只取近 COMPARE_YEARS 年 — 與網頁標示「近 5 年」及 batch_scrape 一致；
    # 之前拿 CSV 全部年份(2020 起=6 年)比，會跟 backfill 產出互相覆蓋
    history = {}
    hist_month = full_df[
        (full_df["revenue_month"] == rev_month)
        & (full_df["revenue_year"] >= rev_year - COMPARE_YEARS)
        & (full_df["revenue_year"] < rev_year)
    ]
    for y in hist_month["revenue_year"].unique():
        year_df = hist_month[hist_month["revenue_year"] == y].copy()
        if not year_df.empty:
            history[int(y)] = year_df

    # 把當前即時申報資料加入 history 作為當年
    cur = current_df.copy()
    cur["revenue_year"] = rev_year
    cur["revenue_month"] = rev_month
    history[rev_year] = cur

    # 用 MOPS prev_year_revenue 補充歷史 CSV 缺少的股票
    # (新上市/轉市場的股票在歷史 CSV 中可能沒有去年同月資料)
    prev_year = rev_year - 1
    if "prev_year_revenue" in cur.columns:
        # 歷史同月最大營收；沒出現過或全為 0/負值(資料瑕疵、剛轉市場)都視為「無可比基準」
        hist_max = {}
        for y, df in history.items():
            if isinstance(y, int) and y < rev_year:
                for sid, rv in zip(df["stock_id"], df["revenue"]):
                    if pd.notna(rv):
                        hist_max[sid] = max(hist_max.get(sid, float("-inf")), float(rv))

        supplement_rows = []
        for _, row in cur.iterrows():
            sid = row["stock_id"]
            prev_rev = row.get("prev_year_revenue")
            if hist_max.get(sid, 0) <= 0 and pd.notna(prev_rev) and prev_rev > 0:
                supplement_rows.append({
                    "stock_id": sid,
                    "stock_name": row.get("stock_name", ""),
                    "revenue": prev_rev,
                    "revenue_year": prev_year,
                    "revenue_month": rev_month,
                    "market": row.get("market", ""),
                    "industry": row.get("industry", ""),
                })
        if supplement_rows:
            sup_df = pd.DataFrame(supplement_rows)
            if prev_year in history:
                history[prev_year] = pd.concat([history[prev_year], sup_df], ignore_index=True)
            else:
                history[prev_year] = sup_df
            logger.info(f"用 MOPS prev_year_revenue 補充 {len(supplement_rows)} 檔去年同月資料")

    logger.info(f"歷史月報比對年份: {sorted(history.keys())}")

    # 載入上月資料 (供月增率計算)
    prev_m = rev_month - 1 if rev_month > 1 else 12
    prev_y = rev_year if rev_month > 1 else rev_year - 1
    prev_df = full_df[(full_df["revenue_year"] == prev_y) & (full_df["revenue_month"] == prev_m)]
    if not prev_df.empty:
        history["prev_month"] = prev_df

    # 分析營收創同期新高
    new_highs = find_revenue_new_highs(history, rev_year)
    logger.info(f"營收創同期新高: {len(new_highs)} 檔")

    if not new_highs.empty:
        # 注入 first_seen (個股申報時間) 從 monitor_state
        stocks_state = state.get("stocks", {})
        for idx, row in new_highs.iterrows():
            sid = str(row["stock_id"])
            fs = stocks_state.get(sid, {}).get("first_seen", "")
            new_highs.loc[idx, "first_seen"] = fs

        # 把歷史資料寫入 monthly_json (供柱狀圖)
        import json as _json
        for idx, row in new_highs.iterrows():
            sid = row["stock_id"]
            stock_hist = full_df[full_df["stock_id"] == sid].copy()
            # 加入當月即時資料
            cur_row = current_df[current_df["stock_id"] == sid]
            if not cur_row.empty:
                stock_hist = pd.concat([stock_hist, cur_row], ignore_index=True)
            stock_hist = stock_hist.sort_values(["revenue_year", "revenue_month"])
            records = []
            for _, r in stock_hist.iterrows():
                if pd.notna(r.get("revenue")) and r["revenue"] > 0:
                    records.append({
                        "year": int(r["revenue_year"]),
                        "month": int(r["revenue_month"]),
                        "revenue": float(r["revenue"]),
                    })
            new_highs.loc[idx, "monthly_json"] = _json.dumps(records[-24:], ensure_ascii=False)

    # T+1 歷史分析
    t1_results = []
    early_alerts = []
    if not new_highs.empty:
        from t1_analysis import analyze_all_period_highs, generate_early_alerts
        logger.info("開始 T+1 歷史股價分析...")
        t1_results = analyze_all_period_highs(new_highs, full_df, state, rev_month)
        early_alerts = generate_early_alerts(t1_results)
        logger.info(f"T+1 分析完成: {sum(1 for r in t1_results if r.get('count',0)>0)} 檔有歷史資料")
        if early_alerts:
            logger.info(f"🔔 T-1 推播提醒: {len(early_alerts)} 檔")

        # 把 T+1 資料寫入 new_highs DataFrame
        t1_map = {r["stock_id"]: r for r in t1_results}
        for idx, row in new_highs.iterrows():
            sid = row["stock_id"]
            t1 = t1_map.get(sid, {})
            new_highs.loc[idx, "t1_avg"] = t1.get("avg_t1", None)
            new_highs.loc[idx, "t1_hit_rate"] = t1.get("hit_rate", None)
            new_highs.loc[idx, "t1_count"] = t1.get("count", 0)
            new_highs.loc[idx, "t1_max"] = t1.get("max_t1", None)
            new_highs.loc[idx, "t1_detail_json"] = _json.dumps(
                t1.get("historical_highs", []), ensure_ascii=False
            )

    # 生成 HTML
    html = generate_html(new_highs, rev_year, rev_month, compare_years=COMPARE_YEARS,
                         early_alerts=early_alerts,
                         filed_count=filed_count,
                         filed_complete=(filed_count >= FILED_COMPLETE_THRESHOLD))
    archive_name = f"{rev_year}_{rev_month:02d}.html"
    save_report(html, archive_name)
    logger.info(f"歷史月報已生成: {archive_name}")


def run_once():
    """執行一次偵測"""
    state, current_df = check_filings()
    if not current_df.empty:
        # 載入歷史資料 (共用)
        full_df = None
        if os.path.exists(CACHE_FILE):
            full_df = pd.read_csv(CACHE_FILE, dtype={"stock_id": str})

        generate_realtime_html(state, current_df, full_df)
        generate_period_high_report(state, current_df, full_df)
    else:
        logger.info("無資料，跳過生成 HTML")
        _touch_realtime_checked(state)
    return state


def _touch_realtime_checked(state: dict):
    """2026-12-29 REV-9 審查：新月份第一家申報前 check_filings 回空表、不重產即時頁，
    data-checked 會停在上個月最後一班，1 日起頁面誤報「偵測逾時」。
    這裡只換 data-checked 與「最後偵測」文字，不重產整頁（期別 <title>、data-sid/rev/seen 都不動）。"""
    import re
    from datetime import datetime, timezone, timedelta
    path = os.path.join(OUTPUT_DIR, "index.html")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8", newline="") as f:
            html = f.read()
        now = datetime.now(timezone(timedelta(hours=8)))
        new = re.sub(r'data-checked="[^"]*"', f'data-checked="{now.isoformat(timespec="seconds")}"', html, count=1)
        lc = state.get("last_check", "")
        if lc:
            new = re.sub(r'(· 最後偵測：)[^<\n]*', lambda m: m.group(1) + lc, new, count=1)
        if new != html:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(new)
            logger.info("即時頁只更新最後偵測時間（本期尚無申報）")
    except Exception as e:
        logger.warning(f"更新即時頁偵測時間失敗: {e}")


def run_loop(interval_sec: int = 300):
    """持續監控 (每 interval_sec 秒執行一次)"""
    logger.info(f"啟動營收即時監控，每 {interval_sec} 秒偵測一次")
    while True:
        try:
            run_once()
        except Exception as e:
            logger.error(f"偵測錯誤: {e}", exc_info=True)
        logger.info(f"下次偵測: {interval_sec} 秒後\n")
        time.sleep(interval_sec)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "loop":
        interval = int(sys.argv[2]) if len(sys.argv) > 2 else 300
        run_loop(interval)
    else:
        run_once()
