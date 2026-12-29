#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""2026-12-29 REV-8 / REV-9：把既有月報檔 output/YYYY_MM.html 的兩個顯示小問題改掉 (字串級 patch，不重建)。

- REV-8：卡片表頭「營收(百萬)」→「營收」(內容本來就是 format_revenue 的「x.x億 / x萬」，自帶單位)
- REV-9：說明灰字 #5b6779 (對頁底對比 3.36) → #7d8aa0 (5.53；卡片底 5.19、第二層 4.89)

新產生的檔由 html_generator.py 直接輸出新版；index.html 每班 monitor 都會重產，不在這裡處理。
沿用 patch_theme.py 的安全設計：idempotent、改前改後資料指紋必須相同、預設 dry-run。

用法:
    python patch_rev89.py            # 只報告
    python patch_rev89.py --write    # 實際寫檔
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys

from patch_theme import fingerprint, OUT

REPLACES = [
    ('data-sort="rev">營收(百萬) <span', 'data-sort="rev">營收 <span'),
]
# 與 patch_theme 一樣避開 HTML 數字實體 (&#...;) 與更長的色碼
GRAY = re.compile(r'(?<!&)#5b6779(?![0-9a-fA-F])', re.I)
NEW_GRAY = '#7d8aa0'
MONTH_FILE = re.compile(r'^\d{4}_\d{2}\.html$')


def process(path: str, write: bool) -> str:
    raw = io.open(path, encoding='utf-8').read()
    new, n = raw, 0
    for old, rep in REPLACES:
        c = new.count(old)
        if c:
            new = new.replace(old, rep)
            n += c
    new, g = GRAY.subn(NEW_GRAY, new)
    n += g
    if n == 0:
        return 'skip  (已套用過或沒有目標字串)'
    before, after = fingerprint(raw), fingerprint(new)
    for k in before:
        if before[k] != after[k]:
            return 'ABORT ★ 資料指紋不符: %s' % k
    if write:
        tmp = path + '.tmp'
        io.open(tmp, 'w', encoding='utf-8', newline='').write(new)
        os.replace(tmp, path)
    return 'OK    表頭 %d 處・灰字 %d 處 · 卡片 %d 張%s' % (
        n - g, g, before['cards'], '' if write else '  (dry-run,未寫檔)')


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--write', action='store_true')
    a = ap.parse_args()
    bad = 0
    files = sorted(f for f in os.listdir(OUT) if MONTH_FILE.match(f))
    for f in files:
        r = process(os.path.join(OUT, f), a.write)
        bad += r.startswith('ABORT')
        print('  %-14s %s' % (f, r))
    if bad:
        print('★ 有 %d 個檔案指紋不符,沒有寫入' % bad)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
