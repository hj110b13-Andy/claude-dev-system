"""0.71.0：全套測試最後確認真實家目錄的設定檔沒被測試改到（使用者 12/23 同意「測試不可以碰到真實的設定檔」）。
只跑單一測試檔時沒有開頭的快照，就略過。"""
import json
import unittest

from test_aaa_real_home_snapshot import SNAP, WATCH, digest


class Untouched(unittest.TestCase):
    def test_real_files_unchanged(self):
        if not SNAP.exists():
            self.skipTest("沒有開頭快照（不是跑全套）")
        before = json.loads(SNAP.read_text(encoding="utf-8"))
        changed = [p for p in map(str, WATCH) if before.get(p) != digest(__import__("pathlib").Path(p))]
        SNAP.unlink()
        self.assertEqual(changed, [], "測試改到了真實的設定檔")
