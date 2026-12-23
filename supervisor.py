"""
營收追蹤器監督系統 (supervisor.py)
============================================

定期檢查系統健康狀態，發現異常立即推播 TG 告警

檢查項目:
1. CSV 資料新鮮度 - 當期/上期資料是否在合理時間內更新
2. CSV 完整度 - 申報期結束後資料是否齊全 (>1500 筆)
3. HTML 檔案存在 + 最近修改時間
4. monitor_state period 是否符合當前日曆月
5. CI 最近執行狀態 (是否連續失敗)
6. 申報期內 (1~12 日) 申報數是否合理增長
7. 各市場分布是否齊全 (sii/otc/tib/emerging/pub)

使用方式:
  python supervisor.py                      # 一次性檢查並印出報告
  python supervisor.py --tg                 # 異常時發 TG 通知 (需設環境變數)
  python supervisor.py --json               # 輸出 JSON 供 CI 解析
  python supervisor.py --strict             # 任何 warning 也視為失敗 (exit 1)

環境變數 (TG 通知):
  TELEGRAM_BOT_TOKEN  -- TG bot token
  TELEGRAM_CHAT_ID    -- 收件 chat id
  TG_ALERT_CHAT_ID    -- (選用, 2026-12-12) 有設就把警報/恢復送到「系統警報」群, 送不出去再退回上面那組
  TG_ALERT_BOT_TOKEN  -- (選用) 送系統警報群用的 bot; 沒設就用 TELEGRAM_BOT_TOKEN
  台灣時間 23:00–07:30 送出時帶 disable_notification (照送, 只是不響)

GitHub Actions 狀態 (第 5 項, ci_*) 只印 log / 寫 step summary, 不推 TG (2026-12-12):
「workflow 沒跑成功」由 aurora-cron 跑完檢查推 (觸發後 60 分鐘), 同一件事只留一個來源。
"""
import os
import re
import sys
import html
import json
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd

# Windows cp950 fix
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
if sys.platform == "win32":
    os.system("chcp 65001 >nul 2>&1")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
TW_TZ = timezone(timedelta(hours=8))
MARKET_NAME = {"sii": "上市", "otc": "上櫃", "emerging": "興櫃", "pub": "公開發行", "tib": "創新板"}


def _m2(m) -> str:
    """月份補兩位；state 缺欄位 (None) 時原本的 f"{m:02d}" 會讓整支 supervisor 例外"""
    try:
        return f"{int(m):02d}"
    except (TypeError, ValueError):
        return str(m)


class Issue:
    """單一檢查項目的結果"""

    def __init__(self, level: str, key: str, msg: str, details: dict = None):
        self.level = level  # "ok", "warn", "error"
        self.key = key
        self.msg = msg
        self.details = details or {}

    def __repr__(self):
        icon = {"ok": "✓", "warn": "⚠", "error": "✗"}.get(self.level, "?")
        return f"{icon} [{self.key}] {self.msg}"


def check_csv_freshness() -> list[Issue]:
    """CSV 資料新鮮度檢查"""
    issues = []
    csv_path = DATA_DIR / "all_revenue_mops.csv"
    if not csv_path.exists():
        return [Issue("error", "csv_missing", "營收資料檔不存在（data/all_revenue_mops.csv）")]

    now = datetime.now(TW_TZ)
    mtime = datetime.fromtimestamp(csv_path.stat().st_mtime, TW_TZ)
    hours_since = (now - mtime).total_seconds() / 3600

    if hours_since > 26:
        issues.append(Issue(
            "error", "csv_stale",
            f"營收資料已 {hours_since:.1f} 小時沒更新（應在 26 小時內）",
            {"hours": hours_since, "mtime": mtime.isoformat()},
        ))
    elif hours_since > 13:
        issues.append(Issue(
            "warn", "csv_warming",
            f"營收資料 {hours_since:.1f} 小時沒更新",
            {"hours": hours_since},
        ))
    else:
        issues.append(Issue("ok", "csv_fresh", f"CSV 新鮮 ({hours_since:.1f}h)"))

    return issues


