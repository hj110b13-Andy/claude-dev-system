"""tools/doctrans：2026-12-04 KSZ8863 規格書翻譯實際踩到的坑，各寫一個測試固定下來（不呼叫 Gemini、不需 pymupdf／markdown）。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from doctrans_lib import check, common, makepdf  # noqa: E402


class FixTables(unittest.TestCase):
    def test_caption_row_moved_out_and_columns_kept(self):
        # 使用者回報「表 3-1 少了 2.0V／1.2V 那欄」：表名被放成 1 欄的表頭，其餘儲存格被 Markdown 丟掉
        md = "| 表 3-1：光纖信號閾值 |\n| :--- |\n| 暫存器 192 | 閾值 |\n| 1 | 2.0V |\n| 0 | 1.2V |"
        out = makepdf.fix_tables(md)
        self.assertIn("**表 3-1：光纖信號閾值**", out)
        self.assertIn("| 1 | 2.0V |", out)
        self.assertIn("| 暫存器 192 | 閾值 |\n| --- | --- |", out)

    def test_blank_line_inserted_before_table(self):
        # 表 4-14：表名行緊貼表格，整張表變成一段文字
        out = makepdf.fix_tables("TABLE 4-14: OFFSETS\n| Offset | Name |\n| --- | --- |\n| 0x0 | Rx |")
        self.assertIn("OFFSETS\n\n| Offset | Name |", out)

    def test_header_padded_to_widest_row(self):
        out = makepdf.fix_tables("| A | B |\n| --- | --- |\n| 1 | 2 | 3 |")
        self.assertTrue(out.splitlines()[0].count("|") == 4)


class CleanLatex(unittest.TestCase):
    def test_escaped_underscore_and_sim(self):
        self.assertEqual(makepdf.clean_latex(r"$V_{DDA\_3.3}$"), "V<sub>DDA_3.3</sub>")
        self.assertIn("～", makepdf.clean_latex(r"$GND \sim V_{DDIO}$"))

    def test_pipe_escaped_so_table_columns_survive(self):
        self.assertEqual(makepdf.split_row("| " + makepdf.clean_latex("$|I_{OZ}|$") + " | x |"), ["\\|I<sub>OZ</sub>\\|", "x"])

    def test_money_untouched(self):
        self.assertEqual(makepdf.clean_latex("價格 $5 與 $6"), "價格 $5 與 $6")


class Verify(unittest.TestCase):
    def test_bit_and_byte_stay_different(self):
        # 使用者：「bytes和bit 不是本來就不同嗎?」——中英文同單位視為相同，但 bit≠byte
        self.assertEqual(check.norm("1518 bytes"), check.norm("1518 位元組"))
        self.assertNotIn(check.norm("1518bytes"), check.norm("最大長度 1518 位元"))

    def test_review_fix_changing_numbers_not_auto_applied(self):
        # 審閱模型把「30-16」改成「15-16」、編造 2.28／2.52：改到數字的修正一律交人工
        self.assertFalse(check.auto_ok("| 30-16 | Reserved |", "| 15-16 | Reserved |"))
        self.assertFalse(check.auto_ok("— | 2.4 —", "2.28 | 2.4 | 2.52"))
        self.assertTrue(check.auto_ok("使用 FID 標籤？", "使用 FID 旗標？"))
        self.assertTrue(check.auto_ok("暫存器 196 的 bit 3", "暫存器 196 的位元 3"))

    def test_register_range_split(self):
        # 譯文把 registers 175-186 寫成 17-186，舊規則抓不到
        self.assertEqual(check.items("set by the registers 175-186 bit [7]")["暫存器"], {"175", "186"})


class Figures(unittest.TestCase):
    def test_transcribed_figure_becomes_marker(self):
        md = "#### 圖 3-4：流程圖\n\n```\n[開始] -> x\n```\n下一段"
        self.assertEqual(makepdf.normalize_figs(md), "[[FIG 3-4]]\n下一段")


class Regions(unittest.TestCase):
    def test_auto_regions_chapters_and_kind(self):
        lines = ["COVER", "1.0 Introduction ........ 4", "1.0 INTRODUCTION", "x", "4.0 REGISTER DESCRIPTIONS", "y", "8.0 RESET CIRCUIT"]
        r = common.auto_regions(lines)
        self.assertEqual([(x["start"], x["kind"]) for x in r], [(1, "deep"), (3, "deep"), (5, "table"), (7, "deep")])


class CheckCells(unittest.TestCase):
    def test_lost_cell_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "source").mkdir()
            (root / "source" / "source_en.md").write_text("x", encoding="utf-8")
            (root / "doctrans.json").write_text(json.dumps({"pdf": "x.pdf", "regions": [{"start": 1, "end": 1, "name": "a", "kind": "deep"}]}), encoding="utf-8")
            d = common.Doc(root)
            (d.chunks / "001.md").write_text("| a | b |\n| --- | --- |\n| 1 | 2.0V |", encoding="utf-8")
            self.assertEqual(makepdf.check_cells(d, "<table><tr><td>a</td><td>b</td></tr><tr><td>1</td><td>2.0V</td></tr></table>"), [])
            self.assertTrue(makepdf.check_cells(d, "<table><tr><td>a</td><td>b</td></tr><tr><td>1</td></tr></table>"))


class CheckEnv(unittest.TestCase):
    def test_missing_key_reported(self):
        # 使用者：「別台電腦安裝全域優化系統後…也能像這台電腦這個對話一樣處理嗎?」——新電腦缺金鑰要明確列出補法
        import io, os
        from contextlib import redirect_stdout
        from unittest import mock
        import importlib.util
        spec = importlib.util.spec_from_file_location("doctrans_cli", Path(__file__).resolve().parent.parent / "tools" / "doctrans.py")
        cli = importlib.util.module_from_spec(spec); spec.loader.exec_module(cli)
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "", "CLAUDE_CONFIG_DIR": str(Path(tempfile.gettempdir()) / "no-such-claude")}), redirect_stdout(buf):
            rc = cli.check_env()
        self.assertEqual(rc, 1)
        self.assertIn("❌ Gemini 金鑰", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
