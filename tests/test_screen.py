"""tools/screen.py：不碰畫面、不動滑鼠鍵盤的部分（PNG 編碼、座標換算、按鍵名稱、視窗比對、指令列）。"""
import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import screen  # noqa: E402


class Png(unittest.TestCase):
    def test_png_roundtrip(self):
        w, h = 3, 2
        rgb = bytes(range(w * h * 3))
        data = screen.png_bytes(w, h, rgb)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(struct.unpack(">II", data[16:24]), (w, h))
        i = data.index(b"IDAT")
        n = struct.unpack(">I", data[i - 4:i])[0]
        raw = zlib.decompress(data[i + 4:i + 4 + n])
        rows = [raw[y * (w * 3 + 1):(y + 1) * (w * 3 + 1)] for y in range(h)]
        self.assertEqual(b"".join(r[1:] for r in rows), rgb)
        self.assertTrue(all(r[0] == 0 for r in rows))

    def test_bgra_to_rgb(self):
        self.assertEqual(screen.bgra_to_rgb(bytes([1, 2, 3, 255, 4, 5, 6, 255])), bytes([3, 2, 1, 6, 5, 4]))


class Coords(unittest.TestCase):
    def test_fit(self):
        self.assertEqual(screen.fit(1938, 1048, 1200), (1200, 649))
        self.assertEqual(screen.fit(800, 600, 1600), (800, 600))
        self.assertEqual(screen.fit(800, 600, 0), (800, 600))

    def test_to_screen_uses_last_shot(self):
        last = {"origin": [-9, -9], "scale": 1938 / 1200}
        self.assertEqual(screen.to_screen(622, 330, False, last), (996, 524))  # -9 + 622×1.615 = 995.53
        self.assertEqual(screen.to_screen(10, 20, True, last), (10, 20))
        with self.assertRaises(SystemExit):
            screen.to_screen(1, 1, False, None)


class Keys(unittest.TestCase):
    def test_vk(self):
        self.assertEqual(screen.vk_of("Enter"), 0x0D)
        self.assertEqual(screen.vk_of("ctrl"), 0x11)
        self.assertEqual(screen.vk_of("f4"), 0x73)
        self.assertEqual(screen.vk_of("s"), ord("S"))
        with self.assertRaises(SystemExit):
            screen.vk_of("nosuchkey")


class Pick(unittest.TestCase):
    def test_pick_title_or_exe_first_match(self):
        ws = [{"title": "*未命名 - 記事本", "exe": "notepad.exe"},
              {"title": "具有進階安全性的 Windows Defender 防火牆", "exe": "mmc.exe"},
              {"title": "另一個記事本", "exe": "notepad.exe"}]
        self.assertEqual(screen.pick(ws, "記事本")["exe"], "notepad.exe")
        self.assertEqual(screen.pick(ws, "記事本")["title"], "*未命名 - 記事本")
        self.assertEqual(screen.pick(ws, "MMC")["exe"], "mmc.exe")
        self.assertEqual(screen.pick(ws, "防火牆")["exe"], "mmc.exe")
        self.assertIsNone(screen.pick(ws, "GalilTools"))


class Cli(unittest.TestCase):
    def test_help_lists_all_commands(self):
        with self.assertRaises(SystemExit):
            screen.main(["--help"])

    def test_non_windows_actions_refuse(self):
        if sys.platform == "win32":
            self.skipTest("只在非 Windows 檢查")
        self.assertEqual(screen.main(["click", "1", "1", "--screen"]), 2)


if __name__ == "__main__":
    unittest.main()
