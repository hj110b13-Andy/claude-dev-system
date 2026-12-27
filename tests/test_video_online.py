"""video.py 的線上解析：影片資料、字幕、搜尋、數據、留言、直播、下載、錯誤分流。
不連網：yt-dlp、youtube-transcript-api、YouTube Data API 都換成照官方回應格式手寫的假資料（不是線上抓下來的樣本）。"""
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import types
import unittest
import urllib.error
import urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
spec = importlib.util.spec_from_file_location("video_online_mod", ROOT / "tools" / "video.py")
video = importlib.util.module_from_spec(spec)
spec.loader.exec_module(video)

VID = "aircAruvnKk"
URL = f"https://www.youtube.com/watch?v={VID}"
# YouTube 自動字幕的實際排版（yt-dlp issue #1734 等處可見）：兩行滾動、10 毫秒的停留格、只有一個空白的行、逐字時間標籤
ROLLING = """WEBVTT
Kind: captions
Language: en

00:00:00.160 --> 00:00:03.429 align:start position:0%
 
today<00:00:00.960><c> we</c><00:00:01.520><c> look</c><00:00:02.159><c> at</c><00:00:02.560><c> the</c>

00:00:03.429 --> 00:00:03.439 align:start position:0%
today we look at the
 

00:00:03.439 --> 00:00:05.749 align:start position:0%
today we look at the
robot<00:00:03.760><c> arm</c><00:00:04.000><c> &amp;</c><00:00:04.160><c> its</c>

00:00:05.749 --> 00:00:05.759 align:start position:0%
robot arm &amp; its
 

00:00:05.759 --> 00:00:08.000 align:start position:0%
robot arm &amp; its
controller<00:00:06.100><c> gains</c>
"""


def full_info(**kw):
    d = {"id": VID, "title": "機械手臂控制", "channel": "控制實驗室", "uploader": "lab", "duration": 3725, "upload_date": "20261201",
         "view_count": 12345, "like_count": 67, "comment_count": 8, "description": "第一行\n第二行", "language": "en",
         "chapters": [{"start_time": 0, "end_time": 60, "title": "開場"}, {"start_time": 3600, "end_time": 3725, "title": "結論"}],
         "webpage_url": URL, "extractor": "youtube", "live_status": "not_live", "tags": ["a"], "categories": ["Education"],
         "subtitles": {"zh-TW": [{"ext": "vtt", "url": "https://x/1"}]},
         "automatic_captions": {"en": [{"ext": "vtt"}], "en-orig": [{"ext": "vtt"}]},
         "formats": [{"format_id": "137", "url": "https://x/secret-signed-url"}]}
    d.update(kw)
    return d


class FakeYDL:
    """yt_dlp.YoutubeDL 的替身：info 是要回的資料或要丟的例外；files 是 download 時寫出的檔案（副檔名 → 內容）。"""
    info: object = None
    files: dict = {}
    calls: list = []

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def extract_info(self, url, download=True):
        FakeYDL.calls.append(("info", url, download, self.opts))
        if isinstance(FakeYDL.info, Exception):
            raise FakeYDL.info
        if download:
            self._write()
        return FakeYDL.info

    def download(self, urls):
        FakeYDL.calls.append(("download", urls[0], True, self.opts))
        if isinstance(FakeYDL.info, Exception):
            raise FakeYDL.info
        self._write()

    def _write(self):
        for ext, body in FakeYDL.files.items():
            p = Path(self.opts["outtmpl"].replace("%(ext)s", ext).replace("%(title).120B", "t").replace("%(id)s", VID))
            p.write_bytes(body if isinstance(body, bytes) else body.encode("utf-8"))

    def sanitize_info(self, i):
        return i

    def prepare_filename(self, _i):
        return "nowhere.mp4"


class Resp(io.BytesIO):
    headers: dict = {}


