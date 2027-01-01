# -*- coding: utf-8 -*-
"""2027-01-01 REV-5 月報頁瘦身：分市場面板的卡片不再重複輸出。

月報頁 (output/YYYY_MM.html) 原本每檔卡片放兩份：「全部」面板一份、所屬市場面板一份。
這裡把市場面板裡「跟全部面板一字不差」的卡片換成佔位 <i data-ref="代號"></i>，
頁面載入時 (面板後面、主程式前面的小段 script) 再從全部面板 cloneNode 回來。
載入後的 DOM 與瘦身前完全相同，所以排序、搜尋、篩選、XQ 匯出都不用改。
卡片跟全部面板不一樣 (理論上不會發生) 就照原樣留著，不會掉資料。

用法：
  html_generator.generate_html() 產生時自動套用 (slim_month_html)。
  既有月檔：python slim_html.py            # 預設只看不寫 (dry run)
           python slim_html.py --write    # 寫回 output/YYYY_MM.html
           python slim_html.py --write --only 2026_11.html
即時頁 index.html 格式不同 (表格＋data-chart JSON)：html_realtime.py 產生時就是精簡格式；
既有檔：python slim_html.py --realtime [--write]  (slim_realtime_html)
"""
import os
import re
import sys

MARKER = "<!-- rev5-slim -->"
PANEL_ALL_OPEN = '<div class="market-panel active" id="panel-all">'
MARKET_PANELS = ["sii", "otc", "tib", "emerging", "pub"]
RE_CARD_OPEN = re.compile(r'<div class="stock-card" data-sid="(\w+)"')
RE_DIV = re.compile(r'<div\b|</div>')

HYDRATE_JS = (
    MARKER + "\n<script>\n"
    "// REV-5：分市場面板的卡片從「全部」面板複製回來 (必須在主程式之前跑)\n"
    "(function(){var m={};"
    "document.querySelectorAll('#panel-all .stock-card').forEach(function(c){if(!m[c.dataset.sid])m[c.dataset.sid]=c;});"
    "document.querySelectorAll('i[data-ref]').forEach(function(p){var c=m[p.getAttribute('data-ref')];"
    "if(c)p.replaceWith(c.cloneNode(true));});})();\n"
    "</script>\n"
)


def _div_end(html: str, start: int) -> int:
    """start 指向 '<div'；回傳對應 '</div>' 結束後的位置，找不到回 -1。"""
    depth = 0
    for m in RE_DIV.finditer(html, start):
        if m.group(0) == "</div>":
            depth -= 1
            if depth == 0:
                return m.end()
        else:
            depth += 1
    return -1


def _cards(html: str, start: int, end: int):
    """區間內每張卡片 (sid, s, e)。"""
    out = []
    pos = start
    while True:
        m = RE_CARD_OPEN.search(html, pos, end)
        if not m:
            break
        e = _div_end(html, m.start())
        if e < 0 or e > end:
            break
        out.append((m.group(1), m.start(), e))
        pos = e
    return out


def slim_month_html(html: str) -> tuple[str, dict]:
    """回傳 (新 html, 統計)。已瘦過、或找不到面板結構就原樣回傳。"""
    stat = {"replaced": 0, "kept": 0, "skipped": ""}
    if MARKER in html:
        stat["skipped"] = "already"
        return html, stat
    a = html.find(PANEL_ALL_OPEN)
    if a < 0:
        stat["skipped"] = "no panel-all"
        return html, stat
    a_end = _div_end(html, a)
    if a_end < 0:
        stat["skipped"] = "panel-all unbalanced"
        return html, stat
    ref = {}
    for sid, s, e in _cards(html, a, a_end):
        ref.setdefault(sid, html[s:e])

    pieces = [html[:a_end]]
    pos = a_end
    last_panel_end = a_end
    for mk in MARKET_PANELS:
        open_tag = f'<div class="market-panel" id="panel-{mk}">'
        p = html.find(open_tag, pos)
        if p < 0:
            continue
        p_end = _div_end(html, p)
        if p_end < 0:
            stat["skipped"] = f"panel-{mk} unbalanced"
            return html, stat
        pieces.append(html[pos:p])
        cur = p
        for sid, s, e in _cards(html, p, p_end):
            pieces.append(html[cur:s])
            card = html[s:e]
            if ref.get(sid) == card:
                pieces.append(f'<i data-ref="{sid}"></i>')
                stat["replaced"] += 1
            else:
                pieces.append(card)
                stat["kept"] += 1
            cur = e
        pieces.append(html[cur:p_end])
        pos = p_end
        last_panel_end = p_end

    if stat["replaced"] == 0:
        stat["skipped"] = "nothing to slim"
        return html, stat
    # 佔位換回卡片的 script 放在最後一個面板之後 (主程式 <script> 之前)
    pieces.append(html[pos:last_panel_end])  # 空字串，保持結構清楚
    rest = html[last_panel_end:]
    pieces.append("\n" + HYDRATE_JS)
    pieces.append(rest)
    return "".join(pieces), stat


RT_JS_OLD = "            const data = JSON.parse(chartData);\n"
RT_JS_NEW = (
    "            // REV-5：新格式 [[年,月,營收],…]；舊格式 [{year,month,revenue}] 也照吃\n"
    "            const data = JSON.parse(chartData).map(d => Array.isArray(d) ? { year: d[0], month: d[1], revenue: d[2] } : d);\n"
)
RE_RT_CHART = re.compile(r"data-chart='(\[[^']*\])'")


def slim_realtime_html(html: str) -> tuple[str, dict]:
    """既有即時頁 (output/index.html) 就地轉成 html_realtime.py 新版的輸出：
    data-chart 改 [[年,月,營收],…]、前端換成兩種格式都吃的那行。其他一個字都不動
    (<title> 期別、data-sid/rev/seen 照舊)。正常情況下一班偵測重產即時頁就是新格式，這只是補現有檔。"""
    import json
    from html_realtime import compact_chart_json
    stat = {"charts": 0, "skipped": ""}
    if RT_JS_OLD not in html:
        stat["skipped"] = "already" if "Array.isArray(d) ? { year" in html else "js not found"
        return html, stat

    def repl(m):
        data = json.loads(m.group(1))
        if data and not isinstance(data[0], dict):
            return m.group(0)
        stat["charts"] += 1
        return "data-chart='" + compact_chart_json(data) + "'"

    new = RE_RT_CHART.sub(repl, html)
    new = new.replace(RT_JS_OLD, RT_JS_NEW, 1)
    return new, stat


def main(argv):
    write = "--write" in argv
    if "--realtime" in argv:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "index.html")
        with open(path, encoding="utf-8", newline="") as fh:
            html = fh.read()
        new, st = slim_realtime_html(html)
        print(f"index.html: {len(html.encode('utf-8')):,} -> {len(new.encode('utf-8')):,} bytes  {st}")
        if write and new != html:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(new)
        return
    only = None
    if "--only" in argv:
        only = argv[argv.index("--only") + 1]
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    for f in sorted(os.listdir(out_dir)):
        if not re.match(r"^\d{4}_\d{2}\.html$", f) or (only and f != only):
            continue
        path = os.path.join(out_dir, f)
        with open(path, encoding="utf-8", newline="") as fh:
            html = fh.read()
        new, st = slim_month_html(html)
        print(f"{f}: {len(html.encode('utf-8')):,} -> {len(new.encode('utf-8')):,} bytes  {st}")
        if write and new != html:
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(new)


if __name__ == "__main__":
    main(sys.argv[1:])
