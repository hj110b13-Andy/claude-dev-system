"""0.71.0：全套測試開始時記下真實家目錄設定檔的雜湊，test_zzz_real_home_untouched.py 最後比對。
起因 2026-12-23：寫 0.68.0 測試時 tests 把本機 ~/.claude/claude-dev-system/config/dispatch-config.json 蓋成測試內容。
unittest discover 依檔名排序載入，aaa 最先、zzz 最後。"""
import hashlib
import json
import os
import unittest
from pathlib import Path

HOME = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
WATCH = [HOME / "settings.json", HOME / "CLAUDE.md", HOME / "claude-dev-system" / "config" / "dispatch-config.json",
         HOME / "claude-dev-system" / "config" / "local.json"]
SNAP = Path(os.environ.get("TEMP") or "/tmp") / "cds-real-home-snapshot.json"


def digest(p: Path) -> str:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        return "（沒有這個檔）"


class Snapshot(unittest.TestCase):
    def test_record(self):
        SNAP.write_text(json.dumps({str(p): digest(p) for p in WATCH}), encoding="utf-8")