def check_period_alignment() -> list[Issue]:
    """monitor_state 的 period 是否符合當前日曆月"""
    issues = []
    state_path = DATA_DIR / "monitor_state.json"
    if not state_path.exists():
        return [Issue("error", "state_missing", "監控狀態檔不存在（data/monitor_state.json）")]

    with open(state_path, encoding="utf-8") as f:
        state = json.load(f)

    now = datetime.now(TW_TZ)
    # 報告月份 = 當前月 - 1
    expected_y = now.year if now.month > 1 else now.year - 1
    expected_m = now.month - 1 if now.month > 1 else 12

    state_y = state.get("period_year")
    state_m = state.get("period_month")

    if state_y != expected_y or state_m != expected_m:
        issues.append(Issue(
            "error", "period_mismatch",
            f"申報期別沒換月：停在 {state_y}/{_m2(state_m)}，"
            f"應為 {expected_y}/{expected_m:02d}",
            {"state": f"{state_y}/{state_m}", "expected": f"{expected_y}/{expected_m}"},
        ))
    else:
        issues.append(Issue("ok", "period_aligned", f"period 正常 ({state_y}/{state_m:02d})"))

    # 申報數合理性
    total = state.get("total_filed", 0)
    last_check = state.get("last_check", "")
    if total < 100 and now.day > 10:
        issues.append(Issue(
            "warn", "low_filings",
            f"本期申報只有 {total} 家（今天 {now.day} 日）",
            {"total_filed": total},
        ))
    else:
        issues.append(Issue("ok", "filings_count", f"申報數 {total} (last_check={last_check})"))

    return issues


def check_data_completeness() -> list[Issue]:
    """檢查近月資料完整度"""
    issues = []
    csv_path = DATA_DIR / "all_revenue_mops.csv"
    if not csv_path.exists():
        return []

    df = pd.read_csv(csv_path, dtype={"stock_id": str})
    now = datetime.now(TW_TZ)

    # 上 3 個月的資料完整度
    months_to_check = []
    y, m = now.year, now.month
    for _ in range(3):
        if m == 1:
            m, y = 12, y - 1
        else:
            m -= 1
        months_to_check.append((y, m))

    for y, m in months_to_check:
        grp = df[(df["revenue_year"] == y) & (df["revenue_month"] == m)]
        cnt = len(grp)
        markets = grp["market"].value_counts().to_dict()
        missing_markets = [k for k in ["sii", "otc", "emerging", "pub"] if markets.get(k, 0) == 0]

        # 該月該完成 (今天 > 該月的次月 15 日)
        # 直接比對實際期限 (次月 15 日)；舊寫法 now.year > y 一跨年就成立，1/1 會把 12 月誤判成已過期
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        deadline_passed = (now.year, now.month, now.day) > (ny, nm, 15)

        if cnt < 1500 and deadline_passed:
            issues.append(Issue(
                "error", f"incomplete_{y}_{m:02d}",
                f"{y}/{m:02d} 營收只有 {cnt} 筆（應超過 1500 筆），申報期已過",
                {"count": cnt, "markets": markets},
            ))
        elif cnt < 1500:
            issues.append(Issue(
                "warn", f"early_{y}_{m:02d}",
                f"{y}/{m:02d} 營收目前 {cnt} 筆（申報期還沒截止）",
                {"count": cnt},
            ))
        elif missing_markets:
            issues.append(Issue(
                "warn", f"missing_market_{y}_{m:02d}",
                f"{y}/{m:02d} 營收缺少市場：{'、'.join(MARKET_NAME.get(k, k) for k in missing_markets)}",
                {"markets": markets},
            ))
        else:
            issues.append(Issue("ok", f"complete_{y}_{m:02d}", f"{y}/{m:02d} 完整 ({cnt} 筆)"))

    return issues


