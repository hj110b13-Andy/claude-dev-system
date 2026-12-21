"""YouTube 擋 IP 時 transcript 改用 Gemini 分段轉寫（0.58.0；2026-12-22 雲端實測 Oracle 東京、Modal 都被擋）。不連網。"""
import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("video_blocked_mod", ROOT / "tools" / "video.py")
video = importlib.util.module_from_spec(spec)
spec.loader.exec_module(video)
URL = "https://www.youtube.com/watch?v=aircAruvnKk"


class Pool:
    calls: list = []
    fail_after = None

    def __init__(self, **_kw):
        pass

    def generate(self, build, profile="best", **_kw):
        meta = build("m", "k", 0)["contents"][0]["parts"][0]
        start = meta["video_metadata"]["start_offset"]
        if Pool.fail_after is not None and len(Pool.calls) >= Pool.fail_after:
            raise video.gemini_pool.Exhausted("用完")
        Pool.calls.append((start, meta["video_metadata"]["end_offset"], profile))
        return ("（無語音）" if start == "30s" else f"從 {start}\n開始"), "m", "k"


class Blocked(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        Pool.calls, Pool.fail_after = [], None
        blocked = Exception("ERROR: [youtube] x: Sign in to confirm you’re not a bot.")
        for p in (mock.patch.object(video, "cache_dir", lambda _s: Path(self.tmp.name)),
                  mock.patch.object(video, "KEYS", {"gemini": ["k"]}),
                  mock.patch.object(video, "extract_info", side_effect=lambda *_a, **_k: video._ydl_error(blocked)),
                  mock.patch.object(video, "_duration_without_page", return_value=75.0),
                  mock.patch.object(video.gemini_pool, "Pool", Pool)):
            p.start()
            self.addCleanup(p.stop)

    def run_it(self):
        with redirect_stderr(io.StringIO()):
            return video.get_transcript(URL, ["en"], False, "medium", None)

    def test_falls_back_in_segments_and_drops_silence(self):
        path, tag, _lang = self.run_it()
        self.assertEqual(tag, "gemini")
        self.assertEqual(sorted(Pool.calls), [("0s", "30s", "bulk"), ("30s", "60s", "bulk"), ("60s", "75s", "bulk")])
        self.assertEqual(path.read_text(encoding="utf-8").splitlines(), ["[00:00] 從 0s 開始", "[01:00] 從 60s 開始"])

    def test_resume_only_asks_missing_segments(self):
        Pool.fail_after = 1
        with self.assertRaises(SystemExit) as c:
            self.run_it()
        self.assertEqual(c.exception.code, 3)
        self.assertFalse(list(Path(self.tmp.name).glob("transcript.*.txt")))  # 沒做完不可留下看起來完整的逐字稿
        Pool.fail_after, Pool.calls = None, []
        self.run_it()
        self.assertEqual(len(Pool.calls), 2)

    def test_cap_limits_requests(self):
        with mock.patch.dict(video.CFG, {"geminiTranscriptMaxMinutes": 1}):
            self.run_it()
        self.assertEqual(len(Pool.calls), 2)

    def test_no_key_exits_3_and_other_commands_still_exit_3(self):
        with mock.patch.object(video, "KEYS", {}), self.assertRaises(SystemExit) as c:
            self.run_it()
        self.assertEqual(c.exception.code, 3)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as c:
            video.info_cached(URL)
        self.assertEqual(c.exception.code, 3)


if __name__ == "__main__":
    unittest.main()
