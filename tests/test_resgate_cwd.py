"""resgate 子程序工作目錄標準化（0.54.4，2026-12-15 Stock-web：小寫磁碟代號讓 vitest 整批失敗，vitest-dev/vitest#10812）。"""
from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("resgate_cwd_test", REPO / "tools" / "resgate.py")
rg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rg)


class CanonicalCwd(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "只在 Windows 有磁碟代號大小寫問題")
    def test_lower_drive_letter_becomes_upper(self):
        here = str(REPO)
        lower = here[0].lower() + here[1:]
        self.assertEqual(rg.canonical_cwd(lower)[0], here[0].upper())

    def test_existing_dir_kept(self):
        self.assertTrue(os.path.isdir(rg.canonical_cwd(str(REPO))))