def check_html_freshness() -> list[Issue]:
    """HTML 檔案新鮮度"""
    issues = []
    now = datetime.now(TW_TZ)

    # 報告月份
    expected_y = now.year if now.month > 1 else now.year - 1
    expected_m = now.month - 1 if now.month > 1 else 12
    expected_file = OUTPUT_DIR / f"{expected_y}_{expected_m:02d}.html"

    if not expected_file.exists():
        # 換月後前 3 天 MOPS 可能還沒有任何申報 → monitor 不會產檔，屬正常，只警告
        level = "warn" if now.day <= 3 else "error"
        issues.append(Issue(
            level, "html_missing",
            f"本期報表頁 {expected_file.name} 不存在" + ("（換月初期，尚無申報）" if level == "warn" else ""),
        ))
        return issues

    mtime = datetime.fromtimestamp(expected_file.stat().st_mtime, TW_TZ)
    hours_since = (now - mtime).total_seconds() / 3600

    if hours_since > 26:
        issues.append(Issue(
            "warn", "html_stale",
            f"本期報表頁 {expected_file.name} 已 {hours_since:.1f} 小時沒更新",
            {"hours": hours_since},
        ))
    else:
        issues.append(Issue("ok", "html_fresh", f"{expected_file.name} ({hours_since:.1f}h)"))

    # index.html
    index_file = OUTPUT_DIR / "index.html"
    if index_file.exists():
        mtime = datetime.fromtimestamp(index_file.stat().st_mtime, TW_TZ)
        hours_since = (now - mtime).total_seconds() / 3600
        if hours_since > 26:
            issues.append(Issue(
                "warn", "index_stale",
                f"網站首頁 index.html 已 {hours_since:.1f} 小時沒更新",
                {"hours": hours_since},
            ))

    return issues


def check_ci_history() -> list[Issue]:
    """檢查 GitHub Actions 最近執行狀態"""
    import subprocess
    issues = []
    try:
        # 用 gh 取最近 5 次執行
        result = subprocess.run(
            ["gh", "run", "list", "--workflow=monitor.yml", "--limit=5", "--json", "status,conclusion,createdAt"],
            cwd=ROOT, capture_output=True, text=True, timeout=15,
        )
        if result.returncode != 0:
            return [Issue("warn", "ci_check_failed", "查不到 GitHub Actions 紀錄（gh 指令執行失敗）")]

        runs = json.loads(result.stdout) if result.stdout else []
        if not runs:
            return [Issue("warn", "no_ci_runs", "近期沒有 GitHub Actions 執行紀錄")]

        # 最近 1 次
        latest = runs[0]
        latest_status = latest.get("conclusion") or latest.get("status")
        latest_time = latest.get("createdAt", "")
        try:
            run_time = datetime.fromisoformat(latest_time.replace("Z", "+00:00"))
            now = datetime.now(timezone.utc)
            hours_since = (now - run_time).total_seconds() / 3600
        except Exception:
            hours_since = -1

        if latest_status == "failure":
            issues.append(Issue(
                "error", "ci_failed",
                f"最近一次 GitHub Actions 執行失敗（{hours_since:.1f} 小時前）",
            ))
        elif hours_since > 26:
            issues.append(Issue(
                "warn", "ci_no_recent_run",
                f"GitHub Actions 已 {hours_since:.1f} 小時沒執行",
            ))
        else:
            issues.append(Issue("ok", "ci_running", f"CI 正常 (最近 {hours_since:.1f}h 前 {latest_status})"))

        # 連續失敗檢查
        last_3 = [r.get("conclusion") for r in runs[:3]]
        if last_3.count("failure") >= 2:
            issues.append(Issue(
                "error", "ci_consecutive_failures",
                f"最近 3 次 GitHub Actions 有 {last_3.count('failure')} 次失敗",
                {"recent": last_3},
            ))
    except Exception as e:
        issues.append(Issue("warn", "ci_check_error", f"GitHub Actions 紀錄檢查出錯：{e}"))

    return issues


def run_all_checks() -> list[Issue]:
    """執行所有檢查"""
    all_issues = []
    all_issues.extend(check_csv_freshness())
    all_issues.extend(check_period_alignment())
    all_issues.extend(check_data_completeness())
    all_issues.extend(check_html_freshness())
    all_issues.extend(check_ci_history())
    return all_issues


def format_report(issues: list[Issue]) -> str:
    """格式化檢查報告"""
    lines = [
        f"=== 營收追蹤器健康檢查 ({datetime.now(TW_TZ).strftime('%Y-%m-%d %H:%M')}) ===",
        "",
    ]
    errors = [i for i in issues if i.level == "error"]
    warns = [i for i in issues if i.level == "warn"]
    oks = [i for i in issues if i.level == "ok"]

    if errors:
        lines.append("❌ 嚴重問題:")
        for i in errors:
            lines.append(f"  • {i.msg}")
        lines.append("")

    if warns:
        lines.append("⚠️ 警告:")
        for i in warns:
            lines.append(f"  • {i.msg}")
        lines.append("")

    if oks and not errors and not warns:
        lines.append("✅ 全部正常:")
        for i in oks:
            lines.append(f"  • {i.msg}")
    elif oks:
        lines.append(f"✅ 正常: {len(oks)} 項")

    lines.append("")
    lines.append(f"總結: {len(errors)} 嚴重 / {len(warns)} 警告 / {len(oks)} 正常")
    return "\n".join(lines)