def http_error(code, message, reason="x"):
    body = json.dumps({"error": {"code": code, "message": message, "errors": [{"reason": reason}]}}).encode()
    return urllib.error.HTTPError("https://www.googleapis.com/", code, "x", {}, io.BytesIO(body))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        FakeYDL.info, FakeYDL.files, FakeYDL.calls = full_info(), {}, []
        fake = types.ModuleType("yt_dlp")
        fake.YoutubeDL = FakeYDL
        for p in (mock.patch.object(video, "HOME", self.tmp), mock.patch.object(video, "KEYS", {}),
                  mock.patch.dict(video.CFG, {"cacheDir": "cache"}), mock.patch.dict(sys.modules, {"yt_dlp": fake, "youtube_transcript_api": None}),
                  mock.patch.object(video, "have", lambda m: False)):
            p.start()
            self.addCleanup(p.stop)

    def run_cmd(self, *argv):
        """跑整條命令列（參數檢查 → 子命令），回 (退出碼, stdout, stderr)。"""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                rc = video.main(list(argv))
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue(), err.getvalue()

    def cache(self):
        return self.tmp / "cache" / f"yt_{VID}"


class VttParse(Base):
    def test_youtube_rolling_captions_have_each_line_once(self):
        """原本每句重複兩次、混進「align:start position:0%」、時間晚一格。"""
        got = video._vtt_parse(ROLLING)
        self.assertEqual([t for _s, _e, t in got], ["today we look at the", "robot arm & its", "controller gains"])
        self.assertEqual([s for s, _e, _t in got], [0.16, 3.439, 5.759], "每句的時間是它第一次出現的時間")

    def test_manual_captions_keep_real_repeats_and_substrings(self):
        vtt = ("WEBVTT\n\nNOTE 註解不是字幕\n\n1\n00:01.000 --> 00:02.000\n我不知道\n\n2\n00:05.000 --> 00:06.000\n知道\n\n"
               "3\n00:09.000 --> 00:10.000 line:90%\n- 好\n- 走吧\n\n4\n00:20.000 --> 00:21.000\n知道\n")
        got = video._vtt_parse(vtt)
        self.assertEqual([t for _s, _e, t in got], ["我不知道", "知道", "- 好 - 走吧", "知道"], "短句、隔一段時間重講的句子都要留")
        self.assertEqual(got[0][:2], (1.0, 2.0), "沒有小時的時間格式")

    def test_phrase_spoken_twice_in_a_row_is_kept(self):
        """影片 5--BfvwPlBA 12:10 連講兩次「the fourth element」，第二次是下一句的開頭，原本被當成逐字長出來併掉。"""
        def vtt(second):
            return ("WEBVTT\n\n12:08.000 --> 12:10.000\nand that is\n \n\n12:10.000 --> 12:12.000\nand that is\nthe<12:10.500><c> fourth element</c>\n\n"
                    f"12:12.000 --> 12:12.010\nthe fourth element\n \n\n12:12.010 --> 12:14.000\nthe fourth element\n{second}\n\n"
                    f"12:14.000 --> 12:14.010\n{second}\n \n")
        for second in ("the fourth element is", "the fourth element"):
            self.assertEqual([t for _s, _e, t in video._vtt_parse(vtt(second))], ["and that is", "the fourth element", second])

    def test_not_vtt_or_empty(self):
        self.assertEqual(video._vtt_parse("WEBVTT\n\n"), [])
        self.assertEqual(video._vtt_parse('{"events": []}'), [])


