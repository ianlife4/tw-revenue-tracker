"""
HTML 報表生成模組
生成類似 chengwaye.com 風格的深色主題靜態 HTML 頁面
支援上市 / 上櫃 / 創新板 / 興櫃 分頁顯示
每張卡片含可展開的歷年同期營收柱狀圖
"""

import os
import json
import logging
from datetime import datetime, timezone, timedelta

import pandas as pd

from config import OUTPUT_DIR
from analyzer import format_revenue
from _xq_dsl_js import EXPORT_BUTTON_HTML, EXPORT_JS

logger = logging.getLogger(__name__)

MARKET_MAP = {
    "sii": {"name": "上市", "key": "sii"},
    "otc": {"name": "上櫃", "key": "otc"},
    "tib": {"name": "創新板", "key": "tib"},
    "emerging": {"name": "興櫃", "key": "emerging"},
}

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>營收創同期新高 - {year}/{month:02d}</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}

body {{
    background: #0a0e17;
    color: #e6ecf5;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft JhengHei", sans-serif;
    line-height: 1.6;
    min-height: 100vh;
}}

.container {{
    max-width: 1400px;
    margin: 0 auto;
    padding: 20px;
}}

header {{
    text-align: center;
    padding: 40px 20px 30px;
}}

header h1 {{
    font-size: 2rem;
    font-weight: 700;
    margin-bottom: 8px;
}}

header .subtitle {{
    color: #8a96aa;
    font-size: 0.95rem;
}}

header .date-nav {{
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 20px;
    margin-top: 16px;
}}

header .date-info {{
    font-size: 1.3rem;
    font-weight: 600;
    color: #5fa8ff;
}}

.nav-btn {{
    color: #8a96aa;
    text-decoration: none;
    font-size: 0.9rem;
    padding: 6px 16px;
    border: 1px solid #1d2632;
    border-radius: 6px;
    transition: all 0.2s;
}}

.nav-btn:hover {{
    color: #5fa8ff;
    border-color: #5fa8ff;
    background: #11161f;
}}

.nav-btn.disabled {{
    opacity: 0.35;
    pointer-events: none;
    cursor: default;
}}

/* Month Picker */
.month-picker-wrap {{
    position: relative;
    display: inline-block;
}}
.month-picker-btn {{
    font-size: 1.3rem;
    font-weight: 600;
    color: #5fa8ff;
    cursor: pointer;
    padding: 4px 12px;
    border-radius: 6px;
    transition: background 0.2s;
    user-select: none;
}}
.month-picker-btn:hover {{
    background: rgba(95,168,255,0.1);
}}
.month-picker-btn::after {{
    content: " ▾";
    font-size: 0.8rem;
}}
.month-dropdown {{
    display: none;
    position: absolute;
    top: 110%;
    left: 50%;
    transform: translateX(-50%);
    background: #161c28;
    border: 1px solid #1d2632;
    border-radius: 10px;
    padding: 12px;
    z-index: 999;
    min-width: 220px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.4);
}}
.month-dropdown.show {{
    display: block;
}}
.month-dropdown-year {{
    color: #8a96aa;
    font-size: 0.8rem;
    font-weight: 600;
    padding: 6px 8px 4px;
    border-bottom: 1px solid #161c28;
    margin-bottom: 4px;
}}
.month-dropdown-grid {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 4px;
}}
.month-dropdown-item {{
    display: block;
    padding: 6px 4px;
    text-align: center;
    color: #e6ecf5;
    text-decoration: none;
    border-radius: 6px;
    font-size: 0.85rem;
    transition: all 0.15s;
}}
.month-dropdown-item:hover {{
    background: rgba(95,168,255,0.15);
    color: #5fa8ff;
}}
.month-dropdown-item.active {{
    background: #5fa8ff;
    color: #0a0e17;
    font-weight: 600;
}}
.month-dropdown-item.disabled {{
    color: #1d2632;
    pointer-events: none;
}}

header .update-time {{
    color: #7d8aa0;
    font-size: 0.8rem;
    margin-top: 4px;
}}

.summary {{
    display: flex;
    justify-content: center;
    gap: 40px;
    margin: 20px 0 30px;
    flex-wrap: wrap;
}}

.summary-item {{
    text-align: center;
}}

.summary-item .number {{
    font-size: 2rem;
    font-weight: 700;
    color: #f06d8a;
}}

.summary-item .label {{
    font-size: 0.85rem;
    color: #8a96aa;
}}

/* ===== 市場分頁 Tab ===== */
.market-tabs {{
    display: flex;
    justify-content: center;
    gap: 0;
    margin: 0 0 30px;
    border-bottom: 2px solid #161c28;
    flex-wrap: wrap;
}}

.market-tab {{
    padding: 12px 24px;
    cursor: pointer;
    font-size: 1rem;
    font-weight: 600;
    color: #8a96aa;
    border-bottom: 3px solid transparent;
    transition: all 0.2s;
    user-select: none;
}}

.market-tab:hover {{
    color: #e6ecf5;
    background: #11161f;
}}

.market-tab.active {{
    color: #5fa8ff;
    border-bottom-color: #5fa8ff;
}}

.market-tab .tab-count {{
    display: inline-block;
    background: #161c28;
    color: #8a96aa;
    border-radius: 10px;
    padding: 1px 8px;
    font-size: 0.75rem;
    margin-left: 6px;
    font-weight: 500;
}}

.market-tab.active .tab-count {{
    background: #5fa8ff33;
    color: #5fa8ff;
}}

.market-panel {{
    display: none;
}}

.market-panel.active {{
    display: block;
}}

/* ===== 產業區塊 ===== */
.industry-section {{
    background: #11161f;
    border-radius: 12px;
    margin-bottom: 24px;
    overflow: hidden;
    border: 1px solid #161c28;
}}

.industry-header {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 16px 24px;
    background: #161c28;
    border-bottom: 1px solid #161c28;
}}

.industry-header h2 {{
    font-size: 1.1rem;
    font-weight: 600;
}}

.industry-count {{
    color: #8a96aa;
    font-size: 0.9rem;
}}

.stock-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
    gap: 12px;
    padding: 16px;
}}

.stock-card {{
    background: #0a0e17;
    border: 1px solid #161c28;
    border-radius: 8px;
    padding: 16px;
    transition: border-color 0.2s;
}}

.stock-card:hover {{
    border-color: #5fa8ff;
}}

.stock-card .top-row {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    margin-bottom: 8px;
}}

.stock-info {{
    display: flex;
    align-items: baseline;
    gap: 8px;
}}

.stock-name {{
    font-weight: 600;
    font-size: 1rem;
}}

.stock-id {{
    color: #8a96aa;
    font-size: 0.85rem;
}}

.revenue-value {{
    font-size: 1.3rem;
    font-weight: 700;
    color: #f06d8a;
}}

.stock-card .pct-change {{
    color: #f06d8a;
    font-size: 0.85rem;
}}

.stock-card .pct-change.negative {{
    color: #4dd4ac;
}}

.stock-card .detail-row {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-top: 6px;
}}

.stock-card .revenue-label {{
    color: #8a96aa;
    font-size: 0.8rem;
}}

.tag.tag-strong {{
    background: #f5b94222;
    color: #f5b942;
    border-color: #f5b94255;
}}
.tag.tag-lowbase {{
    background: #8a94a61a;
    color: #9aa4b6;
    border-color: #8a94a644;
}}
.tag.tag-restated {{
    background: #5fa8ff1a;
    color: #5fa8ff;
    border-color: #5fa8ff44;
    margin-left: 4px;
}}

.tag {{
    display: inline-block;
    background: #f06d8a22;
    color: #f06d8a;
    border: 1px solid #f06d8a44;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 0.75rem;
    font-weight: 600;
}}

.exceed-tag {{
    background: #ff8c4222;
    color: #ff8c42;
    border-color: #ff8c4244;
    font-size: 0.75rem;
    padding: 2px 6px;
    border-radius: 4px;
}}

/* ===== 備註 ===== */
.remark-row {{
    margin-top: 8px;
    padding: 6px 10px;
    background: #161c28;
    border-left: 3px solid #ff8c42;
    border-radius: 0 4px 4px 0;
    font-size: 0.78rem;
    color: #a487f7;
    line-height: 1.5;
}}

.remark-icon {{
    color: #ff8c42;
    margin-right: 4px;
}}

/* ===== T+1 歷史表現 ===== */
.t1-box {{
    margin-top: 10px;
    padding: 8px 10px;
    background: #161c28;
    border-left: 3px solid #5fa8ff;
    border-radius: 0 4px 4px 0;
    font-size: 0.78rem;
}}

.t1-title {{
    color: #5fa8ff;
    font-weight: 600;
    margin-bottom: 4px;
}}

.t1-stats {{
    display: flex;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 4px;
}}

.t1-stats span {{
    color: #8a96aa;
}}

.t1-detail {{
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    margin-top: 4px;
    padding-top: 4px;
    border-top: 1px solid #161c28;
}}

.t1-item {{
    font-family: "Consolas", "Monaco", monospace;
    font-size: 0.72rem;
    color: #8a96aa;
    background: #0a0e17;
    padding: 1px 6px;
    border-radius: 3px;
}}

/* (推播提醒已停用) */

.alert-card .alert-msg {{
    font-size: 0.78rem;
    color: #8a96aa;
    flex: 1;
}}

.card-links {{
    display: flex;
    gap: 8px;
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px solid #161c28;
}}

.card-link {{
    flex: 1;
    text-align: center;
    padding: 5px 8px;
    font-size: 0.75rem;
    color: #8a96aa;
    background: #11161f;
    border: 1px solid #1d2632;
    border-radius: 4px;
    text-decoration: none;
    transition: all 0.2s;
}}

.card-link:hover {{
    color: #5fa8ff;
    border-color: #5fa8ff;
}}

/* ===== 柱狀圖 (MoM 雙柱) ===== */
.chart-toggle {{
    margin-top: 10px;
    border-top: 1px solid #161c28;
}}

.chart-toggle summary {{
    cursor: pointer;
    padding: 8px 0 4px;
    font-size: 0.8rem;
    color: #5fa8ff;
    user-select: none;
    list-style: none;
}}

.chart-toggle summary::-webkit-details-marker {{
    display: none;
}}

