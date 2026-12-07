"""tools/doctrans：2026-12-04 KSZ8863 規格書翻譯實際踩到的坑，各寫一個測試固定下來（不呼叫 Gemini、不需 pymupdf／markdown）。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from doctrans_lib import check, common, figures, makepdf  # noqa: E402


class Vendors(unittest.TestCase):
    """使用者：「幫我支援 TI、ST 這類其他廠牌的規格書格式。」——2026-12-07 用 LM317、TPS54331（TI）、STM32F103C8、LD1117（ST）實測的格式。"""

    def test_ti_chapters_ignore_footer_page_numbers_and_pin_rows(self):
        # TI 每頁頁尾「2 Submit Document Feedback Copyright ©…」的頁碼會排成 2、4、6… 的遞增串；腳位表「1 ADJUST」也像章
        lines = ["LM317", "2 Applications", "x", "4 Device Comparison Table", "5 Pin Configuration and Functions", "1 ADJUST",
                 "2 Submit Document Feedback Copyright © 2025 Texas Instruments Incorporated", "6 Specifications",
                 "4 Submit Document Feedback Copyright © 2025 Texas Instruments Incorporated", "7 Detailed Description",
                 "8 Application and Implementation", "9 Device and Documentation Support"]
        nums = [h[1] for h in common.chapter_heads(lines)]
        self.assertEqual(nums, [2, 4, 5, 6, 7, 8, 9])

    def test_st_chapters_ignore_mhz_and_pin_labels(self):
        lines = ["1 Introduction . . . . . 9", "1 Introduction", "2 Description", "8 MHz", "3 Pinouts and pin description",
                 "32 PA11", "4 Memory mapping", "5 Electrical characteristics", "24 MHz, one wait state"]
        self.assertEqual([h[1] for h in common.chapter_heads(lines)], [1, 2, 3, 4, 5])

    def test_microchip_dot0_style_kept(self):
        heads = common.chapter_heads(["1.0 INTRODUCTION", "2.0 PIN DESCRIPTION", "3.0 FUNCTIONAL DESCRIPTION"])
        self.assertTrue(all(h[3] for h in heads))

    def test_captions_and_noise(self):
        for s, fid in (("FIGURE 3-1: TYPICAL", "3-1"), ("Figure 7-1. Functional Block Diagram", "7-1"), ("Figure 12. Clock tree", "12"), ("Figure 5: x", "5")):
            self.assertEqual(common.CAP_FIG.match(s).group(1), fid)
        self.assertEqual(common.CAP_TAB.match("Table 6-1. Absolute Maximum Ratings").group(1), "6-1")
        import re
        for s in ("DS5319 Rev 20 11/115", "DocID2572 Rev 38", "Product Folder Links: LM317", "DS00002335C-page 11", "11/115"):
            self.assertTrue(re.search(common.NOISE_DEFAULT, s), s)
        for s in ("10/100 MAC 1", "Reserved", "0.1 µF"):  # 圖裡的「10/100」曾被當成頁碼
            self.assertFalse(re.search(common.NOISE_DEFAULT, s), s)

    def test_section_heading_not_capacitor_label(self):
        self.assertIsNone(figures.HEAD.match("0.1 F μ 10 F μ"))
        self.assertEqual(figures.HEAD.match("3.4.5 802.1P PRIORITY").group(1), "3.4.5")  # Microchip 小節後面接數字

    def test_table_caption_and_figure_marker_any_vendor(self):
        out = makepdf.fix_tables("Table 5. Thermal data\n| a | b |\n| --- | --- |\n| 1 | 2 |")
        self.assertIn("Thermal data\n\n| a | b |", out)
        self.assertEqual(makepdf.normalize_figs("#### 圖 12：時脈樹\n\n```\nx\n```\n"), "[[FIG 12]]\n")
        toc: list = []
        html = makepdf.relevel("<h2>6 規格</h2><h3>6.1 絕對最大額定值</h3>", toc, dot0=False)
        self.assertIn('<span class="num">6</span>', html)  # TI／ST 章號不加 .0
        self.assertIn('<span class="num">3.0</span>', makepdf.relevel("<h2>3 功能說明</h2>", [], dot0=True))


class VendorsAdiNxp(unittest.TestCase):
    """使用者：「也幫我支援 ADI、NXP 的規格書格式」——2026-12-07 用 ADI ADXL345、NXP PCA9685 實測。"""

    def test_outline_chapters_unnumbered_adi_and_nxp_contents_skipped(self):
        # ADI 章沒有編號，靠 PDF 書籤；NXP 把目錄放最後「22. Contents」要排除；TI 雙欄封面「1 Features 3 Description」擠一行
        lines = ["ADXL345", "FEATURES GENERAL DESCRIPTION", "x", "TABLE OF CONTENTS", "Specifications ..... 3",
                 "SPECIFICATIONS", "y", "THEORY OF OPERATION", "z", "REGISTER MAP", "w", "Contents"]
        toc = [[1, "FEATURES", 1], [1, "TABLE OF CONTENTS", 2], [1, "SPECIFICATIONS", 3], [2, "Sub", 3],
               [1, "THEORY OF OPERATION", 5], [1, "REGISTER MAP", 9], [1, "22. Contents", 30]]
        heads = common.outline_heads(toc, lines)
        self.assertEqual([(h[0], h[1], h[2]) for h in heads],
                         [(2, None, "FEATURES"), (6, None, "SPECIFICATIONS"), (8, None, "THEORY OF OPERATION"), (10, None, "REGISTER MAP")])
        regs = common.auto_regions(lines, toc)
        self.assertEqual([r["name"] for r in regs], ["封面特色與目錄", "Features", "Specifications", "Theory Of Operation", "Register Map"])
        self.assertEqual([r["kind"] for r in regs][2], "table")

    def test_nxp_formats(self):
        self.assertEqual(common.CAP_FIG.match("Fig 1. Block diagram of PCA9685").group(1), "1")
        heads = common.chapter_heads(["1. General description", "2. Features and benefits", "3. Applications"])
        self.assertEqual([h[1] for h in heads], [1, 2, 3])
        self.assertFalse(any(h[3] for h in heads))  # 「1.」不是 Microchip 的「1.0」
        import re
        for s in ("Product data sheet Rev. 4 — 16 April 2015 2 of 52", "Rev. 0 | Page 2 of 24",
                  "All information provided in this document is subject to legal disclaimers."):
            self.assertTrue(re.search(common.NOISE_DEFAULT, s), s)

    def test_header_on_most_pages_is_noise(self):
        # NXP 每頁頁首「NXP Semiconductors」「16-channel, 12-bit PWM … controller」不含型號，靠出現在六成以上頁面判斷
        lines = ["NXP Semiconductors"] * 40 + ["16-channel, 12-bit PWM Fm+ I2C-bus LED controller"] * 40 + ["Reserved"] * 10
        noise = common.detect_noise(lines, "PCA9685", 52)
        self.assertIn("NXP Semiconductors", noise)
        self.assertNotIn("Reserved", noise)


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
        # 章號要依序遞增（最多跳一章）才算章——0.44.0 起為了排除 TI／ST 內文的「8 MHz」「1 ADJUST」
        lines = ["COVER", "1.0 Introduction ........ 4", "1.0 INTRODUCTION", "x", "2.0 REGISTER DESCRIPTIONS", "y", "3.0 RESET CIRCUIT"]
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