class Info(Base):
    def test_info_cached_keeps_needed_fields_only_and_reuses_cache(self):
        i = video.info_cached(URL)
        self.assertEqual(i["subtitles"], ["zh-TW"])
        self.assertEqual(i["automatic_captions"], ["en", "en-orig"])
        self.assertNotIn("formats", i)
        self.assertNotIn("secret-signed-url", (self.cache() / "info.json").read_text(encoding="utf-8"))
        video.info_cached(URL)
        self.assertEqual(len(FakeYDL.calls), 1, "第二次用快取")
        self.assertFalse(FakeYDL.calls[0][2], "只看資料、不下載")

    def test_broken_cache_is_refetched(self):
        video.cache_dir(URL)
        (self.cache() / "info.json").write_text("{壞", encoding="utf-8")
        self.assertEqual(video.info_cached(URL)["title"], "機械手臂控制")

    def test_info_command_output(self):
        rc, out, _ = self.run_cmd("info", URL)
        self.assertEqual(rc, 0)
        for want in ("標題：機械手臂控制", "頻道：控制實驗室", "長度：01:02:05", "手動字幕：zh-TW", "自動字幕：en, en-orig", "[01:00:00] 結論", "第一行 ⏎ 第二行"):
            self.assertIn(want, out)

    def test_info_with_everything_missing(self):
        FakeYDL.info = {"id": VID, "title": "x"}
        rc, out, _ = self.run_cmd("info", URL)
        self.assertEqual(rc, 0)
        self.assertIn("長度：?", out)
        self.assertIn("手動字幕：無", out)

    def test_bare_video_id_works(self):
        rc, out, _ = self.run_cmd("info", VID)
        self.assertEqual(rc, 0, "search 印出的 ID 可以直接拿來用")
        self.assertEqual(FakeYDL.calls[0][1], URL)

    def test_errors_are_told_apart(self):
        for msg, want in (("ERROR: [youtube] x: Private video. Sign in if you've been granted access", "私人影片"),
                          ("ERROR: [youtube] x: Video unavailable. This video has been removed", "不存在或已下架"),
                          ("ERROR: [youtube] x: Sign in to confirm you’re not a bot.", "擋了這個 IP"),
                          ("HTTP Error 429: Too Many Requests", "擋了這個 IP"), ("ERROR: something else", "yt-dlp 失敗")):
            FakeYDL.info = Exception(msg)
            rc, _out, err = self.run_cmd("info", URL)
            self.assertEqual(rc, 3, msg)
            self.assertIn(want, err, msg)

    def test_missing_ytdlp(self):
        with mock.patch.dict(sys.modules, {"yt_dlp": None}):
            rc, _out, err = self.run_cmd("info", URL)
        self.assertEqual(rc, 2)
        self.assertIn("缺 yt-dlp", err)


class Snip:
    def __init__(self, start, duration, text):
        self.start, self.duration, self.text = start, duration, text


class Track:
    def __init__(self, code, generated, snippets):
        self.language_code, self.is_generated, self._s = code, generated, snippets

    def fetch(self):
        if isinstance(self._s, Exception):
            raise self._s
        return types.SimpleNamespace(snippets=self._s)