.chart-toggle summary::before {{
    content: "\\25B6  ";
    font-size: 0.65rem;
    transition: transform 0.2s;
    display: inline-block;
}}

.chart-toggle[open] summary::before {{
    transform: rotate(90deg);
}}

.mini-chart {{
    display: flex;
    align-items: flex-end;
    gap: 2px;
    padding: 12px 2px 4px;
    height: 160px;
}}

.chart-group {{
    flex: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    height: 100%;
    min-width: 0;
}}

.chart-bars-pair {{
    display: flex;
    align-items: flex-end;
    gap: 1px;
    flex: 1;
    width: 100%;
    justify-content: center;
}}

.chart-bar {{
    width: 45%;
    max-width: 14px;
    border-radius: 2px 2px 0 0;
    transition: height 0.3s;
    min-height: 2px;
}}

.chart-bar.prev {{
    background: #5fa8ff;
}}

.chart-bar.curr {{
    background: #ff8c42;
}}

.chart-bar.curr.is-target {{
    background: #ff8c42;
    box-shadow: 0 0 4px #ff8c4288;
}}

.chart-month-label {{
    font-size: 0.55rem;
    color: #7d8aa0;
    margin-top: 3px;
    white-space: nowrap;
    text-align: center;
}}

.chart-month-label.is-target {{
    color: #ff8c42;
    font-weight: 600;
}}

.chart-legend {{
    display: flex;
    justify-content: center;
    gap: 16px;
    margin-top: 8px;
    padding-bottom: 4px;
}}

.chart-legend span {{
    font-size: 0.7rem;
    color: #8a96aa;
    display: flex;
    align-items: center;
    gap: 4px;
}}

.legend-dot {{
    width: 10px;
    height: 10px;
    border-radius: 2px;
    display: inline-block;
}}

