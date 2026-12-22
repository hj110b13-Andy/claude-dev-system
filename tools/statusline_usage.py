#!/usr/bin/env python3
"""狀態列用量轉接（0.62.0）：把 Claude Code 交給狀態列的 rate_limits 寫進 hook 讀的 state/usage.json。

為什麼：雲端環境沒有 ~/.claude/.credentials.json、也沒有 OAuth token 環境變數（2026-12-22 雲端實查），
hooks/usage_guard.py 打用量端點拿不到數字，用量門檻提醒在雲端永遠不觸發。
官方狀態列文件（https://code.claude.com/docs/en/statusline〈Available data〉）：Pro／Max／Ultra 訂閱的狀態列輸入有
rate_limits.five_hour／seven_day 的 used_percentage（0～100）與 resets_at（Unix 秒），第一次回應之後才出現。
這支只在有 rate_limits 時更新數字，沒有就不動；印一行短狀態給狀態列顯示。只用標準庫。
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import sys
import tempfile
import time


def usage_path() -> str:
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    return os.path.join(home, "state", "usage.json")


def _iso(ts) -> str | None:
    try:
        return _dt.datetime.fromtimestamp(float(ts), _dt.timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def merge(state: dict, rate_limits: dict, now: float) -> dict:
    """把 rate_limits 併進 usage.json 的欄位（與 usage_guard.fetch 回傳的鍵相同）。缺的窗不動。"""
    out = dict(state)
    got = False
    for win in ("five_hour", "seven_day"):
        w = (rate_limits or {}).get(win) or {}
        pct = w.get("used_percentage")
        if isinstance(pct, (int, float)) and not isinstance(pct, bool):
            out[f"{win}_pct"] = float(pct)
            iso = _iso(w.get("resets_at"))
            if iso:
                out[f"{win}_resets_at"] = iso
            got = True
    if got:
        out["fetched_at"] = now
        out["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        out["source"] = "statusline"
        out.pop("fetch_failed_at", None)
    return out


def save(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".usage-", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        payload = {}
    rl = payload.get("rate_limits") or {}
    p = usage_path()
    try:
        with open(p, encoding="utf-8") as f:
            state = json.load(f) or {}
    except (OSError, ValueError):
        state = {}
    try:  # 0.62.1：每次執行都留紀錄，分得出「雲端沒跑狀態列」和「有跑但沒有 rate_limits」（雲端實測 usage.json 沒數字時無從判斷）
        save(os.path.join(os.path.dirname(p), "statusline-seen.json"),
             {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "has_rate_limits": bool(rl), "windows": sorted(rl)})
    except OSError:
        pass
    new = merge(state, rl, time.time())
    if new != state:
        try:
            save(p, new)
        except OSError:
            pass
    parts = []
    for key, label in (("five_hour_pct", "5h"), ("seven_day_pct", "7d")):
        if new.get(key) is not None:
            parts.append(f"{label} {new[key]:.0f}%")
    model = ((payload.get("model") or {}).get("display_name")) or ""
    print(" · ".join(x for x in [model] + parts if x))
    return 0


if __name__ == "__main__":
    sys.exit(main())