class Transcript(Base):
    def api(self, tracks):
        m = types.ModuleType("youtube_transcript_api")

        class Api:
            def list(self, vid):
                if isinstance(tracks, Exception):
                    raise tracks
                return tracks
        m.YouTubeTranscriptApi = Api
        p = mock.patch.dict(sys.modules, {"youtube_transcript_api": m})
        p.start()
        self.addCleanup(p.stop)

    def test_manual_track_via_transcript_api(self):
        self.api([Track("en", True, []), Track("zh-TW", False, [Snip(0.5, 2, "第一句\n換行"), Snip(3661, None, "一小時後")])])
        rc, out, _ = self.run_cmd("transcript", URL, "--full")
        self.assertEqual(rc, 0)
        self.assertIn("YouTube 手動字幕；語言：zh-TW；共 2 行", out)
        self.assertIn("[00:00] 第一句 換行", out)
        self.assertIn("[01:01:01] 一小時後", out)

    def test_grep_prints_time_links_and_range(self):
        self.api([Track("zh-TW", False, [Snip(5, 1, "PID 控制"), Snip(65, 1, "滑模控制"), Snip(130, 1, "結束")])])
        _rc, out, _ = self.run_cmd("transcript", URL, "--grep", "控制")
        self.assertIn(f"[01:05] 滑模控制  {URL}&t=65s", out)
        self.assertIn("命中 2 行", out)
        _rc, out, _ = self.run_cmd("transcript", URL, "--start", "1:00", "--end", "2:00")
        self.assertIn("滑模控制", out)
        self.assertNotIn("PID", out)
        self.assertNotIn("結束", out)

    def test_ytdlp_path_when_transcript_api_absent(self):
        FakeYDL.info = full_info(subtitles={})
        FakeYDL.files = {"en.vtt": ROLLING}
        rc, out, _ = self.run_cmd("transcript", URL, "--full")
        self.assertEqual(rc, 0)
        self.assertIn("站方自動字幕（機器產生，可能有錯）；語言：en；共 3 行", out)
        self.assertEqual(out.count("robot arm & its"), 1)
        opts = FakeYDL.calls[-1][3]
        self.assertTrue(opts["writeautomaticsub"] and not opts["writesubtitles"] and opts["skip_download"])
        self.assertEqual(opts["subtitleslangs"], ["en"])

    def test_ytdlp_path_when_transcript_api_fails(self):
        self.api(RuntimeError("RequestBlocked"))
        FakeYDL.info, FakeYDL.files = full_info(subtitles={}), {"en.vtt": ROLLING}
        rc, out, err = self.run_cmd("transcript", URL)
        self.assertEqual(rc, 0)
        self.assertIn("改用 yt-dlp 看字幕", err)

    def test_track_listed_but_fetch_fails_uses_ytdlp_for_same_track(self):
        """原本直接跳去語音辨識；沒裝辨識的電腦會誤報「沒有字幕」。"""
        self.api([Track("en", True, RuntimeError("PoTokenRequired"))])
        FakeYDL.info, FakeYDL.files = full_info(subtitles={}), {"en.vtt": ROLLING}
        rc, out, err = self.run_cmd("transcript", URL)
        self.assertEqual(rc, 0, err)
        self.assertIn("站方自動字幕", out)

    def test_unknown_language_uses_original_track_not_translation(self):
        FakeYDL.info = full_info(subtitles={}, language=None, automatic_captions={"zh-TW": [], "en": [], "en-orig": [], "ja": []})
        FakeYDL.files = {"en.vtt": ROLLING}
        self.run_cmd("transcript", URL)
        self.assertEqual(FakeYDL.calls[-1][3]["subtitleslangs"], ["en"], "zh-TW 是自動翻譯，不能拿")

    def test_stale_subtitle_of_other_language_is_not_returned(self):
        d = video.cache_dir(URL)
        (d / "sub.ja.vtt").write_text(ROLLING, encoding="utf-8")
        with redirect_stderr(io.StringIO()):
            self.assertIsNone(video._ytdlp_subs(URL, "zh-TW", False), "這次沒抓到就是沒有，不能回上次的日文檔")

    def test_no_captions_and_no_asr(self):
        FakeYDL.info = full_info(subtitles={}, automatic_captions={})
        rc, _out, err = self.run_cmd("transcript", URL)
        self.assertEqual(rc, 3)
        self.assertIn("沒有字幕", err)

    def test_requested_language_not_in_cache_is_fetched(self):
        self.api([Track("zh-TW", False, [Snip(0, 1, "中文")]), Track("en", False, [Snip(0, 1, "english")])])
        self.assertIn("語言：zh-TW", self.run_cmd("transcript", URL)[1])
        self.assertIn("語言：en", self.run_cmd("transcript", URL, "--lang", "en")[1])
        self.assertIn("語言：zh-TW", self.run_cmd("transcript", URL)[1], "沒指定時照偏好語言，不是照檔名字母順序")

    def test_requested_language_beats_better_kind_in_cache(self):
        d = video.cache_dir(URL)
        (d / "transcript.youtube_manual.zh-TW.txt").write_text("[00:00] 中文\n", encoding="utf-8")
        (d / "transcript.youtube_auto.en.txt").write_text("[00:00] english\n", encoding="utf-8")
        self.assertIn("語言：en", self.run_cmd("transcript", URL, "--lang", "en")[1])


class Search(Base):
    def test_ytdlp_search_output(self):
        FakeYDL.info = {"entries": [{"id": VID, "title": "A", "duration": 61.0, "channel": "C", "view_count": 1234567, "url": URL},
                                    {"id": "BBBBBBBBBBB", "title": "直播中", "duration": None, "uploader": "U", "webpage_url": "https://y/B"}]}
        rc, out, _ = self.run_cmd("search", "機械手臂", "-n", "2")
        self.assertEqual(rc, 0)
        self.assertEqual(FakeYDL.calls[0][1], "ytsearch2:機械手臂")
        self.assertIn(f"{VID} | A | 01:01 | C | 觀看 1,234,567 | {URL}", out)
        self.assertIn("BBBBBBBBBBB | 直播中 | 直播/未知 | U | 觀看 ? | https://y/B", out)

    def test_no_result(self):
        FakeYDL.info = {"entries": []}
        self.assertEqual(self.run_cmd("search", "zzz")[0], 0)