.legend-dot.prev {{ background: #5fa8ff; }}
.legend-dot.curr {{ background: #ff8c42; }}

/* ===== 柱狀圖 Tooltip ===== */
.chart-tooltip {{
    position: absolute;
    background: #161c28;
    border: 1px solid #1d2632;
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 0.75rem;
    color: #e6ecf5;
    pointer-events: none;
    z-index: 100;
    white-space: nowrap;
    box-shadow: 0 4px 12px rgba(0,0,0,0.4);
    line-height: 1.6;
    opacity: 0;
    transition: opacity 0.15s;
}}

.chart-tooltip.visible {{
    opacity: 1;
}}

.chart-tooltip .tt-month {{
    font-weight: 600;
    color: #5fa8ff;
    margin-bottom: 2px;
}}

.chart-tooltip .tt-row {{
    display: flex;
    justify-content: space-between;
    gap: 12px;
}}

.chart-tooltip .tt-label {{
    color: #8a96aa;
}}

.chart-tooltip .tt-val {{
    font-weight: 600;
}}

.chart-tooltip .tt-val.prev {{ color: #5fa8ff; }}
.chart-tooltip .tt-val.curr {{ color: #ff8c42; }}
.chart-tooltip .tt-val.yoy-pos {{ color: #f06d8a; }}
.chart-tooltip .tt-val.yoy-neg {{ color: #4dd4ac; }}

.mini-chart {{
    position: relative;
}}

.chart-group {{
    cursor: pointer;
}}

.chart-group:hover .chart-bar.prev {{
    background: #7cb8ff;
}}

.chart-group:hover .chart-bar.curr {{
    background: #ffa15e;
}}

/* ===== 日期篩選 + 工具列 ===== */
.toolbar {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    margin-bottom: 16px;
}}

.date-filter {{
    display: flex;
    align-items: center;
    gap: 4px;
    flex-wrap: wrap;
}}

.date-filter .date-label {{
    color: #7d8aa0;
    font-size: 0.8rem;
    margin-right: 4px;
}}

.date-pill {{
    padding: 4px 10px;
    font-size: 0.75rem;
    color: #8a96aa;
    background: #11161f;
    border: 1px solid #1d2632;
    border-radius: 12px;
    cursor: pointer;
    transition: all 0.2s;
    user-select: none;
    white-space: nowrap;
}}

.date-pill:hover {{
    color: #e6ecf5;
    border-color: #8a96aa;
}}

.date-pill.active {{
    color: #ff8c42;
    border-color: #ff8c42;
    background: #ff8c4215;
}}

/* 排序模式下隱藏產業分組標題 (選「依產業分組」時保留) */
body.sort-mode:not(.sort-grouped) .industry-header {{
    display: none;
}}

/* 排序範圍切換列 (全市場一起排 / 依產業分組)，只在排序模式出現 */
.sort-group-bar {{
    display: none;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    margin: 0 0 12px;
    font-size: 0.85rem;
}}
body.sort-mode .sort-group-bar {{
    display: flex;
}}
.sort-group-bar .sg-label {{
    color: #8b949e;
}}
.sort-group-bar .sg-btn {{
    padding: 4px 12px;
    font-size: 0.82rem;
    color: #c9d1d9;
    background: #11161f;
    border: 1px solid #2a3240;
    border-radius: 14px;
    cursor: pointer;
}}
.sort-group-bar .sg-btn.active {{
    color: #ff8c42;
    border-color: #ff8c42;
    background: #ff8c4215;
}}

body.sort-mode:not(.sort-grouped) .industry-section {{
    background: transparent;
    border: none;
    margin-bottom: 0;
}}

body.sort-mode:not(.sort-grouped) .stock-grid {{
    padding: 0;
}}

/* ===== 搜尋列 ===== */
.search-bar {{
    display: flex;
    justify-content: center;
    margin-bottom: 20px;
}}

.search-bar input {{
    width: 100%;
    max-width: 480px;
    padding: 10px 16px 10px 40px;
    font-size: 0.95rem;
    color: #e6ecf5;
    background: #11161f url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' fill='%238b949e' viewBox='0 0 16 16'%3E%3Cpath d='M11.742 10.344a6.5 6.5 0 1 0-1.397 1.398h-.001l3.85 3.85a1 1 0 0 0 1.415-1.414l-3.85-3.85zm-5.242.156a5 5 0 1 1 0-10 5 5 0 0 1 0 10z'/%3E%3C/svg%3E") no-repeat 12px center;
    border: 1px solid #1d2632;
    border-radius: 8px;
    outline: none;
    transition: border-color 0.2s;
}}

.search-bar input::placeholder {{
    color: #7d8aa0;
}}

.search-bar input:focus {{
    border-color: #5fa8ff;
    background-color: #0a0e17;
}}

.search-result-info {{
    text-align: center;
    color: #8a96aa;
    font-size: 0.85rem;
    margin: -10px 0 16px;
    display: none;
}}

/* ===== 篩選按鈕 (YoY+MoM/股票期貨/CB 等) ===== */
.chip-filter {{
    display: flex;
    align-items: center;
    gap: 6px;
    cursor: pointer;
    padding: 6px 12px;
    border: 1px solid #1d2632;
    border-radius: 6px;
    font-size: 0.85rem;
    color: #8a96aa;
    user-select: none;
    transition: all 0.15s;
}}
.chip-filter:hover {{
    background: rgba(95,168,255,0.08);
}}
.chip-filter.active {{
    border-color: #5fa8ff;
    color: #5fa8ff;
    background: rgba(95,168,255,0.06);
}}

.stock-card.growth-filtered,
.stock-card.strong-filtered,
.stock-card.futures-filtered,
.stock-card.cb-filtered {{
    display: none !important;
}}

/* ===== 檢視模式切換 ===== */
.view-toggle {{
    display: flex;
    justify-content: flex-end;
    margin-bottom: 16px;
    gap: 4px;
}}

.view-btn {{
    padding: 6px 14px;
    font-size: 0.8rem;
    color: #8a96aa;
    background: #11161f;
    border: 1px solid #1d2632;
    border-radius: 6px;
    cursor: pointer;
    transition: all 0.2s;
    user-select: none;
}}

.view-btn:hover {{
    color: #e6ecf5;
    border-color: #8a96aa;
}}

.view-btn.active {{
    color: #5fa8ff;
    border-color: #5fa8ff;
    background: #5fa8ff15;
}}

/* ===== XQ 自選股匯出按鈕 ===== */
.export-btn {{
    padding: 6px 14px;
    font-size: 0.8rem;
    color: #5fe0bc;
    background: #11161f;
    border: 1px solid #5fe0bc50;
    border-radius: 6px;
    cursor: pointer;
    transition: all 0.2s;
    user-select: none;
    margin-right: 8px;
    font-family: inherit;
}}

.export-btn:hover {{
    color: #fff;
    border-color: #5fe0bc;
    background: #5fe0bc20;
}}

.export-btn:active {{
    transform: translateY(1px);
}}

.export-btn .count-badge {{
    color: #8a96aa;
    margin-left: 4px;
    font-size: 0.7rem;
}}

/* ===== 精簡模式 (表格風格) ===== */
body.compact .stock-grid {{
    display: table;
    width: 100%;
    table-layout: fixed;
    border-collapse: collapse;
    padding: 0;
}}

body.compact .stock-card {{
    display: table-row;
    padding: 0;
    border-radius: 0;
    border: none;
    background: transparent;
    cursor: pointer;
    transition: background 0.15s;
}}

body.compact .stock-card:hover {{
    background: rgba(95,168,255,0.08);
    border-color: transparent;
}}

body.compact .stock-card .top-row {{
    display: contents;
}}

/* 申報日 cell — 只在 compact 模式顯示 */
.filing-cell {{
    display: none;
}}
body.compact .filing-cell {{
    display: table-cell;
    padding: 8px 10px;
    vertical-align: middle;
    text-align: center;
    font-size: 0.8rem;
    color: #5fa8ff;
    font-family: "Consolas", "Monaco", "Courier New", monospace;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}

body.compact .stock-info {{
    display: table-cell;
    padding: 8px 12px;
    vertical-align: middle;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}

body.compact .stock-name {{
    font-size: 0.88rem;
    color: #5fa8ff;
}}

body.compact .stock-id {{
    font-size: 0.75rem;
    color: #7d8aa0;
    margin-left: 6px;
}}

body.compact .revenue-value {{
    display: table-cell;
    padding: 8px 12px;
    vertical-align: middle;
    text-align: right;
    font-size: 0.95rem;
    font-family: "Consolas", "Monaco", "Courier New", monospace;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}

body.compact .stock-card .detail-row {{
    display: none;
}}

body.compact .stock-card .detail-row:nth-child(4),
body.compact .stock-card .detail-row:nth-child(5),
body.compact .stock-card .detail-row:nth-child(6) {{
    display: table-cell;
    padding: 8px 10px;
    vertical-align: middle;
    text-align: right;
    margin: 0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}}

body.compact .stock-card .detail-row .revenue-label {{
    display: none;
}}

body.compact .pct-change {{
    font-size: 0.85rem;
    font-family: "Consolas", "Monaco", "Courier New", monospace;
}}

body.compact .exceed-tag {{
    font-size: 0.8rem;
    font-family: "Consolas", "Monaco", "Courier New", monospace;
    background: transparent;
    border: none;
    padding: 0;
}}

body.compact .tag {{
    display: none;
}}

body.compact .card-links {{
    display: none;
}}

body.compact .chart-toggle {{
    display: none;
}}

/* compact: 備註作為表格欄位顯示 */
body.compact .remark-row {{
    display: table-cell !important;
    padding: 4px 10px;
    vertical-align: middle;
    text-align: left;
    font-size: 0.72rem;
    color: #e6ecf5;
    width: 34%;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 0;
    background: transparent !important;
    border-left: none !important;
    border-radius: 0 !important;
    margin: 0;
    letter-spacing: -0.01em;
}}
body.compact .remark-row .remark-icon {{
    display: none;
}}

/* compact: 隱藏 T+1 */
body.compact .t1-box {{
    display: none;
}}

body.compact .t1-detail {{
    gap: 4px;
    margin-top: 2px;
    padding-top: 2px;
}}

body.compact .t1-item {{
    font-size: 0.65rem;
    padding: 0px 4px;
}}

/* compact 展開狀態 */
body.compact .stock-card.expanded {{
    display: table-row;
    background: #11161f;
}}

body.compact .stock-card.expanded + .expanded-detail {{
    display: table-row;
}}

.expanded-detail {{
    display: none;
}}

/* 展開行內的元素恢復顯示 */
.expanded-detail-row .chart-toggle {{
    display: block !important;
}}

.expanded-detail-row .t1-box {{
    display: block !important;
    max-width: 100%;
    background: #161c28;
    border-left: 3px solid #5fa8ff;
    border-radius: 0 4px 4px 0;
    padding: 8px 10px;
}}

.expanded-detail-row .remark-row {{
    display: block !important;
}}

.expanded-detail-row .card-links {{
    display: flex !important;
}}

body.compact .industry-header {{
    padding: 10px 16px;
}}

body.compact .industry-header h2 {{
    font-size: 0.95rem;
}}

/* compact 表頭列 (可點排序) */
.compact-header {{
    display: none;
}}

body.compact .compact-header {{
    display: table-row;
    font-size: 0.72rem;
    color: #7d8aa0;
    font-weight: 600;
    background: #11161f;
}}

body.compact .compact-header .ch-col {{
    display: table-cell;
    padding: 8px 12px;
    cursor: pointer;
    user-select: none;
    transition: color 0.2s;
    white-space: nowrap;
    border-bottom: 2px solid #161c28;
    vertical-align: middle;
}}

body.compact .compact-header .ch-name {{ width: 14%; }}
body.compact .compact-header .ch-filing {{ width: 8%; text-align: center; }}
body.compact .compact-header .ch-rev {{ width: 13%; }}
body.compact .compact-header .ch-yoy {{ width: 11%; }}
body.compact .compact-header .ch-mom {{ width: 11%; }}
body.compact .compact-header .ch-exceed {{ width: 11%; }}
body.compact .compact-header .ch-remark {{ width: 32%; text-align: left; padding-left: 10px; }}

body.compact .compact-header .ch-col:not(.ch-name):not(.ch-remark) {{
    text-align: right;
    padding-right: 10px;
}}

body.compact .compact-header .ch-col:hover {{
    color: #e6ecf5;
}}

body.compact .compact-header .ch-col.sort-active {{
    color: #5fa8ff;
    border-bottom-color: #5fa8ff;
}}

body.compact .compact-header .ch-col .sort-arrow {{
    font-size: 0.6rem;
    margin-left: 2px;
    opacity: 0.4;
}}

body.compact .compact-header .ch-col.sort-active .sort-arrow {{
    opacity: 1;
}}

/* 行間交替色 (compact-header 是第一個子元素，stock-card 從第二個開始) */
body.compact .stock-card:nth-child(odd) {{
    background: rgba(17,22,31,0.5);
}}

body.compact .stock-card:nth-child(odd):hover {{
    background: rgba(95,168,255,0.08);
}}

@media (max-width: 768px) {{
    body.compact .stock-info {{
        padding: 6px 8px;
    }}
    body.compact .revenue-value {{
        padding: 6px 8px;
        font-size: 0.82rem;
    }}
    body.compact .stock-card .detail-row:nth-child(4),
    body.compact .stock-card .detail-row:nth-child(5),
    body.compact .stock-card .detail-row:nth-child(6) {{
        padding: 6px 6px;
    }}
    body.compact .pct-change {{
        font-size: 0.78rem;
    }}
    body.compact .compact-header .ch-col {{
        padding: 6px 8px;
        font-size: 0.65rem;
    }}
    /* 行動版隱藏申報日欄省空間 */
    body.compact .filing-cell,
    body.compact .compact-header .ch-filing {{
        display: none;
    }}
    body.compact .compact-header .ch-name {{ width: 18%; }}
    body.compact .compact-header .ch-rev {{ width: 14%; }}
    body.compact .compact-header .ch-yoy {{ width: 12%; }}
    body.compact .compact-header .ch-mom {{ width: 12%; }}
    body.compact .compact-header .ch-exceed {{ width: 12%; }}
    body.compact .compact-header .ch-remark {{ width: 32%; }}
}}

.empty-msg {{
    text-align: center;
    color: #8a96aa;
    padding: 60px 20px;
    font-size: 1rem;
}}

footer {{
    text-align: center;
    padding: 40px 20px;
    color: #7d8aa0;
    font-size: 0.8rem;
}}

@media (max-width: 768px) {{
    .stock-grid {{
        grid-template-columns: 1fr;
    }}
    header h1 {{
        font-size: 1.5rem;
    }}
    .market-tab {{
        padding: 10px 14px;
        font-size: 0.85rem;
    }}
}}
</style>
</head>
<body>
<div class="container">
    <header>
        <h1>營收創同期新高</h1>
        <div class="subtitle">自動比對公開資訊觀測站每月營收資料，篩選創近 {compare_years} 年同期新高股票</div>
        <div class="date-nav">
            <a class="nav-btn" href="{prev_month_file}" title="上個月">&#9664; 前一月</a>
            <div class="month-picker-wrap">
                <span class="month-picker-btn" id="monthPickerBtn">{year}/{month:02d}</span>
                <div class="month-dropdown" id="monthDropdown">
                    {month_picker_html}
                </div>
            </div>
            <a class="nav-btn" id="nextMonthBtn" href="{next_month_file}" title="下個月">後一月 &#9654;</a>
        </div>
        <div class="update-time">{update_time} 更新</div>
        <div style="margin-top:12px"><a href="index.html" style="color:#5fa8ff;text-decoration:none;font-size:0.85rem;padding:4px 12px;border:1px solid #1d2632;border-radius:6px;">← 即時申報</a></div>
        {incomplete_banner}
    </header>

    <div class="summary">
        <div class="summary-item">
            <div class="number">{total_count}</div>
            <div class="label">創同期新高</div>
        </div>
        <div class="summary-item">
            <div class="number">{sii_count}</div>
            <div class="label">上市</div>
        </div>
        <div class="summary-item">
            <div class="number">{otc_count}</div>
            <div class="label">上櫃</div>
        </div>
        <div class="summary-item">
            <div class="number">{tib_count}</div>
            <div class="label">創新板</div>
        </div>
        <div class="summary-item">
            <div class="number">{emerging_count}</div>
            <div class="label">興櫃</div>
        </div>
        <div class="summary-item">
            <div class="number">{pub_count}</div>
            <div class="label">公發</div>
        </div>
        <div class="summary-item">
            <div class="number">{industry_count}</div>
            <div class="label">產業別</div>
        </div>
    </div>

    <!-- 市場分頁 -->
    <div class="market-tabs">
        <div class="market-tab active" data-market="all">全部 <span class="tab-count">{total_count}</span></div>
        <div class="market-tab" data-market="sii">上市 <span class="tab-count">{sii_count}</span></div>
        <div class="market-tab" data-market="otc">上櫃 <span class="tab-count">{otc_count}</span></div>
        <div class="market-tab" data-market="tib">創新板 <span class="tab-count">{tib_count}</span></div>
        <div class="market-tab" data-market="emerging">興櫃 <span class="tab-count">{emerging_count}</span></div>
        <div class="market-tab" data-market="pub">公發 <span class="tab-count">{pub_count}</span></div>
    </div>

    <!-- 搜尋 -->
    <div class="search-bar">
        <input type="text" id="stockSearch" placeholder="搜尋股票代號或名稱 (例: 2330 或 台積電)" autocomplete="off">
    </div>
    <div class="search-result-info" id="searchResultInfo"></div>

    <!-- 工具列 -->
    <div class="toolbar">
        {date_filter_html}
        <div class="filter-toggle" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
            <label class="chip-filter" data-filter="strong" title="當月營收創 2020 年以來單月歷史新高，而且年增率連 3 個月一個月比一個月高（當月年增為正）">
                <input type="checkbox" id="strongFilter" style="cursor:pointer;"{strong_checked}>
                <span>歷史新高＋連3月年增加速 ({strong_count})</span>
            </label>
            <label class="growth-filter chip-filter" data-filter="growth">
                <input type="checkbox" id="growthFilter" style="cursor:pointer;">
                <span>YoY+MoM 都正</span>
            </label>
            <label class="chip-filter" data-filter="futures">
                <input type="checkbox" id="futuresFilter" style="cursor:pointer;">
                <span>有股票期貨</span>
            </label>
            <label class="chip-filter" data-filter="cb">
                <input type="checkbox" id="cbFilter" style="cursor:pointer;">
                <span>有發可轉債</span>
            </label>
        </div>
        <div class="view-toggle">
            {xq_export_button}
            <div class="view-btn active" data-view="normal">&#9638; 標準</div>
            <div class="view-btn" data-view="compact">&#9776; 精簡</div>
        </div>
    </div>

    {alert_html}

    <!-- 全部面板 -->
    <div class="market-panel active" id="panel-all">
        {all_sections}
    </div>

    <!-- 上市面板 -->
    <div class="market-panel" id="panel-sii">
        {sii_sections}
    </div>

    <!-- 上櫃面板 -->
    <div class="market-panel" id="panel-otc">
        {otc_sections}
    </div>

    <!-- 創新板面板 -->
    <div class="market-panel" id="panel-tib">
        {tib_sections}
    </div>

    <!-- 興櫃面板 -->
    <div class="market-panel" id="panel-emerging">
        {emerging_sections}
    </div>

    <!-- 公發面板 -->
    <div class="market-panel" id="panel-pub">
        {pub_sections}
    </div>

</div>
<footer>
    資料來源：公開資訊觀測站 (MOPS) / FinMind | 僅供參考，不構成投資建議
</footer>

<script>
// 「後一月」：最新月份的下一個月還沒產檔 (月初尚無申報) → 停用按鈕，不要點進 404
(function() {{
    var b = document.getElementById('nextMonthBtn');
    if (!b) return;
    fetch(b.getAttribute('href'), {{ method: 'HEAD', cache: 'no-store' }}).then(function(r) {{
        if (!r.ok) {{
            b.classList.add('disabled');
            b.removeAttribute('href');
            b.title = '下個月尚無申報資料';
        }}
    }}).catch(function() {{}});
}})();

// 市場分頁切換
document.querySelectorAll('.market-tab').forEach(tab => {{
    tab.addEventListener('click', () => {{
        document.querySelectorAll('.market-tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.market-panel').forEach(p => p.classList.remove('active'));
        tab.classList.add('active');
        document.getElementById('panel-' + tab.dataset.market).classList.add('active');
    }});
}});

// 檢視模式切換 (標準 / 精簡)
document.querySelectorAll('.view-btn').forEach(btn => {{
    btn.addEventListener('click', () => {{
        document.querySelectorAll('.view-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        if (btn.dataset.view === 'compact') {{
            document.body.classList.add('compact');
        }} else {{
            document.body.classList.remove('compact');
        }}
    }});
}});

// ===== 統一篩選 (YoY+MoM 都正 / 股票期貨 / 可轉債) =====
(function() {{
    const growthCb = document.getElementById('growthFilter');
    const futuresCb = document.getElementById('futuresFilter');
    const cbCb = document.getElementById('cbFilter');
    const strongCb = document.getElementById('strongFilter');
    if (!growthCb && !futuresCb && !cbCb && !strongCb) return;

    function isCardTrulyVisible(card) {{
        if (card.classList.contains('growth-filtered')) return false;
        if (card.classList.contains('strong-filtered')) return false;
        if (card.classList.contains('futures-filtered')) return false;
        if (card.classList.contains('cb-filtered')) return false;
        if (card.getAttribute('data-date-hidden')) return false;
        if (card.getAttribute('data-search-hidden')) return false;
        return true;
    }}

    function applyAllFilters() {{
        const wantGrowth = growthCb && growthCb.checked;
        const wantFutures = futuresCb && futuresCb.checked;
        const wantCb = cbCb && cbCb.checked;
        const wantStrong = strongCb && strongCb.checked;

        document.querySelectorAll('.stock-card').forEach(card => {{
            // 歷史新高＋連 3 月年增加速 (REV-4)
            card.classList.toggle('strong-filtered', !!wantStrong && card.dataset.strong !== '1');
            // YoY+MoM 篩選
            if (wantGrowth) {{
                const yoy = parseFloat(card.dataset.yoy || '0');
                const mom = parseFloat(card.dataset.mom || '0');
                if (yoy <= 0 || mom <= 0 || isNaN(yoy) || isNaN(mom)) {{
                    card.classList.add('growth-filtered');
                }} else {{
                    card.classList.remove('growth-filtered');
                }}
            }} else {{
                card.classList.remove('growth-filtered');
            }}

            // 股票期貨篩選
            if (wantFutures) {{
                if (card.dataset.hasFutures !== '1') {{
                    card.classList.add('futures-filtered');
                }} else {{
                    card.classList.remove('futures-filtered');
                }}
            }} else {{
                card.classList.remove('futures-filtered');
            }}

            // 可轉債篩選
            if (wantCb) {{
                if (card.dataset.hasCb !== '1') {{
                    card.classList.add('cb-filtered');
                }} else {{
                    card.classList.remove('cb-filtered');
                }}
            }} else {{
                card.classList.remove('cb-filtered');
            }}
        }});

        // 更新各市場 tab-count
        function countVisible(panelId) {{
            const panel = document.getElementById(panelId);
            if (!panel) return 0;
            return Array.from(panel.querySelectorAll('.stock-card')).filter(isCardTrulyVisible).length;
        }}
        const counts = {{
            all: countVisible('panel-all'),
            sii: countVisible('panel-sii'),
            otc: countVisible('panel-otc'),
            tib: countVisible('panel-tib'),
            emerging: countVisible('panel-emerging'),
            pub: countVisible('panel-pub'),
        }};
        document.querySelectorAll('.market-tab').forEach(tab => {{
            const mkt = tab.dataset.market;
            const cnt = counts[mkt];
            if (cnt !== undefined) {{
                const span = tab.querySelector('.tab-count');
                if (span) span.textContent = cnt;
            }}
        }});

        // 隱藏空的產業區塊 + 更新產業計數
        const anyFilter = wantGrowth || wantFutures || wantCb || wantStrong;
        document.querySelectorAll('.industry-section').forEach(sec => {{
            const grid = sec.querySelector('.stock-grid');
            if (!grid) return;
            const visible = Array.from(grid.querySelectorAll('.stock-card')).filter(isCardTrulyVisible).length;
            sec.style.display = visible === 0 ? 'none' : '';
            const cntSpan = sec.querySelector('.industry-count');
            if (cntSpan) {{
                if (anyFilter) {{
                    cntSpan.textContent = visible + '檔';
                }} else {{
                    const total = grid.querySelectorAll('.stock-card').length;
                    cntSpan.textContent = total + '檔';
                }}
            }}
        }});

        // 視覺反饋
        [
            [growthCb, wantGrowth],
            [futuresCb, wantFutures],
            [cbCb, wantCb],
            [strongCb, wantStrong],
        ].forEach(([cb, on]) => {{
            if (!cb) return;
            const label = cb.closest('.chip-filter');
            if (label) label.classList.toggle('active', on);
        }});
    }}

    [growthCb, futuresCb, cbCb, strongCb].forEach(cb => {{
        if (cb) cb.addEventListener('change', applyAllFilters);
    }});
    // 預設勾選「歷史新高＋連3月年增加速」時，載入就套用
    if (strongCb && strongCb.checked) applyAllFilters();

    // 日期篩選變更時，重新跑篩選
    document.addEventListener('click', function(e) {{
        if (e.target.closest('.date-pill')) {{
            setTimeout(applyAllFilters, 50);
        }}
    }});

    window._applyAllFilters = applyAllFilters;
}})();

// ===== 排序 (點 compact 表頭欄位) + 日期篩選 =====
(function() {{
    let currentSort = null;
    let sortAsc = false;
    const attrMap = {{ rev: 'data-rev', yoy: 'data-yoy', mom: 'data-mom', exceed: 'data-exceed' }};

    // 點擊 compact 表頭排序
    document.addEventListener('click', function(e) {{
        const col = e.target.closest('.ch-col[data-sort]');
        if (!col) return;

        const sortKey = col.dataset.sort;
        if (currentSort === sortKey) {{
            sortAsc = !sortAsc;
        }} else {{
            currentSort = sortKey;
            sortAsc = false;
        }}

        // 更新所有表頭的箭頭顯示
        document.querySelectorAll('.ch-col[data-sort]').forEach(c => {{
            c.classList.remove('sort-active');
            const arrow = c.querySelector('.sort-arrow');
            if (arrow) arrow.textContent = '▼';
        }});
        // 點到的那欄 + 同 data-sort 的所有表頭都高亮
        document.querySelectorAll('.ch-col[data-sort="' + sortKey + '"]').forEach(c => {{
            c.classList.add('sort-active');
            const arrow = c.querySelector('.sort-arrow');
            if (arrow) arrow.textContent = sortAsc ? '▲' : '▼';
        }});

        doSort(sortKey, sortAsc);
    }});

    function doSort(sortKey, asc) {{
        const attr = attrMap[sortKey];
        if (!attr) return;

        document.body.classList.add('sort-mode');
        ensureGroupBar();

        const cmp = (a, b) => {{
            // 年增率排序：基期低的極端值不參加排序前段 (REV-4)
            if (sortKey === 'yoy') {{
                const la = a.dataset.lowbase === '1', lb = b.dataset.lowbase === '1';
                if (la !== lb) return la ? 1 : -1;
            }}
            const va = parseFloat(a.getAttribute(attr));
            const vb = parseFloat(b.getAttribute(attr));
            const na = isNaN(va) ? -Infinity : va;
            const nb = isNaN(vb) ? -Infinity : vb;
            return asc ? (na - nb) : (nb - na);
        }};

        document.querySelectorAll('.market-panel').forEach(panel => {{
            // 記下每張卡原本所在的產業 grid (切回「依產業分組」時放回去)
            panel.querySelectorAll('.industry-section:not(.sort-merged) .stock-grid').forEach(grid => {{
                grid.querySelectorAll('.stock-card').forEach(c => {{
                    if (!homeGrid.has(c)) homeGrid.set(c, grid);
                }});
            }});
            const allCards = Array.from(panel.querySelectorAll('.stock-card'));
            if (allCards.length === 0) return;

            if (groupByIndustry) {{
                // 依產業分組：放回原產業，各自排序
                allCards.forEach(c => {{ const g = homeGrid.get(c); if (g && c.parentNode !== g) g.appendChild(c); }});
                panel.querySelectorAll('.industry-section:not(.sort-merged) .stock-grid').forEach(grid => {{
                    Array.from(grid.querySelectorAll('.stock-card')).sort(cmp).forEach(c => grid.appendChild(c));
                }});
            }} else {{
                // 預設：全市場一起排 (REV-2)
                const grid = getMergedGrid(panel);
                allCards.sort(cmp).forEach(c => grid.appendChild(c));
            }}
        }});

        applyDateFilter();
        applySearch();
        if (window._applyAllFilters) window._applyAllFilters();
    }}

    // ===== 全市場排序 / 依產業分組 切換 =====
    let groupByIndustry = false;
    const homeGrid = new Map();

    function getMergedGrid(panel) {{
        let sec = panel.querySelector('.industry-section.sort-merged');
        if (!sec) {{
            sec = document.createElement('div');
            sec.className = 'industry-section sort-merged';
            const grid = document.createElement('div');
            grid.className = 'stock-grid';
            const hdr = panel.querySelector('.compact-header');
            if (hdr) grid.appendChild(hdr.cloneNode(true));
            sec.appendChild(grid);
            panel.insertBefore(sec, panel.firstChild);
        }}
        return sec.querySelector('.stock-grid');
    }}

    function ensureGroupBar() {{
        if (document.getElementById('sortGroupBar')) return;
        const firstPanel = document.querySelector('.market-panel');
        if (!firstPanel) return;
        const bar = document.createElement('div');
        bar.id = 'sortGroupBar';
        bar.className = 'sort-group-bar';
        bar.innerHTML = '<span class="sg-label">排序範圍</span>'
            + '<button type="button" class="sg-btn active" data-group="0">全市場一起排</button>'
            + '<button type="button" class="sg-btn" data-group="1">依產業分組</button>';
        firstPanel.parentNode.insertBefore(bar, firstPanel);
        bar.addEventListener('click', function(e) {{
            const btn = e.target.closest('.sg-btn');
            if (!btn) return;
            groupByIndustry = btn.dataset.group === '1';
            bar.querySelectorAll('.sg-btn').forEach(b => b.classList.toggle('active', b === btn));
            document.body.classList.toggle('sort-grouped', groupByIndustry);
            if (currentSort) doSort(currentSort, sortAsc);
        }});
    }}

    // ===== 日期篩選 =====
    let currentDate = 'all';

    document.addEventListener('click', function(e) {{
        const pill = e.target.closest('.date-pill');
        if (!pill) return;

        document.querySelectorAll('.date-pill').forEach(p => p.classList.remove('active'));
        pill.classList.add('active');
        currentDate = pill.dataset.date;
        applyDateFilter();
    }});

    function applyDateFilter() {{
        const cards = document.querySelectorAll('.stock-card');
        cards.forEach(card => {{
            if (currentDate === 'all') {{
                card.removeAttribute('data-date-hidden');
                if (!card.getAttribute('data-search-hidden')) {{
                    card.style.display = '';
                }}
            }} else {{
                const cardDate = card.dataset.filingDate || card.dataset.date || '';
                if (cardDate === currentDate) {{
                    card.removeAttribute('data-date-hidden');
                    if (!card.getAttribute('data-search-hidden')) {{
                        card.style.display = '';
                    }}
                }} else {{
                    card.setAttribute('data-date-hidden', '1');
                    card.style.display = 'none';
                }}
            }}
        }});
        updateSectionVisibility();
    }}

    function updateSectionVisibility() {{
        document.querySelectorAll('.industry-section').forEach(section => {{
            const visible = section.querySelectorAll('.stock-card:not([style*="display: none"])');
            section.style.display = visible.length > 0 ? '' : 'none';
        }});
    }}

    function applySearch() {{
        const input = document.getElementById('stockSearch');
        if (input && input.value.trim()) {{
            input.dispatchEvent(new Event('input'));
        }}
    }}

    window._applyDateFilter = applyDateFilter;
}})();

// ===== 精簡模式點擊展開卡片 =====
(function() {{
    let expandedRow = null;

    document.addEventListener('click', function(e) {{
        if (!document.body.classList.contains('compact')) return;
        if (e.target.closest('a') || e.target.closest('summary') || e.target.closest('.ch-col')) return;

        const card = e.target.closest('.stock-card');
        if (!card) return;

        // 移除之前的展開行
        const oldDetail = document.querySelector('.expanded-detail-row');
        if (oldDetail) {{
            oldDetail.remove();
            if (expandedRow === card) {{
                card.classList.remove('expanded');
                expandedRow = null;
                return;
            }}
        }}
        if (expandedRow) expandedRow.classList.remove('expanded');

        // 建立展開行
        card.classList.add('expanded');
        expandedRow = card;

        const detail = document.createElement('tr');
        detail.className = 'expanded-detail-row';
        const td = document.createElement('td');
        td.colSpan = 6;
        td.style.padding = '12px 16px';
        td.style.background = '#11161f';
        td.style.borderTop = '1px solid #161c28';
        td.style.borderBottom = '1px solid #161c28';

        // 複製原始卡片的詳細內容
        const chart = card.querySelector('.chart-toggle');
        const links = card.querySelector('.card-links');

        let html = '';
        if (links) {{
            html += '<div style="display:flex;gap:8px;margin-bottom:10px">';
            links.querySelectorAll('a').forEach(a => {{
                html += '<a href="' + a.href + '" target="_blank" class="card-link">' + a.textContent + '</a>';
            }});
            html += '</div>';
        }}
        if (chart) html += chart.outerHTML;

        td.innerHTML = html;
        detail.appendChild(td);

        // 插入到卡片後面
        card.parentNode.insertBefore(detail, card.nextSibling);

        // 開啟 details
        const det = detail.querySelector('details');
        if (det) det.open = true;
    }});
}})();

// 個股搜尋
(function() {{
    const searchInput = document.getElementById('stockSearch');
    const searchInfo = document.getElementById('searchResultInfo');
    let debounceTimer;

    searchInput.addEventListener('input', function() {{
        clearTimeout(debounceTimer);
        debounceTimer = setTimeout(() => filterCards(this.value.trim()), 150);
    }});

    // 按 Esc 清除搜尋
    searchInput.addEventListener('keydown', function(e) {{
        if (e.key === 'Escape') {{
            this.value = '';
            filterCards('');
            this.blur();
        }}
    }});

    function filterCards(query) {{
        const cards = document.querySelectorAll('.stock-card');
        const sections = document.querySelectorAll('.industry-section');

        if (!query) {{
            // 清除搜尋
            cards.forEach(c => {{
                c.removeAttribute('data-search-hidden');
                if (!c.getAttribute('data-date-hidden')) {{
                    c.style.display = '';
                }}
            }});
            sections.forEach(s => s.style.display = '');
            searchInfo.style.display = 'none';
            if (window._applyDateFilter) window._applyDateFilter();
            return;
        }}

        const q = query.toLowerCase();
        let matchCount = 0;

        cards.forEach(card => {{
            const sid = (card.dataset.sid || '').toLowerCase();
            const sname = (card.dataset.sname || '').toLowerCase();
            const match = sid.includes(q) || sname.includes(q);
            if (match) {{
                card.removeAttribute('data-search-hidden');
                if (!card.getAttribute('data-date-hidden')) {{
                    card.style.display = '';
                    matchCount++;
                }}
            }} else {{
                card.setAttribute('data-search-hidden', '1');
                card.style.display = 'none';
            }}
        }});

        // 隱藏空的產業區塊
        sections.forEach(section => {{
            const visibleCards = section.querySelectorAll('.stock-card:not([style*="display: none"])');
            section.style.display = visibleCards.length > 0 ? '' : 'none';
        }});

        // 顯示搜尋結果數
        searchInfo.style.display = 'block';
        if (matchCount > 0) {{
            searchInfo.textContent = '找到 ' + matchCount + ' 檔符合「' + query + '」';
            searchInfo.style.color = '#8a96aa';
        }} else {{
            searchInfo.textContent = '找不到「' + query + '」相關股票';
            searchInfo.style.color = '#f06d8a';
        }}
    }}
}})();

// 柱狀圖 Tooltip (hover + touch)
(function() {{
    const tooltip = document.createElement('div');
    tooltip.className = 'chart-tooltip';
    document.body.appendChild(tooltip);

    let activeGroup = null;

    function showTooltip(group, x, y) {{
        const month = group.dataset.month || '';
        const prev = group.dataset.prev || 'N/A';
        const curr = group.dataset.curr || 'N/A';
        const yoy = group.dataset.yoy || 'N/A';

        const yoyNum = parseFloat(yoy);
        const yoyClass = isNaN(yoyNum) ? '' : (yoyNum >= 0 ? 'yoy-pos' : 'yoy-neg');

        tooltip.innerHTML =
            '<div class="tt-month">' + month + '</div>' +
            '<div class="tt-row"><span class="tt-label">本期</span><span class="tt-val curr">' + curr + '</span></div>' +
            '<div class="tt-row"><span class="tt-label">前期</span><span class="tt-val prev">' + prev + '</span></div>' +
            '<div class="tt-row"><span class="tt-label">年增</span><span class="tt-val ' + yoyClass + '">' + yoy + '</span></div>';

        // 定位: 優先顯示在上方
        tooltip.style.display = 'block';
        tooltip.classList.add('visible');

        const rect = group.getBoundingClientRect();
        const ttRect = tooltip.getBoundingClientRect();
        let left = rect.left + rect.width / 2 - ttRect.width / 2;
        let top = rect.top - ttRect.height - 8;

        // 邊界修正
        if (left < 4) left = 4;
        if (left + ttRect.width > window.innerWidth - 4) left = window.innerWidth - ttRect.width - 4;
        if (top < 4) top = rect.bottom + 8;

        tooltip.style.left = left + window.scrollX + 'px';
        tooltip.style.top = top + window.scrollY + 'px';

        activeGroup = group;
    }}

    function hideTooltip() {{
        tooltip.classList.remove('visible');
        activeGroup = null;
    }}

    // Desktop: hover
    document.addEventListener('mouseover', function(e) {{
        const group = e.target.closest('.chart-group');
        if (group) {{
            showTooltip(group);
        }}
    }});

    document.addEventListener('mouseout', function(e) {{
        const group = e.target.closest('.chart-group');
        if (group) {{
            const related = e.relatedTarget;
            if (!group.contains(related)) {{
                hideTooltip();
            }}
        }}
    }});

    // Mobile: touch
    document.addEventListener('touchstart', function(e) {{
        const group = e.target.closest('.chart-group');
        if (group) {{
            e.preventDefault();
            if (activeGroup === group) {{
                hideTooltip();
            }} else {{
                showTooltip(group);
            }}
        }} else if (!e.target.closest('.chart-tooltip')) {{
            hideTooltip();
        }}
    }}, {{ passive: false }});
}})();

// Month Picker
(function() {{
    var btn = document.getElementById('monthPickerBtn');
    var dd = document.getElementById('monthDropdown');
    if (!btn || !dd) return;
    btn.addEventListener('click', function(e) {{
        e.stopPropagation();
        dd.classList.toggle('show');
    }});
    document.addEventListener('click', function(e) {{
        if (!e.target.closest('.month-picker-wrap')) {{
            dd.classList.remove('show');
        }}
    }});
}})();

{xq_export_js}
</script>
</body>
</html>"""

INDUSTRY_SECTION_TEMPLATE = """
    <div class="industry-section">
        <div class="industry-header">
            <h2>{industry}</h2>
            <span class="industry-count">{count}檔</span>
        </div>
        <div class="stock-grid">
            <div class="compact-header">
                <span class="ch-col ch-name">股票</span>
                <span class="ch-col ch-filing">申報日</span>
                <span class="ch-col ch-rev" data-sort="rev">營收 <span class="sort-arrow">▼</span></span>
                <span class="ch-col ch-yoy" data-sort="yoy">YoY% <span class="sort-arrow">▼</span></span>
                <span class="ch-col ch-mom" data-sort="mom">MoM% <span class="sort-arrow">▼</span></span>
                <span class="ch-col ch-exceed" data-sort="exceed">超越同期 <span class="sort-arrow">▼</span></span>
                <span class="ch-col ch-remark">備註</span>
            </div>
            {cards}
        </div>
    </div>"""

STOCK_CARD_TEMPLATE = """
            <div class="stock-card" data-sid="{stock_id}" data-sname="{stock_name}" data-market="{market}" data-rev="{revenue_raw}" data-yoy="{yoy_raw}" data-mom="{mom_raw}" data-exceed="{exceed_raw}" data-date="{publish_date}" data-filing-date="{filing_date}" data-industry="{industry}" data-has-futures="{has_futures}" data-has-cb="{has_cb}" data-strong="{strong}" data-lowbase="{lowbase}">
                <div class="top-row">
                    <div class="stock-info">
                        <span class="stock-name">{stock_name}</span>
                        <span class="stock-id">{stock_id}</span>
                    </div>
                    <div class="filing-cell">{filing_date}</div>
                    <div class="revenue-value">{revenue_display}</div>
                </div>
                <div class="detail-row">
                    <span class="revenue-label">當月營收</span>
                    <span class="tag">創同期新高</span>{strong_tag}{lowbase_tag}{restated_tag}
                </div>
                {date_row_html}
                <div class="detail-row">
                    <span class="revenue-label">年增率</span>
                    <span class="pct-change {yoy_class}">{yoy_display}</span>
                </div>
                <div class="detail-row">
                    <span class="revenue-label">月增率</span>
                    <span class="pct-change {mom_class}">{mom_display}</span>
                </div>
                <div class="detail-row">
                    <span class="revenue-label">超越歷史同期</span>
                    <span class="exceed-tag">+{exceed_pct}%</span>
                </div>
                {remark_html}
                {t1_html}
                <div class="card-links">
                    <a href="{revenue_url}" target="_blank" class="card-link">營收公告</a>
                    <a href="{goodinfo_url}" target="_blank" class="card-link">基本資料</a>
                    <a href="{verify_url}" target="_blank" class="card-link">查證</a>
                </div>
                {chart_html}
            </div>"""


def _build_chart_html(row: pd.Series, current_year: int, current_month: int = 0) -> str:
    """為單一股票生成近 12 個月 MoM 雙柱圖 HTML (前期 vs 本期)"""
    import json as _json

    monthly_json = row.get("monthly_json", "[]")
    if pd.isna(monthly_json) or not monthly_json:
        return ""

    try:
        monthly = _json.loads(monthly_json)
    except (ValueError, TypeError):
        return ""

    if len(monthly) < 2:
        return ""

    # 建立查詢表 {(year, month): revenue}
    rev_map = {}
    for m in monthly:
        key = (m.get("year", 0), m.get("month", 0))
        rev_map[key] = m.get("revenue", 0)

    # 產生近 12 個月的列表 (含當月)
    months_list = []
    y, mo = current_year, current_month
    for _ in range(12):
        months_list.append((y, mo))
        mo -= 1
        if mo == 0:
            mo = 12
            y -= 1
    months_list.reverse()

    # 找所有數值的最大值 (本期+前期)
    all_vals = []
    for (y, mo) in months_list:
        curr_val = rev_map.get((y, mo), 0)
        prev_val = rev_map.get((y - 1, mo), 0)
        if curr_val > 0:
            all_vals.append(curr_val)
        if prev_val > 0:
            all_vals.append(prev_val)

    if not all_vals:
        return ""

    max_rev = max(all_vals)
    if max_rev == 0:
        return ""

    bars_html = ""
    for (y, mo) in months_list:
        curr_val = rev_map.get((y, mo), 0)
        prev_val = rev_map.get((y - 1, mo), 0)

        curr_h = max((curr_val / max_rev) * 100, 2) if curr_val > 0 else 0
        prev_h = max((prev_val / max_rev) * 100, 2) if prev_val > 0 else 0

        is_target = (y == current_year and mo == current_month)
        target_class = "is-target" if is_target else ""
        label_class = "is-target" if is_target else ""

        # YoY: (本期 - 前期) / 前期 * 100
        if curr_val > 0 and prev_val > 0:
            yoy_val = (curr_val - prev_val) / prev_val * 100
            yoy_str = f"{yoy_val:+.1f}%"
        else:
            yoy_str = "N/A"

        label = f"{mo}"

        bars_html += f"""
            <div class="chart-group" data-month="{y}/{mo:02d}" data-prev="{format_revenue(prev_val)}" data-curr="{format_revenue(curr_val)}" data-yoy="{yoy_str}">
                <div class="chart-bars-pair">
                    <div class="chart-bar prev" style="height:{prev_h:.0f}%"></div>
                    <div class="chart-bar curr {target_class}" style="height:{curr_h:.0f}%"></div>
                </div>
                <span class="chart-month-label {label_class}">{label}</span>
            </div>"""

    legend = """
                    <div class="chart-legend">
                        <span><i class="legend-dot prev"></i>前期</span>
                        <span><i class="legend-dot curr"></i>本期</span>
                    </div>"""

    return f"""
                <details class="chart-toggle">
                    <summary>近 12 個月營收走勢</summary>
                    <div class="mini-chart">{bars_html}
                    </div>{legend}
                </details>"""


def _get_external_urls(sid: str, market: str, rev_year: int, rev_month: int) -> tuple[str, str, str]:
    """生成外部連結 URL

    Returns:
        (revenue_url, goodinfo_url, verify_url)
    """
    roc_year = rev_year - 1911

    # Goodinfo 基本資料
    goodinfo_url = f"https://goodinfo.tw/tw/StockDetail.asp?STOCK_ID={sid}"

    # 營收公告 - 使用 Goodinfo 月營收頁面 (MOPS 需要 POST 不支援直開)
    revenue_url = f"https://goodinfo.tw/tw/ShowK_ChartFlow.asp?RPT_CAT=IM_MONTH&STOCK_ID={sid}"

    # 查證 - 使用 MoneyDJ 個股頁面
    verify_url = f"https://concords.moneydj.com/z/zc/zca/zca_{sid}.djhtm"

    # 興櫃股票用 MoneyDJ 興櫃版面
    if market == "emerging":
        revenue_url = f"https://concords.moneydj.com/z/zu/zue/zuef/zuef_{sid}_0_2.djhtm"

    return revenue_url, goodinfo_url, verify_url


def _load_id_set(filename: str) -> set:
    """從 data/ 載入股票代號清單檔"""
    import os as _os
    path = _os.path.join(_os.path.dirname(__file__), "data", filename)
    if not _os.path.exists(path):
        return set()
    try:
        with open(path, encoding="utf-8") as f:
            return {ln.strip() for ln in f if ln.strip()}
    except Exception:
        return set()


_FUTURES_IDS = None
_CB_IDS = None

LOWBASE_YOY = 1000.0  # 年增率 >= 1000% 視為基期太低的極端值 (REV-4)
_HIST_PIVOT = None


def _load_hist_pivot():
    """讀 data/all_revenue_mops.csv 做成 stock_id x 月序 的營收表 (每次產生只讀一次)"""
    global _HIST_PIVOT
    if _HIST_PIVOT is not None:
        return _HIST_PIVOT
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "all_revenue_mops.csv")
    try:
        h = pd.read_csv(path, dtype={"stock_id": str},
                        usecols=["stock_id", "revenue", "revenue_year", "revenue_month"])
        h = h.dropna(subset=["revenue_year", "revenue_month"])
        h["ym"] = h["revenue_year"].astype(int) * 12 + h["revenue_month"].astype(int) - 1
        h = h.drop_duplicates(["stock_id", "ym"], keep="last")
        _HIST_PIVOT = h.pivot(index="stock_id", columns="ym", values="revenue")
    except Exception as e:  # 讀不到歷史就不標，不影響月報
        logging.getLogger(__name__).warning(f"REV-4 歷史營收讀取失敗: {e}")
        _HIST_PIVOT = pd.DataFrame()
    return _HIST_PIVOT


def _annotate_strength(df: pd.DataFrame, year: int, month: int) -> pd.DataFrame:
    """REV-4：標「單月歷史新高＋連 3 月年增加速」(_strong) 與「基期低」(_lowbase)。
    單月歷史新高 = 當月營收 > 歷史 CSV(2020 起) 當月以前所有月份的最大值。
    連 3 月年增加速 = 年增率 當月 > 上月 > 上上月，且當月 > 0。
    當月營收與年增率用本列 (即時申報) 的值，前兩個月的年增率由歷史 CSV 算。"""
    df = df.copy()
    df["_strong"] = False
    df["_lowbase"] = False
    if df.empty or not year or not month:
        return df
    piv = _load_hist_pivot()
    cur = int(year) * 12 + int(month) - 1
    def _v(sid, ym):
        try:
            x = piv.at[sid, ym]
            return float(x) if pd.notna(x) else None
        except (KeyError, ValueError):
            return None
    def _yoy(sid, ym):
        a, b = _v(sid, ym), _v(sid, ym - 12)
        return (a / b - 1) * 100 if a is not None and b and b > 0 else None
    prior_cols = [c for c in piv.columns if c < cur] if not piv.empty else []
    prior_max = piv[prior_cols].max(axis=1) if prior_cols else pd.Series(dtype=float)
    strong, lowbase = [], []
    for _, row in df.iterrows():
        sid = str(row.get("stock_id", ""))
        rev = row.get("revenue", None)
        yoy0 = row.get("yoy_pct", None)
        rev = float(rev) if pd.notna(rev) else None
        yoy0 = float(yoy0) if pd.notna(yoy0) else None
        lowbase.append(yoy0 is not None and yoy0 >= LOWBASE_YOY)
        pm = prior_max.get(sid) if len(prior_max) else None
        ath = rev is not None and rev > 0 and pm is not None and pd.notna(pm) and rev > float(pm)
        y1, y2 = _yoy(sid, cur - 1), _yoy(sid, cur - 2)
        acc = (yoy0 is not None and y1 is not None and y2 is not None
               and yoy0 > 0 and yoy0 > y1 > y2)
        strong.append(bool(ath and acc))
    df["_strong"] = strong
    df["_lowbase"] = lowbase
    return df

# 交換債 (標的不是發行公司本身) → 標的公司代號
_CB_EXCHANGE_MAP = {"140201": "1102", "140202": "2903"}
_CB_LIVE_FILE = "cb_issuers_live.txt"


def _load_cb_ids() -> set:
    """「有發可轉債」名單 (2026-12-26 REV-1)。
    每次產生頁面時從 CB 競拍管理的 cbas_data.json (bonds + market_unquoted) 算出流通中 CB 的公司代號，
    成功就寫一份 data/cb_issuers_live.txt；抓不到 → 沿用 cb_issuers_live.txt → 再退回舊的 cb_issuers.txt，
    不讓「有發可轉債」篩選變空。"""
    import os as _os
    import json as _json
    import logging as _logging
    import urllib.request as _ur
    log = _logging.getLogger(__name__)
    try:
        from config import CB_DATA_URL
        req = _ur.Request(CB_DATA_URL, headers={"User-Agent": "Mozilla/5.0 tw-revenue-tracker"})
        with _ur.urlopen(req, timeout=20) as r:
            data = _json.loads(r.read().decode("utf-8"))
        items = list(data.get("bonds") or [])
        mu = data.get("market_unquoted") or {}
        items += list(mu.get("items") or []) if isinstance(mu, dict) else list(mu)
        ids = set()
        for it in items:
            code = str((it or {}).get("cb_code") or "").strip()
            if not code.isdigit() or len(code) < 5:
                continue
            ids.add(_CB_EXCHANGE_MAP.get(code, code[:4]))
        if len(ids) < 50:
            raise ValueError(f"cbas_data.json 只算出 {len(ids)} 家，疑似資料不完整")
        try:
            path = _os.path.join(_os.path.dirname(__file__), "data", _CB_LIVE_FILE)
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(sorted(ids)) + "\n")
        except Exception as e:
            log.warning(f"CB 名單快取寫入失敗: {e}")
        log.info(f"有發可轉債名單: cbas_data.json {len(ids)} 家")
        return ids
    except Exception as e:
        ids = _load_id_set(_CB_LIVE_FILE)
        if ids:
            log.warning(f"CB 名單抓取失敗 ({e})，沿用上次的 {_CB_LIVE_FILE} ({len(ids)} 家)")
            return ids
        ids = _load_id_set("cb_issuers.txt")
        log.warning(f"CB 名單抓取失敗 ({e})，退回舊名單 cb_issuers.txt ({len(ids)} 家)")
        return ids


def _build_cards(df: pd.DataFrame, current_year: int = 0, current_month: int = 0) -> str:
    """為一組股票 DataFrame 生成卡片 HTML"""
    global _FUTURES_IDS, _CB_IDS
    if _FUTURES_IDS is None:
        _FUTURES_IDS = _load_id_set("stock_futures.txt")
    if _CB_IDS is None:
        _CB_IDS = _load_cb_ids()

    cards = ""
    for _, row in df.iterrows():
        yoy = row.get("yoy_pct", 0)
        mom = row.get("mom_pct", 0)
        exceed = row.get("exceed_pct", 0)

        yoy_val = float(yoy) if pd.notna(yoy) else 0
        mom_val = float(mom) if pd.notna(mom) else 0
        exceed_val = float(exceed) if pd.notna(exceed) else 0

        # 公布日期 (MOPS CSV 只有出表日期，非個股公告日)
        pub_date = row.get("date", "")
        if pd.notna(pub_date) and pub_date:
            pub_date = str(pub_date)[:10]
        else:
            pub_date = ""

        # 生成外部連結
        sid = str(row.get("stock_id", ""))
        market = str(row.get("market", ""))
        rev_year = int(row.get("revenue_year", 0)) if pd.notna(row.get("revenue_year", None)) else 0
        rev_month = int(row.get("revenue_month", 0)) if pd.notna(row.get("revenue_month", None)) else 0

        revenue_url, goodinfo_url, verify_url = _get_external_urls(sid, market, rev_year, rev_month)

        # 柱狀圖
        chart_html = _build_chart_html(row, current_year, current_month) if current_year > 0 else ""

        revenue_raw = float(row.get("revenue", 0)) if pd.notna(row.get("revenue", 0)) else 0

        # 備註 (MOPS 營收變動原因) — 永遠輸出 remark-row（compact 模式需要空 cell 對齊）
        remark = row.get("remark", "")
        if pd.notna(remark) and str(remark).strip() and str(remark).strip() != "-":
            remark_text = str(remark).strip()
            remark_html = f'<div class="remark-row" title="{remark_text}"><span class="remark-icon">&#9432;</span> {remark_text}</div>'
        else:
            remark_html = '<div class="remark-row"></div>'

        # 申報日期行 — 優先用 first_seen (精確)，否則用 publish_date
        first_seen = row.get("first_seen", "")
        if pd.notna(first_seen) and str(first_seen).strip():
            filing_display = str(first_seen).strip()
            # first_seen format: "04-01 22:45" → extract date part "4/1"
            try:
                parts = filing_display.split(" ")[0].split("-")
                filing_short = f"{int(parts[0])}/{int(parts[1])}"
            except (ValueError, IndexError):
                filing_short = filing_display
        elif pub_date:
            filing_display = pub_date
            try:
                parts = str(pub_date).replace("-", "/").split("/")
                filing_short = f"{int(parts[-2])}/{int(parts[-1])}"
            except (ValueError, IndexError):
                filing_short = pub_date
        else:
            filing_display = ""
            filing_short = ""

        date_row_html = ""
        if filing_display:
            date_row_html = f"""<div class="detail-row">
                    <span class="revenue-label">申報時間</span>
                    <span style="color:#5fa8ff;font-size:0.85rem;">{filing_display}</span>
                </div>"""

        # T+1 歷史表現
        t1_html = ""
        t1_count = int(row.get("t1_count", 0)) if pd.notna(row.get("t1_count", 0)) else 0
        if t1_count > 0:
            t1_avg = float(row.get("t1_avg", 0))
            t1_hit = float(row.get("t1_hit_rate", 0))
            t1_max = float(row.get("t1_max", 0))
            avg_color = "#f06d8a" if t1_avg >= 0 else "#4dd4ac"
            t1_html = f'''<div class="t1-box">
                    <div class="t1-title">📊 T+1 歷史表現 ({t1_count}次創新高)</div>
                    <div class="t1-stats">
                        <span>平均 <b style="color:{avg_color}">{t1_avg:+.1f}%</b></span>
                        <span>最高 <b style="color:#f06d8a">{t1_max:+.1f}%</b></span>
                        <span>正報酬率 <b>{t1_hit:.0f}%</b></span>
                    </div>'''
            # 歷史明細
            try:
                import json as _j
                details = _j.loads(row.get("t1_detail_json", "[]"))
                if details:
                    t1_html += '<div class="t1-detail">'
                    for d in details:
                        pct = d.get("t1_pct", 0)
                        color = "#f06d8a" if pct >= 0 else "#4dd4ac"
                        t1_html += (f'<span class="t1-item">'
                                    f'{d.get("year")}/{d.get("month"):02d} '
                                    f'<b style="color:{color}">{pct:+.1f}%</b></span>')
                    t1_html += '</div>'
            except Exception:
                pass
            t1_html += '</div>'

        cards += STOCK_CARD_TEMPLATE.format(
            stock_name=row.get("stock_name", ""),
            stock_id=sid,
            market=market,
            revenue_display=format_revenue(row.get("revenue", 0)),
            revenue_raw=revenue_raw,
            yoy_raw=yoy_val,
            mom_raw=mom_val,
            exceed_raw=exceed_val,
            publish_date=pub_date,
            date_row_html=date_row_html,
            filing_date=filing_short,
            industry=row.get("industry", ""),
            has_futures="1" if sid in _FUTURES_IDS else "0",
            has_cb="1" if sid in _CB_IDS else "0",
            strong="1" if row.get("_strong", False) == True else "0",  # noqa: E712
            lowbase="1" if row.get("_lowbase", False) == True else "0",  # noqa: E712
            strong_tag=(' <span class="tag tag-strong" title="單月歷史新高，且年增率連 3 個月加速">歷史新高＋加速</span>'
                        if row.get("_strong", False) == True else ""),  # noqa: E712
            lowbase_tag=(' <span class="tag tag-lowbase" title="去年同月營收太低，年增率是極端值；依年增率排序時排在最後">基期低</span>'
                         if row.get("_lowbase", False) == True else ""),  # noqa: E712
            restated_tag=(' <span class="tag tag-restated" title="本次申報附的去年同月營收與舊資料不同，年增率與新高比對都用重編後的數字">去年重編</span>'
                          if row.get("py_restated", False) == True else ""),  # noqa: E712 (numpy bool / NaN)
            yoy_display=f"{yoy_val:+.2f}%" if yoy_val != 0 else "N/A",
            yoy_class="" if yoy_val >= 0 else "negative",
            mom_display=f"{mom_val:+.2f}%" if mom_val != 0 else "N/A",
            mom_class="" if mom_val >= 0 else "negative",
            exceed_pct=f"{exceed_val:.1f}",
            remark_html=remark_html,
            t1_html=t1_html,
            revenue_url=revenue_url,
            goodinfo_url=goodinfo_url,
            verify_url=verify_url,
            chart_html=chart_html,
        )
    return cards


def _build_industry_sections(df: pd.DataFrame, current_year: int = 0, current_month: int = 0) -> str:
    """依產業分組生成區塊 HTML"""
    if df.empty:
        return '<p class="empty-msg">本分類無營收創同期新高資料</p>'

    sections = ""
    grouped = df.groupby("industry")

    for industry, group in sorted(grouped, key=lambda x: -len(x[1])):
        cards = _build_cards(group, current_year, current_month)
        sections += INDUSTRY_SECTION_TEMPLATE.format(
            industry=industry,
            count=len(group),
            cards=cards,
        )
    return sections


def _build_date_pills(df: pd.DataFrame) -> str:
    """從資料中提取申報日期（first_seen），生成日期 pill 按鈕"""
    # 優先用 first_seen，否則用 date / publish_date
    if "first_seen" in df.columns:
        # first_seen format: "04-01 22:45" → extract "04-01"
        dates = df["first_seen"].dropna().astype(str).str.strip()
        dates = dates[dates != ""].str[:5]  # "04-01"
    elif "date" in df.columns or "publish_date" in df.columns:
        date_col = "publish_date" if "publish_date" in df.columns else "date"
        dates = df[date_col].dropna().astype(str).str.strip()
        dates = dates[dates != ""].str[:10]
    else:
        return ""

    # 統計每個日期的筆數
    date_counts = dates.value_counts().sort_index()
    if date_counts.empty:
        return ""

    pills = ""
    for date_str, count in date_counts.items():
        # "04-01" → "4/1"
        display = date_str
        try:
            parts = str(date_str).replace("-", "/").replace("/", "-").split("-")
            if len(parts) >= 2:
                m = int(parts[0]) if len(parts[0]) <= 2 else int(parts[-2])
                d = int(parts[1]) if len(parts[0]) <= 2 else int(parts[-1])
                display = f"{m}/{d}"
        except (ValueError, IndexError):
            pass
        pills += f'<div class="date-pill" data-date="{display}">{display} <span style="font-size:0.65rem;color:#7d8aa0">({count})</span></div>\n            '

    return pills


def _build_month_picker(current_year: int, current_month: int) -> str:
    """生成月份選擇器的下拉 HTML，掃描 output 目錄取得可用月份"""
    available = set()
    if os.path.isdir(OUTPUT_DIR):
        for f in os.listdir(OUTPUT_DIR):
            if f.endswith(".html") and "_" in f and f != "index.html":
                parts = f.replace(".html", "").replace(".bak", "").split("_")
                if len(parts) == 2:
                    try:
                        available.add((int(parts[0]), int(parts[1])))
                    except ValueError:
                        pass
    # 加入當前月份（即將生成）
    available.add((current_year, current_month))

    if not available:
        return ""

    years = sorted(set(y for y, m in available), reverse=True)
    html_parts = []
    for yr in years:
        html_parts.append(f'<div class="month-dropdown-year">{yr}</div>')
        html_parts.append('<div class="month-dropdown-grid">')
        for mo in range(1, 13):
            fname = f"{yr}_{mo:02d}.html"
            if (yr, mo) in available:
                active = " active" if yr == current_year and mo == current_month else ""
                html_parts.append(f'<a class="month-dropdown-item{active}" href="{fname}">{mo}月</a>')
            else:
                html_parts.append(f'<span class="month-dropdown-item disabled">{mo}月</span>')
        html_parts.append('</div>')

    return "\n".join(html_parts)


def generate_html(df: pd.DataFrame, year: int, month: int, compare_years: int = 5,
                   early_alerts: list = None,
                   filed_count: int = 0, filed_complete: bool = True) -> str:
    """生成 HTML 報表"""
    if df.empty:
        return _generate_empty_html(year, month, compare_years)

    # REV-4 有效標籤
    df = _annotate_strength(df, year, month)
    strong_count = int(df["_strong"].sum())

    # 各市場計數
    sii_count = len(df[df["market"] == "sii"]) if "market" in df.columns else 0
    otc_count = len(df[df["market"] == "otc"]) if "market" in df.columns else 0
    tib_count = len(df[df["market"] == "tib"]) if "market" in df.columns else 0
    emerging_count = len(df[df["market"] == "emerging"]) if "market" in df.columns else 0
    pub_count = len(df[df["market"] == "pub"]) if "market" in df.columns else 0
    industries = df["industry"].nunique() if "industry" in df.columns else 0

    # 永遠顯示申報日期 (有 first_seen 就用)
    show_date = "first_seen" in df.columns
    if not show_date and "date" in df.columns:
        unique_dates = df["date"].dropna().astype(str).str.strip().unique()
        unique_dates = [d for d in unique_dates if d and d != "N/A"]
        show_date = len(unique_dates) > 1
    df._show_date = show_date

    # 各面板的產業區塊
    all_sections = _build_industry_sections(df, year, month)

    def _market_sections(market_key):
        sub = df[df["market"] == market_key].copy()
        if sub.empty:
            return '<p class="empty-msg">本分類無資料</p>'
        sub._show_date = show_date
        return _build_industry_sections(sub, year, month)

    sii_sections = _market_sections("sii") if sii_count > 0 else '<p class="empty-msg">本分類無資料</p>'
    otc_sections = _market_sections("otc") if otc_count > 0 else '<p class="empty-msg">本分類無資料</p>'
    tib_sections = _market_sections("tib") if tib_count > 0 else '<p class="empty-msg">本分類無資料</p>'
    emerging_sections = _market_sections("emerging") if emerging_count > 0 else '<p class="empty-msg">本分類無資料</p>'
    pub_sections = _market_sections("pub") if pub_count > 0 else '<p class="empty-msg">本分類無資料</p>'

    # 生成申報日期 pills
    date_pills = _build_date_pills(df)

    # 計算上/下月檔名
    prev_y, prev_m = (year, month - 1) if month > 1 else (year - 1, 12)
    next_y, next_m = (year, month + 1) if month < 12 else (year + 1, 1)
    prev_month_file = f"{prev_y}_{prev_m:02d}.html"
    next_month_file = f"{next_y}_{next_m:02d}.html"

    # 日期篩選區塊 (只有多日期時才顯示)
    if date_pills:
        date_filter_html = f"""<div class="date-filter">
            <span class="date-label">📅 申報日</span>
            <div class="date-pill active" data-date="all">全部</div>
            {date_pills}
        </div>"""
    else:
        date_filter_html = ""

    # 推播提醒區塊 (已停用)
    alert_html = ""

    # 月份選擇器
    month_picker_html = _build_month_picker(year, month)

    # 資料不完整提示
    if not filed_complete and filed_count > 0:
        incomplete_banner = (
            f'<div style="background:#2d1b00;border:1px solid #6e4000;border-radius:8px;'
            f'padding:10px 16px;margin:12px auto;max-width:700px;text-align:center;'
            f'color:#f0b040;font-size:0.9rem;">'
            f'⚠ 申報進行中（已申報 {filed_count} 家），資料尚未完整，僅供參考'
            f'</div>'
        )
    else:
        incomplete_banner = ""

    html = HTML_TEMPLATE.format(
        xq_export_button=EXPORT_BUTTON_HTML, xq_export_js=EXPORT_JS,
        year=year,
        month=month,
        compare_years=compare_years,
        update_time=datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M"),
        total_count=len(df),
        sii_count=sii_count,
        otc_count=otc_count,
        tib_count=tib_count,
        emerging_count=emerging_count,
        pub_count=pub_count,
        industry_count=industries,
        strong_count=strong_count,
        strong_checked=" checked" if strong_count > 0 else "",
        date_filter_html=date_filter_html,
        alert_html=alert_html,
        prev_month_file=prev_month_file,
        next_month_file=next_month_file,
        month_picker_html=month_picker_html,
        incomplete_banner=incomplete_banner,
        all_sections=all_sections,
        sii_sections=sii_sections,
        otc_sections=otc_sections,
        tib_sections=tib_sections,
        emerging_sections=emerging_sections,
        pub_sections=pub_sections,
    )
    # 2027-01-01 REV-5：分市場面板的卡片改成佔位、載入時從「全部」面板複製 (檔案約減半，載入後 DOM 不變)
    from slim_html import slim_month_html
    html, _ = slim_month_html(html)
    return html


def _generate_empty_html(year: int, month: int, compare_years: int = 5) -> str:
    """無資料時的 HTML"""
    empty = '<p class="empty-msg">本期無營收創同期新高資料</p>'
    prev_y, prev_m = (year, month - 1) if month > 1 else (year - 1, 12)
    next_y, next_m = (year, month + 1) if month < 12 else (year + 1, 1)
    return HTML_TEMPLATE.format(
        xq_export_button=EXPORT_BUTTON_HTML, xq_export_js=EXPORT_JS,
        year=year,
        month=month,
        compare_years=compare_years,
        update_time=datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M"),
        total_count=0,
        sii_count=0,
        otc_count=0,
        tib_count=0,
        emerging_count=0,
        pub_count=0,
        industry_count=0,
        strong_count=0,
        strong_checked="",
        date_filter_html="",
        alert_html="",
        prev_month_file=f"{prev_y}_{prev_m:02d}.html",
        next_month_file=f"{next_y}_{next_m:02d}.html",
        month_picker_html=_build_month_picker(year, month),
        incomplete_banner="",
        all_sections=empty,
        sii_sections=empty,
        otc_sections=empty,
        tib_sections=empty,
        emerging_sections=empty,
        pub_sections=empty,
    )


def save_html(html: str, filename: str = "index.html") -> str:
    """儲存 HTML 檔案"""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = os.path.join(OUTPUT_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    logger.info(f"報表已輸出: {path}")
    return path
