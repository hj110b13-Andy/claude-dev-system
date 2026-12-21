"""tools/doctrans：2026-12-04 KSZ8863 規格書翻譯實際踩到的坑，各寫一個測試固定下來（不呼叫 Gemini、不需 pymupdf／markdown）。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from doctrans_lib import check, common, figures, makepdf  # noqa: E402


def pad(lines: list, n: int = 10) -> list:
    """每行後面補 n 行內文：真實規格書的章之間都有內文（章距太密會被當成編號清單，見 Vendors3.test_dense_numbered_list_not_chapters）。"""
    return [x for l in lines for x in [l] + ["body text"] * n]


class Vendors(unittest.TestCase):
    """使用者：「幫我支援 TI、ST 這類其他廠牌的規格書格式。」——2026-12-07 用 LM317、TPS54331（TI）、STM32F103C8、LD1117（ST）實測的格式。"""

    def test_ti_chapters_ignore_footer_page_numbers_and_pin_rows(self):
        # TI 每頁頁尾「2 Submit Document Feedback Copyright ©…」的頁碼會排成 2、4、6… 的遞增串；腳位表「1 ADJUST」也像章
        lines = ["LM317", "2 Applications", "x", "4 Device Comparison Table", "5 Pin Configuration and Functions", "1 ADJUST",
                 "2 Submit Document Feedback Copyright © 2025 Texas Instruments Incorporated", "6 Specifications",
                 "4 Submit Document Feedback Copyright © 2025 Texas Instruments Incorporated", "7 Detailed Description",
                 "8 Application and Implementation", "9 Device and Documentation Support"]
        nums = [h[1] for h in common.chapter_heads(pad(lines))]
        self.assertEqual(nums, [2, 4, 5, 6, 7, 8, 9])

    def test_st_chapters_ignore_mhz_and_pin_labels(self):
        lines = ["1 Introduction . . . . . 9", "1 Introduction", "2 Description", "8 MHz", "3 Pinouts and pin description",
                 "32 PA11", "4 Memory mapping", "5 Electrical characteristics", "24 MHz, one wait state"]
        self.assertEqual([h[1] for h in common.chapter_heads(pad(lines))], [1, 2, 3, 4, 5])

    def test_microchip_dot0_style_kept(self):
        heads = common.chapter_heads(pad(["1.0 INTRODUCTION", "2.0 PIN DESCRIPTION", "3.0 FUNCTIONAL DESCRIPTION"]))
        self.assertTrue(heads and all(h[3] for h in heads))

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
        heads = common.chapter_heads(pad(["1. General description", "2. Features and benefits", "3. Applications"]))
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


class Vendors3(unittest.TestCase):
    """使用者：「也幫我支援 Infineon、Renesas 的規格書格式」——2026-12-07 用 Infineon TLE4964-2K、Renesas RL78/I1D、
    Renesas（Intersil）ISL29125 實測。"""

    def test_captions_infineon_renesas_and_false_hits(self):
        self.assertEqual(common.CAP_FIG.match("Figure 2\nPin configuration and center of sensitive area").group(1), "2")  # Infineon 沒標點、分兩行
        self.assertEqual(common.CAP_TAB.match("Table 2\nPin description PG-SC59-3-5").group(1), "2")
        m = common.CAP_FIG.match("Figure 1 - 1 Part Number, Memory Size, and Package of RL78/I1D")  # Renesas 號碼中間有空白
        self.assertEqual(common.cap_id(m.group(1)), "1-1")
        self.assertEqual(m.group(2), "Part Number, Memory Size, and Package of RL78/I1D")
        for s in ("Figure 8-1  shows a reset circuit", "Figure 7-1 shows", "Figure 5", "Figure 5\nFigure 7"):
            self.assertIsNone(common.CAP_FIG.match(s), s)  # KSZ 左右對齊內文、ADI 換行後的交互參照

    def test_footers(self):
        import re
        for s in ("Data Sheet 7 Revision 1.2, 2019-12-20", "R01DS0244EJ0241 Rev. 2.41 Page 36 of 103", "Page 36 of 103", "FN8424.2"):
            self.assertTrue(re.search(common.NOISE_DEFAULT, s), s)
        self.assertFalse(re.search(common.NOISE_DEFAULT, "Revision 1.2 2019-12-20 Updated text and figure in Chapter2.6"))

    def test_footer_merged_into_table_row_and_orphan_separator(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "source").mkdir()
            src = ["intro", "| Data Sheet | | 7 | | Revision 1.2, 2019-12-20 |", "| --- | --- | --- | --- | --- |",
                   "| RL78/I1D | | 2. ELECTRICAL SPECIFICATIONS |", "| --- | --- | --- |", "| 2.5 Peripheral Functions | | |",
                   "| a | b |", "| --- | --- |", "| 1 | 2 |"]
            (root / "source" / "source_en.md").write_text("\n".join(src), encoding="utf-8")
            cfg = {"pdf": "x.pdf", "title": "RL78/I1D", "noise_lines": ["RL78/I1D 2. ELECTRICAL SPECIFICATIONS"],
                   "regions": [{"start": 1, "end": 99, "name": "a", "kind": "deep"}]}
            (root / "doctrans.json").write_text(json.dumps(cfg), encoding="utf-8")
            text = common.Doc(root).build_chunks()[0]["text"]
        self.assertEqual(text.splitlines(), ["intro", "| 2.5 Peripheral Functions | | |", "| a | b |", "| --- | --- |", "| 1 | 2 |"])

    def test_chapter_name_headers(self):
        heads = [(10, 1, "Product description", False), (40, 2, "Functional description", False), (90, None, "SPECIFICATIONS", False)]
        lines = ["2 Functional description", "Functional description", "Functional description", "SPECIFICATIONS", "SPECIFICATIONS",
                 "| TLE4964-2K | | Product description |", "| TLE4964-2K | Product description |"]
        noise = common.detect_noise(lines, "TLE4964-2K", 27, heads)
        self.assertIn("Functional description", noise)  # Infineon 每頁頁首的章名
        self.assertIn("TLE4964-2K Product description", noise)  # 「型號＋章名」併進表格列（Renesas「RL78/I1D 2. …」同理）
        self.assertNotIn("2 Functional description", noise)  # 真正的章標題
        self.assertNotIn("SPECIFICATIONS", noise)  # ADI 沒編號的章標題本身

    def test_dense_numbered_list_not_chapters_and_lists_of_figures_skipped(self):
        # Intersil 封裝圖附註「1 Dimensions are in millimeters.」…「6 …」連續 6 行，曾被當成 6 章
        notes = ["1 Dimensions are in millimeters.", "2 Dimensioning and tolerancing conform to ASME", "3 Unless otherwise specified",
                 "4 Dimension applies to the metallized terminal", "5 Tiebar shown is a non-functional feature", "6 The configuration of pin"]
        self.assertEqual(common.chapter_heads(["cover"] * 200 + notes), [])
        self.assertTrue(common.SKIP_OUTLINE.search("List of tables") and common.SKIP_OUTLINE.search("List of figures"))

    def test_uncaptioned_figure_markers_follow_titles_in_order(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "source").mkdir()
            (root / "figs").mkdir()
            src = ["Interrupt Request Input Timing", "tINTL", "Simplified SPI (CSI) mode connection diagram", "x",
                   "Simplified SPI (CSI) mode connection diagram", "(Slave Transmission)", "y"]
            (root / "source" / "source_en.md").write_text("\n".join(src), encoding="utf-8")
            figs = [{"id": "P36-1", "uncaptioned": True, "title": "Interrupt Request Input Timing"},
                    {"id": "P44-1", "uncaptioned": True, "title": "Simplified SPI (CSI) mode connection diagram"},
                    {"id": "P46-1", "uncaptioned": True, "title": "Simplified SPI (CSI) mode connection diagram (Slave Transmission)"},
                    {"id": "3", "title": "Captioned"}]
            (root / "figs" / "figs.json").write_text(json.dumps(figs), encoding="utf-8")
            (root / "doctrans.json").write_text(json.dumps({"pdf": "x.pdf", "regions": [{"start": 1, "end": 99, "name": "a", "kind": "deep"}]}), encoding="utf-8")
            d = common.Doc(root)
            lines = d.source_lines()
            self.assertEqual(len(lines), len(src))  # 不新增行，regions 行號不位移
            self.assertEqual(lines[0], "Interrupt Request Input Timing\n[[FIG P36-1]]")
            self.assertEqual(lines[2].splitlines()[1], "[[FIG P44-1]]")
            self.assertEqual(lines[4].splitlines()[1], "[[FIG P46-1]]")  # 兩行的標題對第一行、同名標題依序
            self.assertNotIn("[[FIG 3]]", "\n".join(lines))  # 有圖說的圖照舊由 Gemini 輸出標記
            html = makepdf.fig_html(d, {"id": "P36-1", "uncaptioned": True, "title": "中斷時序", "rect": [0, 0, 100, 50]}, {})
            self.assertNotIn("圖 P36-1", html)
        # Gemini 照抄原文「Figure2」寫成 [[Figure2]]／[[Figure 2]] → 統一成標準標記
        self.assertEqual(makepdf.normalize_figs("[[Figure2]]\n[[Figure 3-1]]\n[[FIG P36-1]]"), "[[FIG 2]]\n[[FIG 3-1]]\n[[FIG P36-1]]")

    def test_heading_needs_bold_or_bigger(self):
        # Infineon 圖裡的尺寸「1.32 Pin 1」、表格儲存格「3.0 V ~ 32 V」「2.0 Mbps」是內文字級的細字，不是小節
        blk = lambda t, bold, size=11.0: {"text": t, "size": size, "bold": bold, "rot": False, "rect": (0, 0, 100, 10)}  # noqa: E731
        self.assertIsNone(figures._heading(blk("1.32\nPin 1", False, 10.6), 11.0))
        self.assertIsNone(figures._heading(blk("2.0\nMbps", False, 8.0), 8.0))
        self.assertIsNone(figures._heading(blk("1.5\n±0.1", True), 11.0))
        self.assertEqual(figures._heading(blk("2.2\nPin configuration (top view)", True), 11.0).group(1), "2.2")
        self.assertEqual(figures._heading(blk("3.4.5 802.1P PRIORITY", True), 11.0).group(1), "3.4.5")


class Vendors4(unittest.TestCase):
    """使用者：「也幫我支援 onsemi、Microchip 舊 Atmel 的規格書格式」——2026-12-07 用 onsemi NCP1117、LM358 與
    Atmel ATtiny25/45/85、AT24C256C 實測。"""

    def test_onsemi_footer(self):
        import re
        for s in ("3 Your Opinion Matters", "Share Feedback", "www.onsemi.com Share Feedback",
                  "ATtiny25/45/85 [DATASHEET] 2", "2 AT24C256C [DATASHEET]", "AT24C256C [DATASHEET]  5"):  # Atmel 頁尾
            self.assertTrue(re.search(common.NOISE_DEFAULT, s), s)
        self.assertFalse(re.search(common.NOISE_DEFAULT, "See the ATtiny85 [DATASHEET] for details"))

    def test_short_repeated_chart_words_not_headers(self):
        # onsemi 曲線圖裡每頁都有的「out」、訂購表的「(Pb−Free)」不是頁首（濾掉會讓表格掉格）；KSZ 的「Reserved」同理
        lines = ["out"] * 12 + ["(Pb−Free)"] * 12 + ["Reserved"] * 12 + ["NXP Semiconductors"] * 12
        noise = common.detect_noise(lines, "NCP1117", 16)
        self.assertEqual(noise, ["NXP Semiconductors"])

    def test_orphan_markers_removed_and_reported(self):
        # Gemini 替原書沒圖說的方塊圖自編「[[FIG 3-1]]」、封裝圖寫「[[FIG]]」：對不到圖，移除並回報（2026-12-07 AT24C256C）
        html, found = makepdf.strip_orphans("<p>[[FIG 3-1]]</p><p>文字</p><p><code>[[FIG]]</code></p>")
        self.assertEqual(html, "<p>文字</p>")
        self.assertEqual(found, ["3-1", "（無編號）"])

    def test_no_chapters_means_one_region(self):
        self.assertEqual([r["name"] for r in common.auto_regions(["a", "b"], heads=[])], ["全文"])

    @unittest.skipUnless(__import__("importlib").util.find_spec("pymupdf"), "需要 pymupdf")
    def test_text_chapters_confirmed_by_font(self):
        # 沒書籤時文字偵測到的章，要在 PDF 上是粗體或大字：onsemi 圖裡標籤「4 CRf R1 R2 …」、封裝附註「5 Dimension E …」是細字
        import pymupdf
        with tempfile.TemporaryDirectory() as td:
            pdf = Path(td) / "x.pdf"
            d = pymupdf.open()
            pg = d.new_page()
            y = 60
            for t, font, size in (("1 Introduction", "hebo", 14), ("2 Pin Description", "hebo", 14), ("3 Electrical Specs", "hebo", 14),
                                  ("4 CRf R1 R2 follower", "helv", 7), ("5 Dimension E Is Measured", "helv", 7)):
                pg.insert_text((50, y), t, fontname=font, fontsize=size)
                y += 30
            for k in range(30):
                pg.insert_text((50, y + k * 12), "Body text paragraph line used to set the body font size here.", fontname="helv", fontsize=9)
            d.save(pdf)
            heads = [(1, 1, "Introduction", False), (20, 2, "Pin Description", False), (40, 3, "Electrical Specs", False),
                     (60, 4, "CRf R1 R2 follower", False), (80, 5, "Dimension E Is Measured", False)]
            self.assertEqual([h[1] for h in figures.confirm_chapters(pdf, heads)], [1, 2, 3])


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
        r = common.auto_regions(pad(lines))
        self.assertEqual([(x["start"], x["kind"]) for x in r], [(1, "deep"), (23, "deep"), (45, "table"), (67, "deep")])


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


@unittest.skipUnless(__import__("importlib").util.find_spec("pymupdf"), "需要 pymupdf")
class TwoColumnPaper(unittest.TestCase):
    """2026-12-21 He et al. 2016（arXiv:1512.03385）雙欄論文：markitdown 左右欄逐行交錯、arXiv 直排浮水印被當標題、圖中「CIFAR-10」被當型號。"""

    def _paper(self, td: str, paper: bool = True) -> Path:
        import pymupdf
        pdf = Path(td) / "paper.pdf"
        d = pymupdf.open()
        for pno in range(3):
            pg = d.new_page()  # 595 x 842
            if pno == 0:
                pg.insert_text((20, 700), "arXiv:1512.03385v1 [cs.CV] 10 Dec 2015", fontsize=20, rotate=90)
                pg.insert_text((120, 60), "Deep Residual Learning for Image Recognition", fontname="hebo", fontsize=14)
                pg.insert_text((60, 90), "CIFAR-10", fontsize=9)
                if paper:
                    pg.insert_text((60, 105), "Abstract", fontname="hebo", fontsize=11)
            if pno == 2 and paper:
                pg.insert_text((310, 600), "References", fontname="hebo", fontsize=11)
            pg.insert_text((50, 120), f"{pno + 1}. Section Heading", fontname="hebo", fontsize=12)
            left = "Left column sentence with a plain wording that should read naturally and keep spaces between words. " * 3
            right = "Right column sentence that must come after the whole left column in reading order for translation. " * 3
            pg.insert_textbox(pymupdf.Rect(50, 140, 285, 560), left, fontsize=9)
            pg.insert_textbox(pymupdf.Rect(310, 140, 545, 560), right, fontsize=9)
        d.save(pdf)
        return pdf

    def test_detect_and_extract_in_reading_order(self):
        import pymupdf
        from doctrans_lib import columns
        with tempfile.TemporaryDirectory() as td, pymupdf.open(self._paper(td)) as d:
            self.assertTrue(columns.use_columns(d))
            text = columns.extract(d)
        self.assertNotIn("arXiv:1512", text)                      # 直排浮水印不進原文
        self.assertEqual("speciﬁc ﬂow".translate(columns.LIGATURES), "specific flow")  # LaTeX 連字（測試字型寫不出 ﬁ，直接測轉換表）
        self.assertIn("\n\n1. Section Heading\n\n", text)         # 章標題獨立成行，chapter_heads 才抓得到
        p1 = text.split("2. Section Heading")[0]
        self.assertLess(p1.rfind("Left column"), p1.find("Right column"))  # 先讀完左欄再讀右欄

    def test_two_column_datasheet_keeps_markitdown(self):
        # ADXL345（ADI）也是雙欄，但暫存器表要靠 markitdown 的表格結構 → 沒有 Abstract／References 就不改用欄位擷取
        import pymupdf
        from doctrans_lib import columns
        with tempfile.TemporaryDirectory() as td, pymupdf.open(self._paper(td, paper=False)) as d:
            self.assertTrue(columns.is_two_column(d))
            self.assertFalse(columns.use_columns(d))

    def test_single_column_not_two_column(self):
        import pymupdf
        from doctrans_lib import columns
        d = pymupdf.open()
        pg = d.new_page()
        pg.insert_textbox(pymupdf.Rect(50, 50, 545, 800), "A full width datasheet paragraph that spans the page. " * 60, fontsize=9)
        self.assertFalse(columns.is_two_column(d))

    def test_title_is_paper_title_not_watermark_or_partlike_label(self):
        import doctrans
        with tempfile.TemporaryDirectory() as td:
            meta = doctrans.pdf_meta(self._paper(td))
        self.assertEqual(meta["title"], "Deep Residual Learning for Image Recognition")


class PaperMode(unittest.TestCase):
    """2026-12-21 He et al. 2016：規格書版提示詞讓 error 譯成「誤差」31 次、「錯誤率」25 次、參考文獻整段省略、圖標籤全留英文。"""

    def test_paper_prompt_replaces_datasheet_rules(self):
        from doctrans_lib import translate
        c = {"region": "第 1 章 Introduction", "text": "Deep networks"}
        paper = translate.prompt_for(type("D", (), {"cfg": {"doc_type": "paper", "product": "X"}})(), c)
        sheet = translate.prompt_for(type("D", (), {"cfg": {"product": "KSZ8863"}})(), c)
        self.assertIn("學術譯者", paper)
        self.assertIn("參考文獻", paper)
        self.assertIn("錯誤率", paper)
        self.assertNotIn("暫存器位址", paper)
        self.assertIn("暫存器", sheet)
        self.assertNotIn("學術譯者", sheet)

    @unittest.skipUnless(__import__("importlib").util.find_spec("pymupdf"), "需要 pymupdf")
    def test_clip_stops_at_caption_touching_figure(self):
        import pymupdf
        d = pymupdf.open()
        pg = d.new_page()
        pg.draw_rect(pymupdf.Rect(100, 50, 400, 160), color=(0, 0, 0))
        pg.insert_text((100, 172), "Figure 6. Training on CIFAR-10.", fontsize=9)
        cap_top = min(b[1] for b in pg.get_text("blocks") if b[4].startswith("Figure"))
        rect = pymupdf.Rect(99, 49, 401, cap_top - 0.02)  # 圖說緊貼圖下緣（實測差 0.02pt）
        clip = figures._clip(pg, rect)
        self.assertLessEqual(clip.y1, cap_top)       # 不切到圖說
        self.assertAlmostEqual(clip.y0, rect.y0 - 2)  # 上方沒有文字照常多留 2pt


@unittest.skipUnless(__import__("importlib").util.find_spec("markdown"), "需要 markdown")
class TableAlign(unittest.TestCase):
    """2026-12-21 He et al. 2016 表 6：逐格判斷置中，第一欄「ResNet-20」置中、「Highway [42, 43]」靠左，同一欄對齊不一。"""

    def test_alignment_decided_per_column(self):
        import re
        md = ("| 方法 | 錯誤率 (%) | 層數 |\n| --- | --- | --- |\n| Highway [42, 43] | 7.54 (7.72 ± 0.16) | 19 |\n"
              "| ResNet-20 | 8.75 | 20 |\n| 第 1 組 |  |  |\n")
        html = makepdf.md_to_html(md)
        rows = [re.findall(r"<td([^>]*)>(.*?)</td>", r, flags=re.S) for r in re.findall(r"<tr>(.*?)</tr>", html, flags=re.S)]
        body = [r for r in rows if r and 'grp' not in r[0][0]]
        for col in range(3):
            centered = {('class="c"' in r[col][0]) for r in body}
            self.assertEqual(len(centered), 1, f"第 {col + 1} 欄對齊不一致")
        self.assertNotIn('class="c"', body[0][0][0])  # 第一欄有長字串 → 整欄靠左
        self.assertNotIn('class="c"', body[0][1][0])  # 錯誤率欄有「7.54 (7.72 ± 0.16)」→ 整欄靠左
        self.assertIn('class="c"', body[0][2][0])     # 層數欄都短 → 整欄置中
        self.assertTrue(any('class="grp"' in r[0][0] for r in rows if r))  # 分組列照舊橫跨整列


class KeepLayout(unittest.TestCase):
    """2026-12-21 使用者：「太多地方都變了，要改的跟原本近乎一樣」→ layout 模式（BabelDOC 放回原版面）。"""

    def test_problems_catch_lost_marks_numbers_and_accept_unit_conversion(self):
        from doctrans_lib import layout
        src = "trained on the 1.28 million images {v1}with <style id='1'>3 </style>layers (15.3/19.6 billion FLOPs)"
        self.assertEqual(layout.problems(src, "以 128 萬張影像{v1}訓練，<style id='1'>3</style> 層（153/196 億 FLOPs）"), [])
        self.assertTrue(any("標記" in x for x in layout.problems(src, "以 128 萬張影像訓練，<style id='1'>3</style> 層（153/196 億）")))
        self.assertTrue(any("少了數字" in x for x in layout.problems("error is 6.43% {v1}", "錯誤率很低 {v1}")))
        self.assertTrue(layout.problems("deep network", "deep network"))

    def test_references_stay_english(self):
        from doctrans_lib import layout
        self.assertTrue(layout.is_reference("{v1}Y. Bengio, P. Simard. Learning long-term dependencies. IEEE Transactions, 1994. C. Szegedy. Going deeper. In CVPR, 2015. arXiv:1409."))
        self.assertFalse(layout.is_reference("We evaluate our method on the ImageNet 2012 classification dataset that consists of 1000 classes and compare with CVPR results."))

    def test_both_request_formats(self):
        from doctrans_lib import layout
        batch = 'rules\n## Here is the input:\n\n[{"id": 0, "input": "Hello", "layout_label": "title"}]'
        self.assertEqual(layout.parse_request(batch), [(0, "Hello", "title")])
        self.assertEqual(layout.parse_request("x\nNow translate the following text:\n\nHello"), [(None, "Hello", "")])

    @unittest.skipUnless(__import__("importlib").util.find_spec("pymupdf"), "需要 pymupdf")
    def test_label_strike_does_not_eat_touching_caption(self):
        """圖 6 的軸名和圖說幾乎貼在一起：框整個字會把圖說也刪掉（實測少 20 幾個字）。"""
        import pymupdf
        from doctrans_lib import layout
        d = pymupdf.open()
        pg = d.new_page()
        pg.insert_text((100, 100), "iter. (1e4)", fontsize=6)
        pg.insert_text((60, 107), "Figure 6. Training on CIFAR-10 with dashed lines", fontsize=9)
        g = next(g for g in layout.text_groups(pg) if g["text"] == "iter. (1e4)")
        cap = next(g for g in layout.text_groups(pg) if g["text"].startswith("Figure 6"))
        self.assertTrue(pymupdf.Rect(g["bbox"]).intersects(pymupdf.Rect(cap["bbox"])))  # 前提：外框真的重疊
        pg.add_redact_annot(pymupdf.Rect(layout.strike_rect(g)), fill=False)
        pg.apply_redactions()
        self.assertNotIn("iter", pg.get_text())
        self.assertIn("Figure 6. Training on CIFAR-10 with dashed lines", pg.get_text())

    def test_only_stray_commas_removed(self):
        from doctrans_lib import layout
        g = lambda t: {"rot": 0, "chars": [{"c": c} for c in t]}
        self.assertEqual(len(layout.stray_commas([g("[16],訓練")])), 1)
        self.assertEqual(len(layout.stray_commas([g("[41,44]")])), 0)
        self.assertEqual(len(layout.stray_commas([g("中間[9],")])), 1)


class LayoutReview(unittest.TestCase):
    """2026-12-22 逐段對照才發現的問題：程式檢查全過，仍有「not overly deep」譯成「不夠深」、公式掉逗號、ImageNet 拆行。"""

    def test_split_word_and_lost_formula(self):
        from doctrans_lib import layout
        self.assertEqual(layout.split_words(["行為。同樣與 I", "mageNet 的情況"], {"ImageNet", "ResNet"}), ["I／mageNet"])
        self.assertEqual(layout.split_words(["我們使用 ResNet", "layers 很多"], {"ResNet", "layers"}), [])
        self.assertEqual(layout.lost_formulas("The function F(x, {Wi}) in [21,\n50, 40] (see Fig. 2) (1)", "函數 F(x {Wi})，[21,50, 40]（見圖 2）式（1）"), ["(x,{Wi})×1"])
        self.assertEqual(layout.lost_formulas("y = F(x, {W}) + x and F(x, {W})", "y = F(x, {W}) + x，函數 F(x {W})"), ["(x,{W})×1"])  # 比次數
        self.assertEqual(layout.lost_formulas("F(x, {Wi}) [3]", "F(x, {Wi}) [3]"), [])

    def test_review_lists_only_unreviewed_and_relists_changed(self):
        from doctrans_lib import layout
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "layout"
            work.mkdir()
            t = {"Second part here": "第二段", "First part here": "第一段", "ResNet": "ResNet"}
            layout._save(work / "dict.json", t)
            self.assertEqual(layout.write_review(work, t, "First part here ... Second part here"), 2)
            md = (work / "review.md").read_text(encoding="utf-8")
            self.assertLess(md.index("第一段"), md.index("第二段"))  # 依閱讀順序
            self.assertEqual(layout.mark_reviewed(Path(td)), 0)
            self.assertEqual(layout.write_review(work, t, ""), 0)
            t["First part here"] = "改過的第一段"
            self.assertEqual(layout.write_review(work, t, ""), 1)  # 改過的要重新核對