class DataApi(Base):
    def setUp(self):
        super().setUp()
        video.KEYS["youtube"] = ["KEY-ONE", "KEY-TWO"]
        self.marks, self.urls = [], []
        outer = self

        class Cooldown:
            def __init__(self, _name):
                pass

            def until(self, _key):
                return 0

            def mark(self, key, *_a):
                outer.marks.append(key)
        for p in (mock.patch.object(video.keypool, "Cooldown", Cooldown), mock.patch.object(video.keypool, "test_mode", lambda: False)):
            p.start()
            self.addCleanup(p.stop)

    def serve(self, *replies):
        it = iter(replies)

        def urlopen(url, timeout=None):
            self.urls.append(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query))
            r = next(it)
            if isinstance(r, Exception):
                raise r
            return Resp(json.dumps(r).encode("utf-8"))
        p = mock.patch.object(video.urllib.request, "urlopen", urlopen)
        p.start()
        self.addCleanup(p.stop)

    def test_stats(self):
        self.serve({"items": [{"snippet": {"title": "T", "channelTitle": "C", "channelId": "UC1", "publishedAt": "2026-12-01T00:00:00Z", "tags": ["x", "y"]},
                               "statistics": {"viewCount": "10"}, "contentDetails": {"duration": "PT1H2M5S"}}]})
        rc, out, _ = self.run_cmd("stats", URL)
        self.assertEqual(rc, 0)
        for want in ("長度：01:02:05", "觀看：10；按讚：隱藏；留言：關閉或隱藏", "標籤：x, y"):
            self.assertIn(want, out)
        self.assertEqual(self.urls[0]["id"], [VID])

    def test_stats_not_found_and_not_youtube(self):
        self.serve({"items": []})
        self.assertEqual(self.run_cmd("stats", URL)[0], 3)
        self.assertEqual(self.run_cmd("stats", "https://example.com/a.mp4")[0], 2)

    def test_quota_moves_to_next_key_without_printing_keys(self):
        self.serve(http_error(403, "The request cannot be completed because you have exceeded your quota.", "quotaExceeded"), {"items": []})
        rc, out, err = self.run_cmd("comments", URL)
        self.assertEqual(rc, 0)
        self.assertEqual([u["key"][0] for u in self.urls], ["KEY-ONE", "KEY-TWO"])
        self.assertEqual(self.marks, ["KEY-ONE"])
        self.assertNotIn("KEY-ONE", out + err)

    def test_invalid_key_moves_on_and_all_bad_stops(self):
        self.serve(http_error(400, "API key not valid. Please pass a valid API key."), http_error(400, "API key not valid."))
        rc, out, err = self.run_cmd("stats", URL)
        self.assertEqual(rc, 3)
        self.assertIn("每把金鑰都不能用", err)
        self.assertEqual(self.marks, [], "金鑰無效不是冷卻")
        self.assertNotIn("KEY-", out + err)

    def test_other_errors_do_not_burn_next_key(self):
        self.serve(http_error(403, "The video has disabled comments.", "commentsDisabled"))
        rc, _out, err = self.run_cmd("comments", URL)
        self.assertEqual((rc, len(self.urls)), (3, 1))
        self.assertIn("disabled comments", err)
        self.serve(urllib.error.URLError("no route"))
        rc, _out, err = self.run_cmd("stats", URL)
        self.assertEqual(rc, 3)
        self.assertIn("連不上", err)

    def test_comments_output(self):
        c = {"authorDisplayName": "小明", "likeCount": 3, "publishedAt": "2026-12-02T01:00:00Z", "textDisplay": "很好\n懂了"}
        self.serve({"items": [{"snippet": {"topLevelComment": {"snippet": c}}}]})
        _rc, out, _ = self.run_cmd("comments", URL, "-n", "500", "--order", "time")
        self.assertIn("- 小明（👍3，2026-12-02）：很好 懂了", out)
        self.assertEqual((self.urls[0]["maxResults"], self.urls[0]["order"]), (["100"], ["time"]))

    def test_api_search(self):
        self.serve({"items": [{"id": {"videoId": VID}, "snippet": {"title": "T", "channelTitle": "C", "publishedAt": "2026-12-01T00:00:00Z"}}]})
        rc, out, _ = self.run_cmd("search", "PID", "--api", "--date", "week", "-n", "99")
        self.assertEqual(rc, 0)
        self.assertIn(f"{VID} | T | C | 2026-12-01 | {URL}", out)
        self.assertEqual(self.urls[0]["maxResults"], ["50"])
        self.assertRegex(self.urls[0]["publishedAfter"][0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_no_key(self):
        video.KEYS.clear()
        rc, _out, err = self.run_cmd("stats", URL)
        self.assertEqual(rc, 2)
        self.assertIn("沒有 `youtube` 金鑰", err)

    def test_durations(self):
        for s, want in (("PT5S", "00:05"), ("PT1H2M5S", "01:02:05"), ("P1DT2H", "26:00:00"), ("P2D", "48:00:00"), ("PT0S", "00:00"), ("", "?"), ("P", "P"), ("abc", "abc")):
            self.assertEqual(video.iso_duration(s), want, s)


class LiveAndDownload(Base):
    def test_live_picks_best_video_under_limit_and_best_audio(self):
        FakeYDL.info = full_info(is_live=True, live_status="is_live", formats=[
            {"vcodec": "avc1", "acodec": "none", "height": 1080, "url": "v1080"}, {"vcodec": "avc1", "acodec": "none", "height": 720, "url": "v720"},
            {"vcodec": "avc1", "acodec": "none", "height": 360, "url": "v360"}, {"vcodec": "none", "acodec": "mp4a", "abr": 48, "url": "a48"},
            {"vcodec": "none", "acodec": "mp4a", "abr": 128, "url": "a128"}])
        seen = []

        def run(cmd, **_kw):
            seen.append(cmd)
            Path(cmd[-1]).write_bytes(b"x")
            return types.SimpleNamespace(returncode=0, stderr="")
        with mock.patch.object(video, "find_ffmpeg", lambda: "ffmpeg"), mock.patch.object(video.subprocess, "run", run), redirect_stderr(io.StringIO()):
            out = video.capture_live(URL, 5)
        self.assertTrue(out.exists())
        cmd = seen[-1]
        self.assertEqual([cmd[i + 1] for i, x in enumerate(cmd) if x == "-i"], ["v720", "a128"])
        self.assertEqual(cmd[cmd.index("-t") + 1], "10", "最少錄 10 秒")

    def test_live_on_finished_video(self):
        with mock.patch.object(video, "find_ffmpeg", lambda: "ffmpeg"):
            rc, _out, err = self.run_cmd("transcript", URL, "--live", "30")
        self.assertEqual(rc, 2)
        self.assertIn("不是進行中的直播", err)

    def test_download_for_analysis_names_and_reuses_file(self):
        FakeYDL.files = {"mp4": b"movie"}
        p = video.download(URL, "video")
        self.assertEqual((p.name, p.read_bytes()), ("video.mp4", b"movie"))
        self.assertIn("height<=720", FakeYDL.calls[-1][3]["format"])
        n = len(FakeYDL.calls)
        video.download(URL, "video")
        self.assertEqual(len(FakeYDL.calls), n, "已有就不重抓")

    def test_download_nothing_written(self):
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as c:
            video.download(URL, "video")
        self.assertEqual(c.exception.code, 3)
        self.assertIn("找不到檔案", err.getvalue())

    def test_download_command(self):
        out_dir = self.tmp / "dl"
        out_dir.mkdir()
        f = out_dir / "t.mp4"
        FakeYDL.info = full_info(width=1920, height=1080, requested_downloads=[{"filepath": str(f)}])
        f.write_bytes(b"0" * 2_000_000)
        rc, out, _ = self.run_cmd("download", URL, "--out", str(out_dir), "--max-height", "1080")
        self.assertEqual(rc, 0)
        self.assertIn(f"已下載：{f}", out)
        self.assertIn("畫質：1920x1080；長度：01:02:05；大小：2 MB", out)
        self.assertIn("[height<=1080]", FakeYDL.calls[-1][3]["format"])

    def test_download_errors(self):
        for msg, want in (("This video is DRM protected", "DRM"), ("Use --cookies for the authentication", "cookie"),
                          ("Unable to extract initial state", "抓取器目前壞了"), ("Video unavailable", "不存在或已下架")):
            FakeYDL.info = Exception(msg)
            rc, _out, err = self.run_cmd("download", URL, "--out", str(self.tmp))
            self.assertEqual(rc, 3, msg)
            self.assertIn(want, err, msg)


if __name__ == "__main__":
    unittest.main()