# 去重狀態 (2026-12-12 TG 通知整理): 原本每次 CI 跑完只要有 error 就推一則, 同一個壞掉的狀況
# 申報期一天會被推 10 次。改成「新壞掉推一次、恢復推一次」; 狀態檔在 data/ (gitignore),
# 靠 monitor.yml 的 actions/cache restore/save 跨次保留。cache 不見 = 當成第一次, 最多多推一則。
ALERT_STATE = Path(os.environ.get("SUPERVISOR_STATE", str(DATA_DIR / "supervisor_alert_state.json")))


def _load_alert_state() -> dict:
    try:
        return json.loads(ALERT_STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_alert_state(st: dict) -> None:
    try:
        ALERT_STATE.parent.mkdir(parents=True, exist_ok=True)
        ALERT_STATE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        logger.warning(f"去重狀態寫不進去: {e}")


def decide_alert(bad_keys: list, prev: dict):
    """回 ('alert'|'recover'|None, 新狀態)。只有出現「上次沒有的問題」才推告警, 全好了推一次恢復。"""
    prev_keys = set(prev.get("keys") or [])
    now = datetime.now(TW_TZ).isoformat(timespec="minutes")
    if bad_keys:
        new = sorted(set(bad_keys) - prev_keys)
        st = {"keys": sorted(set(bad_keys)), "since": prev.get("since") or now}
        return ("alert" if new else None), st
    if prev_keys:
        return "recover", {}
    return None, {}


# ---- TG 訊息（2026-12-12 TG 排版統一：[警報]/[恢復] 開頭、要做什麼、一項一行、燈號；只改文字，何時推不變）----
KEY_LABEL = {
    "csv_missing": "營收資料檔不存在", "csv_stale": "營收資料太久沒更新", "csv_warming": "營收資料偏久沒更新",
    "state_missing": "監控狀態檔不存在", "period_mismatch": "申報期別沒換月", "low_filings": "本期申報數偏低",
    "html_missing": "本期報表頁不存在", "html_stale": "本期報表頁太久沒更新", "index_stale": "網站首頁太久沒更新",
    "ci_check_failed": "查不到 GitHub Actions 紀錄", "no_ci_runs": "近期沒有 GitHub Actions 執行",
    "ci_failed": "GitHub Actions 最近一次失敗", "ci_no_recent_run": "GitHub Actions 太久沒執行",
    "ci_consecutive_failures": "GitHub Actions 連續失敗", "ci_check_error": "GitHub Actions 紀錄檢查出錯",
}


def _key_label(k: str) -> str:
    """狀態檔只存 key → 恢復訊息用的白話名稱（不讓英文 key 出現在 TG）"""
    if k in KEY_LABEL:
        return KEY_LABEL[k]
    m = re.match(r"^(incomplete|early|missing_market)_(\d{4})_(\d{2})$", str(k))
    if m:
        what = {"incomplete": "筆數不足", "early": "筆數未齊", "missing_market": "缺少市場"}[m.group(1)]
        return f"{m.group(2)}/{m.group(3)} 營收{what}"
    return str(k)


def _run_link() -> str:
    """在 GitHub Actions 裡給這一次執行的連結；本機跑就給 workflow 頁"""
    s, r, i = (os.environ.get(k) for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    if s and r and i:
        return f"{s}/{r}/actions/runs/{i}"
    return "https://github.com/ianlife4/tw-revenue-tracker/actions/workflows/monitor.yml"


def _tw_time(iso) -> str:
    """'2026-12-12T08:23+08:00' → '12/12 08:23'"""
    try:
        d = datetime.fromisoformat(str(iso))
        return f"{d.month}/{d.day} {d:%H:%M}"
    except Exception:
        return str(iso or "?")[:16].replace("T", " ")


def format_tg_alert(issues: list, bad_keys: list, prev_keys=()) -> str:
    esc = lambda s: html.escape(str(s), quote=False)
    errors = [i for i in issues if i.level == "error"]
    warns = [i for i in issues if i.level == "warn"]
    oks = [i for i in issues if i.level == "ok"]
    prev, bad = set(prev_keys or []), set(bad_keys or [])
    trig = [i for i in errors + warns if i.key in bad and i.key not in prev]   # 這次推播是因為它
    lead = (trig or errors or warns or [None])[0]
    head = lead.msg if lead else "健康檢查異常"
    n_bad = len([i for i in errors + warns if i.key in bad])
    if n_bad > 1:
        head += f"，另 {n_bad - 1} 項異常"
    new_mark = lambda i: "（新）" if prev and i.key in bad and i.key not in prev else ""
    lines = [f"[警報] 營收追蹤：{esc(head)}", "",
             "要做什麼：打開下面連結看這次 Revenue Monitor 的執行紀錄，找出哪一步失敗"]
    lines += [f"🔴 {esc(i.msg)}{new_mark(i)}" for i in errors]
    lines += [f"🟡 {esc(i.msg)}{new_mark(i)}" for i in warns]
    if oks:
        lines.append(f"其他 {len(oks)} 項正常")
    lines.append(esc(_run_link()))
    lines.append("同一個問題持續中不會再推，修好會推一則恢復。")
    return "\n".join(lines)


def format_tg_recover(prev: dict) -> str:
    esc = lambda s: html.escape(str(s), quote=False)
    keys = prev.get("keys") or []
    return "\n".join([f"[恢復] 營收追蹤：全部檢查恢復正常", "",
                      f"問題從 {esc(_tw_time(prev.get('since')))} 開始，已解除："]
                     + [f"• {esc(_key_label(k))}" for k in keys])


# ---- GitHub Actions 狀態檢查: 不推 TG (2026-12-12 TG 通知整理第 2 批) ----
# 「workflow 跑失敗 / 太久沒跑」aurora-cron 已會推 (觸發後 60 分鐘沒跑成功), 這裡同一件事只印 log + step summary。
CI_KEYS = {"ci_check_failed", "no_ci_runs", "ci_failed", "ci_no_recent_run", "ci_consecutive_failures", "ci_check_error"}


def _is_ci(key) -> bool:
    k = str(key or "")
    return k in CI_KEYS or k.startswith("ci_")


def _drop_ci_state(prev: dict) -> dict:
    """舊狀態檔裡的 ci_* 不算: 否則升級後第一輪會推一則「GitHub Actions … 已解除」的假恢復"""
    keys = [k for k in (prev.get("keys") or []) if not _is_ci(k)]
    if not keys:
        return {}
    return {**prev, "keys": keys}


def _report_ci_only(ci_issues: list) -> None:
    """CI 檢查結果只寫 log 與 GitHub step summary"""
    bad = [i for i in ci_issues if i.level in ("error", "warn")]
    if bad:
        logger.info("GitHub Actions 狀態 (不推 TG, aurora-cron 負責): " + "; ".join(i.msg for i in bad))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path or not ci_issues:
        return
    icon = {"error": "🔴", "warn": "🟡", "ok": "✅"}
    lines = ["### 營收 supervisor：GitHub Actions 狀態（不推 TG，由 aurora-cron 推「60 分鐘沒跑成功」）", ""]
    lines += [f"- {icon.get(i.level, '')} {i.msg}" for i in ci_issues]
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n\n")
    except Exception as e:
        logger.warning(f"step summary 寫不進去: {e}")


def _quiet_now(now=None) -> bool:
    """台灣時間 23:00–07:30 → True (送出時帶 disable_notification)"""
    t = now or datetime.now(TW_TZ)
    if t.tzinfo is not None:
        t = t.astimezone(TW_TZ)           # 傳進來的是 UTC 等其他時區也換成台灣時間再判斷
    m = t.hour * 60 + t.minute
    return m >= 23 * 60 or m < 7 * 60 + 30


def _tg_targets() -> list:
    """[(名稱, token, chat)] 依序試: 有 TG_ALERT_CHAT_ID → 系統警報群優先, 原本那組保底; 沒設 → 照舊。
    GitHub secrets 沒設時是空字串, 一律當沒設。"""
    env = lambda k: (os.environ.get(k) or "").strip()
    legacy = ("legacy", env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID"))
    out = []
    if env("TG_ALERT_CHAT_ID"):
        out.append(("alert", env("TG_ALERT_BOT_TOKEN") or legacy[1], env("TG_ALERT_CHAT_ID")))
    if not any(t[1:] == legacy[1:] for t in out):
        out.append(legacy)
    return [t for t in out if t[1] and t[2]]


def send_telegram(message: str) -> bool:
    """發送 TG 警報/恢復。先送系統警報群 (有設的話), 送不出去退回原本那組 —— 警報不能掉。"""
    import requests
    targets = _tg_targets()
    if not targets:
        logger.warning("TG 環境變數未設定，跳過通知")
        return False
    silent = _quiet_now()
    for name, token, chat_id in targets:
        payload = {"chat_id": chat_id, "text": message, "parse_mode": "HTML"}
        if silent:
            payload["disable_notification"] = True
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=10)
            if r.status_code == 200:
                if name != targets[0][0]:
                    logger.warning(f"TG 改用保底 ({name}) 送出")
                return True
            logger.error(f"TG 發送失敗 ({name}): HTTP {r.status_code}")
        except Exception as e:
            logger.error(f"TG 發送失敗 ({name}): {type(e).__name__}")   # 不印 e: requests 的錯誤字串會帶 URL (含 token)
    return False


def main():
    use_tg = "--tg" in sys.argv
    use_json = "--json" in sys.argv
    strict = "--strict" in sys.argv

    issues = run_all_checks()
    errors = [i for i in issues if i.level == "error"]
    warns = [i for i in issues if i.level == "warn"]

    if use_json:
        out = {
            "ts": datetime.now(TW_TZ).isoformat(),
            "errors": [{"key": i.key, "msg": i.msg, "details": i.details} for i in errors],
            "warns": [{"key": i.key, "msg": i.msg, "details": i.details} for i in warns],
            "ok_count": sum(1 for i in issues if i.level == "ok"),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        report = format_report(issues)
        print(report)

    # TG 通知: 新壞掉推一次、恢復推一次 (同一個問題持續中不重複推)
    # GitHub Actions 狀態 (ci_*) 不推 TG、不進去重狀態, 只寫 log / step summary (aurora-cron 負責)
    if use_tg:
        _report_ci_only([i for i in issues if _is_ci(i.key)])
        tg_issues = [i for i in issues if not _is_ci(i.key)]
        bad = [i.key for i in errors if not _is_ci(i.key)] + \
              ([i.key for i in warns if not _is_ci(i.key)] if strict else [])
        prev = _drop_ci_state(_load_alert_state())
        kind, st = decide_alert(bad, prev)
        sent = True
        if kind == "alert":
            tg_msg = format_tg_alert(tg_issues, bad, prev.get("keys") or [])
            sent = send_telegram(tg_msg)
            logger.info("已發送 TG 告警" if sent else "TG 告警送出失敗 (下次再試)")
        elif kind == "recover":
            tg_msg = format_tg_recover(prev)
            sent = send_telegram(tg_msg)
            logger.info("已發送 TG 恢復" if sent else "TG 恢復送出失敗 (下次再試)")
        elif bad:
            logger.info(f"問題持續中 (自 {prev.get('since')})，不重複推 TG")
        if sent:
            _save_alert_state(st)

    # Exit code: GitHub Actions 狀態 (ci_*) 不算 (2026-12-12) —— 只寫 log / step summary,
    # 否則上一輪失敗會讓這一輪也被判失敗, 又觸發 aurora-cron 的「沒跑成功」。
    # 2026-12-14 (IAN「照建議」): 帶 --tg 時, 資料品質問題由上面的 TG 一則負責 (壞一次、恢復一次), 不再讓 run 變紅 ——
    # 否則 aurora-cron 看到 run 失敗又推一則「沒跑成功」。只有 TG 沒送出去 (警報會掉) 才照舊 exit 2, 讓 aurora-cron 當保底。
    # 代價: 資料品質出錯時 GitHub 上看不到紅燈 (警報照樣進系統警報群)。本機手動跑 (沒帶 --tg) 照舊 exit 2。
    if any(not _is_ci(i.key) for i in errors) and not (use_tg and sent):
        sys.exit(2)
    if strict and any(not _is_ci(i.key) for i in warns):
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
