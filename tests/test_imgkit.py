"""tools/imgkit（0.53.0）：把 2026-11～12 照片標註報告反覆被糾正的做法固定成測試。

- 特寫留白＝尺寸 14%＋14px（不可用大比例，否則大目標的特寫跟廣角一樣大）
- 線寬依「最終輸出尺寸」算（先縮圖再畫線），每張圖框一樣粗
- 網格要正方形、標原圖絕對像素
- 拼圖：縮到同高左右並排
- Office 檔內嵌圖片：超出儲存格／版面／投影片要抓得到，MD5 比對本地圖
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / "installer"))

import imgkit  # noqa: E402

HAS_PIL = importlib.util.find_spec("PIL") is not None
HAS_XL = HAS_PIL and importlib.util.find_spec("openpyxl") is not None
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8"}
TOOL = str(REPO / "tools" / "imgkit.py")


class PureMath(unittest.TestCase):
    def test_zoom_margin_is_small_ratio_plus_fixed(self):
        self.assertEqual(imgkit.zoom_rect((100, 100, 200, 300), (4000, 3000)), (72, 58, 228, 342))
        # 目標很大時留白不會等比爆大：1000px 寬 → 每邊 154px，不是 1100px
        x0, _, x1, _ = imgkit.zoom_rect((1000, 1000, 2000, 1100), (4000, 3000))
        self.assertEqual((1000 - x0, x1 - 2000), (154, 154))

    def test_zoom_clipped_to_image(self):
        self.assertEqual(imgkit.zoom_rect((0, 0, 50, 50), (60, 60)), (0, 0, 60, 60))

    def test_line_width_from_final_size(self):
        self.assertEqual(imgkit.line_width(900, 900), 14)
        self.assertEqual(imgkit.line_width(900, 200), 4, "下限 4px")
        self.assertEqual(imgkit.line_width(900, 400), 6)

    def test_fit_long_side(self):
        self.assertEqual(imgkit.fit_long_side(4000, 3000, 900)[:2], (900, 675))
        self.assertEqual(imgkit.fit_long_side(300, 600, 900)[:2], (450, 900), "小圖也放大到長邊 900（跟手動流程一致）")

    def test_square_and_grid_ticks(self):
        cx, cy, s = imgkit.square_around((100, 100, 300, 200))
        self.assertEqual((cx, cy, s), (200, 150, 240))
        self.assertEqual(imgkit.grid_ticks(1740, 1000, 100), list(range(1800, 2740, 100)))
        self.assertEqual(imgkit.nice_step(1000), 100)
        self.assertEqual(imgkit.nice_step(225), 25)

    def test_expand_view(self):
        self.assertEqual(imgkit.expand((100, 100, 200, 200), 2, (1000, 1000)), (50, 50, 250, 250))

    def test_cell_px_and_centering(self):
        self.assertEqual(imgkit.cell_px(26.44, 130.05)[0], 190)
        self.assertAlmostEqual(imgkit.cell_px(26.44, 130.05)[1], 173.4, places=1)
        self.assertEqual(imgkit.cell_px(None, None), (64, 20.0), "沒設欄寬列高＝Excel 預設")
        ox, oy, w, h = imgkit.place_in_cell(900, 450, 190, 173)
        self.assertEqual((w, h), (178, 89))
        self.assertEqual(ox, (190 - 178) // 2)
        self.assertEqual(oy, (173 - 89) // 2, "垂直也要置中，不能只給頂部內距")

    def test_compose_same_height(self):
        W, H, xs = imgkit.compose_geometry([(600, 600), (570, 570)], 12)
        self.assertEqual(H, 600)
        self.assertEqual(xs[0], (0, 1.0))
        self.assertEqual(xs[1][0], 612)
        self.assertEqual(W, 612 + 600)

    def test_parse_pages(self):
        self.assertEqual(imgkit.parse_pages("1-3,5"), [1, 2, 3, 5])
        self.assertIsNone(imgkit.parse_pages(None))


@unittest.skipUnless(HAS_PIL, "需要 Pillow")
class Annotate(unittest.TestCase):
    def setUp(self):
        from PIL import Image, ImageDraw
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-img-"))
        for name, xy in (("a.jpg", (400, 300)), ("b.jpg", (200, 500))):
            im = Image.new("RGB", (800, 600), (20, 120, 100))
            ImageDraw.Draw(im).rectangle((xy[0] - 20, xy[1] - 20, xy[0] + 20, xy[1] + 20), fill=(240, 240, 240))
            im.save(self.tmp / name, quality=95)

    def run_tool(self, *args):
        return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True, encoding="utf-8", env=ENV)

    def test_single_and_composite(self):
        spec = {"items": [
            {"name": "one", "parts": [{"image": "a.jpg", "box": [370, 270, 430, 330], "view": [250, 150, 550, 450]}]},
            {"name": "two", "parts": [{"image": "a.jpg", "box": [370, 270, 430, 330]}, {"image": "b.jpg", "box": [170, 470, 230, 530]}]},
        ]}
        (self.tmp / "s.json").write_text(json.dumps(spec), encoding="utf-8")
        r = self.run_tool("annotate", str(self.tmp / "s.json"), "--out", str(self.tmp / "o"))
        self.assertEqual(r.returncode, 0, r.stderr)
        from PIL import Image
        with Image.open(self.tmp / "o" / "one_pic.jpg") as f:
            pic = f.convert("RGB")
        self.assertEqual(pic.size, (900, 900))
        # 框在 view 的 (120..180)/300 → 輸出 360..540；線寬 14px 往內長：左邊線在 x=360..373 是紅的
        px = pic.getpixel((365, 450))
        self.assertTrue(px[0] > 200 and px[1] < 60, px)
        self.assertFalse(pic.getpixel((350, 450))[0] > 200 and pic.getpixel((350, 450))[1] < 60, "線不可往框外長")
        with Image.open(self.tmp / "o" / "two_pic.jpg") as two:
            self.assertEqual(max(two.size), 900)
            self.assertGreater(two.size[0], two.size[1], "兩張左右並排")
        self.assertTrue((self.tmp / "o" / "two_zoom.jpg").exists())

    def test_box_outside_view_is_rejected(self):
        spec = {"items": [{"name": "bad", "parts": [{"image": "a.jpg", "box": [370, 270, 430, 330], "view": [380, 150, 550, 450]}]}]}
        (self.tmp / "s.json").write_text(json.dumps(spec), encoding="utf-8")
        r = self.run_tool("annotate", str(self.tmp / "s.json"), "--out", str(self.tmp / "o"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("超出 view", r.stderr)

    def test_grid_and_crop_and_sheet(self):
        r = self.run_tool("grid", str(self.tmp / "a.jpg"), "--center", "400", "300", "--size", "400", "--out", str(self.tmp / "g.jpg"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("x 200～600", r.stdout)
        from PIL import Image
        with Image.open(self.tmp / "g.jpg") as g:
            self.assertEqual(g.size, (1000, 1000))
        r = self.run_tool("crop", str(self.tmp / "a.jpg"), "370,270,430,330", "0,0,100,100", "--out", str(self.tmp / "v.jpg"))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.run_tool("sheet", str(self.tmp / "a.jpg"), str(self.tmp / "b.jpg"), "--out", str(self.tmp / "sh"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("共 2 張", r.stdout)

    def test_exif_rotation_applied(self):
        from PIL import Image
        im = Image.new("RGB", (40, 20), "white")
        ex = Image.Exif()
        ex[0x0112] = 6  # 順時針轉 90 度
        im.save(self.tmp / "r.jpg", exif=ex)
        self.assertEqual(imgkit.load(self.tmp / "r.jpg").size, (20, 40), "座標以轉正後為準")


def _zip(path: Path, files: dict):
    with zipfile.ZipFile(path, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)


PNG1 = b"\x89PNG-fake-1"
PNG2 = b"\x89PNG-fake-2"


class OfficeParse(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-off-"))

    def test_docx_flags_image_wider_than_text(self):
        W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" ' \
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" ' \
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
        pic = lambda rid, cx: (f'<w:r><w:drawing><wp:inline><wp:extent cx="{cx}" cy="952500"/><a:graphic><a:graphicData>'
                               f'<a:blip r:embed="{rid}"/></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')
        doc = (f'<w:document {W}><w:body><w:p><w:r><w:t>說明</w:t></w:r>{pic("rId1", 1905000)}</w:p>'
               f'<w:p>{pic("rId2", 9525000)}</w:p>'
               '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:left="1800" w:right="1800"/></w:sectPr></w:body></w:document>')
        rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Target="media/image1.png"/><Relationship Id="rId2" Target="media/image2.png"/></Relationships>')
        f = self.tmp / "t.docx"
        _zip(f, {"word/document.xml": doc, "word/_rels/document.xml.rels": rels, "word/media/image1.png": PNG1, "word/media/image2.png": PNG2})
        tw, rows = imgkit.docx_images(zipfile.ZipFile(f))
        self.assertEqual(tw, (11906 - 3600) * 635)
        self.assertEqual([(r["para"], r["media"], r["bytes"]) for r in rows], [(1, "word/media/image1.png", PNG1), (2, "word/media/image2.png", PNG2)])
        self.assertEqual(rows[0]["text"], "說明")
        (self.tmp / "loc").mkdir()
        (self.tmp / "loc" / "x.png").write_bytes(PNG1)
        r = subprocess.run([sys.executable, TOOL, "docx-images", str(f), "--local", str(self.tmp / "loc")],
                           capture_output=True, text=True, encoding="utf-8", env=ENV)
        self.assertEqual(r.returncode, 1, "第 2 張 1000px 比版面寬，結束碼 1")
        self.assertIn("比版面寬", r.stdout)
        self.assertIn("← x.png", r.stdout)
        self.assertIn("本地找不到相同的圖", r.stdout)

    def test_pptx_flags_out_of_slide(self):
        P = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
             'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
             'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
        pres = (f'<p:presentation {P}><p:sldIdLst><p:sldId id="256" r:id="rId7"/></p:sldIdLst>'
                '<p:sldSz cx="12192000" cy="6858000"/></p:presentation>')
        prels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId7" Target="slides/slide1.xml"/></Relationships>')
        pic = lambda x, rid: (f'<p:pic><p:blipFill><a:blip r:embed="{rid}"/></p:blipFill><p:spPr><a:xfrm>'
                              f'<a:off x="{x}" y="0"/><a:ext cx="2000000" cy="1000000"/></a:xfrm></p:spPr></p:pic>')
        slide = f'<p:sld {P}><p:cSld><p:spTree>{pic(0, "rId1")}{pic(11000000, "rId2")}</p:spTree></p:cSld></p:sld>'
        srels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Target="../media/image1.png"/><Relationship Id="rId2" Target="../media/image2.png"/></Relationships>')
        f = self.tmp / "t.pptx"
        _zip(f, {"ppt/presentation.xml": pres, "ppt/_rels/presentation.xml.rels": prels, "ppt/slides/slide1.xml": slide,
                 "ppt/slides/_rels/slide1.xml.rels": srels, "ppt/media/image1.png": PNG1, "ppt/media/image2.png": PNG2})
        size, rows = imgkit.pptx_images(zipfile.ZipFile(f))
        self.assertEqual(size, (12192000, 6858000))
        self.assertEqual([r["media"] for r in rows], ["ppt/media/image1.png", "ppt/media/image2.png"])
        r = subprocess.run([sys.executable, TOOL, "pptx-images", str(f)], capture_output=True, text=True, encoding="utf-8", env=ENV)
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.count("超出投影片"), 1)

    @unittest.skipUnless(HAS_XL, "需要 Pillow＋openpyxl")
    def test_xlsx_fit_and_center(self):
        import openpyxl
        from openpyxl.drawing.image import Image as XLImage
        from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
        from openpyxl.drawing.xdr import XDRPositiveSize2D
        from openpyxl.utils.units import pixels_to_EMU
        from PIL import Image
        src = self.tmp / "p.png"
        Image.new("RGB", (100, 50), "red").save(src)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.column_dimensions["B"].width = 26.44
        ws.row_dimensions[2].height = 130.05
        for col, (ox, oy, w, h) in (("B", imgkit.place_in_cell(100, 50, 190, 173.4)), ("C", (0, 0, 300, 100))):
            img = XLImage(str(src))
            img.anchor = OneCellAnchor(_from=AnchorMarker(col=ord(col) - 65, colOff=pixels_to_EMU(ox), row=1, rowOff=pixels_to_EMU(oy)),
                                       ext=XDRPositiveSize2D(pixels_to_EMU(w), pixels_to_EMU(h)))
            ws.add_image(img)
        f = self.tmp / "t.xlsx"
        wb.save(f)
        rows = imgkit.xlsx_images(f)
        self.assertEqual([(r["cell"], r["fits"], r["centered"]) for r in rows], [("B2", True, True), ("C2", False, False)])

    @unittest.skipUnless(HAS_XL, "需要 Pillow＋openpyxl")
    def test_xlsx_two_cell_and_absolute_anchor(self):
        import openpyxl
        from openpyxl.drawing.image import Image as XLImage
        from openpyxl.drawing.spreadsheet_drawing import AbsoluteAnchor, AnchorMarker, TwoCellAnchor
        from openpyxl.drawing.xdr import XDRPoint2D, XDRPositiveSize2D
        from openpyxl.utils.units import pixels_to_EMU
        from PIL import Image
        src = self.tmp / "p.png"
        Image.new("RGB", (20, 20), "red").save(src)  # 原始 20x20，實際大小由錨點決定
        wb = openpyxl.Workbook()
        ws = wb.active
        img = XLImage(str(src))
        img.anchor = TwoCellAnchor(_from=AnchorMarker(col=1, row=1), to=AnchorMarker(col=3, row=2))  # B2 到 D3 左上 → 跨 2 欄 1 列
        ws.add_image(img)
        img2 = XLImage(str(src))
        img2.anchor = AbsoluteAnchor(pos=XDRPoint2D(pixels_to_EMU(500), pixels_to_EMU(40)), ext=XDRPositiveSize2D(pixels_to_EMU(30), pixels_to_EMU(30)))
        ws.add_image(img2)
        f = self.tmp / "t2.xlsx"
        wb.save(f)
        rows = imgkit.xlsx_images(f)
        self.assertEqual(len(rows), 2, "AbsoluteAnchor 不可被靜默略過")
        two = [r for r in rows if r["kind"] == "TwoCellAnchor"][0]
        self.assertEqual((round(two["w"]), round(two["h"])), (128, 20), "TwoCellAnchor 大小要用起訖儲存格算，不是圖檔原始 20x20")
        self.assertFalse(two["fits"], "跨兩欄＝超出 B2")
        ab = [r for r in rows if r["kind"] == "AbsoluteAnchor"][0]
        self.assertIsNone(ab["fits"])
        r = subprocess.run([sys.executable, TOOL, "images", str(f)], capture_output=True, text=True, encoding="utf-8", env=ENV)
        self.assertIn("不屬於任何儲存格", r.stdout)


@unittest.skipUnless(HAS_PIL, "需要 Pillow")
class Robustness(unittest.TestCase):
    """2026-12-09 獨立驗證 agent 抓到的問題，各固定一個測試。"""

    def setUp(self):
        from PIL import Image
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-rob-"))
        Image.new("RGB", (800, 600), (20, 120, 100)).save(self.tmp / "a.jpg")

    def run_tool(self, *args):
        return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True, encoding="utf-8", env=ENV)

    def test_cjk_font_preferred(self):
        from PIL import ImageFont
        cjk = [n for n in imgkit.FONT_CANDIDATES if "arial" not in n.lower() and "dejavu" not in n.lower()]
        avail = []
        for n in cjk:
            try:
                ImageFont.truetype(n, 12)
                avail.append(n)
            except OSError:
                pass
        if not avail:
            self.skipTest("這台沒有中文字型")
        imgkit._FONT_CACHE.clear()
        self.assertEqual(Path(imgkit.font(20).path).name.lower(), Path(avail[0]).name.lower(), "中文檔名標籤不可變方塊")

    def test_transparent_png_on_white(self):
        from PIL import Image
        im = Image.new("RGBA", (10, 10), (255, 0, 0, 0))  # 底層紅、完全透明
        im.save(self.tmp / "t.png")
        self.assertEqual(imgkit.load(self.tmp / "t.png").getpixel((5, 5)), (255, 255, 255))

    def test_blank_detection_not_fooled_by_text(self):
        from PIL import Image, ImageDraw
        blank = self.tmp / "b.png"
        Image.new("RGB", (300, 100), "white").save(blank)
        txt = self.tmp / "t.png"
        im = Image.new("RGB", (300, 100), "white")
        ImageDraw.Draw(im).text((10, 40), "A4 只有文字", fill="black", font=imgkit.font(20))
        im.save(txt)
        self.assertTrue(imgkit.is_blank(blank))
        self.assertFalse(imgkit.is_blank(txt), "只有文字的範圍不是匯出失敗")

    def test_compress_never_overwrites_source(self):
        r = self.run_tool("compress", str(self.tmp / "a.jpg"), "--out", str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.tmp / "a_c.jpg").exists())

    def test_friendly_errors(self):
        r = self.run_tool("crop", str(self.tmp / "a.jpg"), "900,700,1000,800")
        self.assertEqual(r.returncode, 2)
        self.assertIn("完全在圖片外", r.stderr)
        (self.tmp / "s.json").write_text(json.dumps({"items": [{"parts": [{"image": "a.jpg"}]}]}), encoding="utf-8")
        r = self.run_tool("annotate", str(self.tmp / "s.json"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("缺 name", r.stderr)
        (self.tmp / "s.json").write_text(json.dumps({"items": [{"name": "x", "parts": [{"image": "nope.jpg", "box": [1, 1, 5, 5]}]}]}), encoding="utf-8")
        r = self.run_tool("annotate", str(self.tmp / "s.json"))
        self.assertIn("找不到圖片", r.stderr)
        r = self.run_tool("info", str(self.tmp / "missing.jpg"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("找不到檔案", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_grid_moves_inside_image(self):
        self.assertEqual(imgkit.fit_square(-40, 100, 400, (800, 600)), (0, 100, True))
        self.assertEqual(imgkit.fit_square(700, 300, 400, (800, 600)), (400, 200, True))
        r = self.run_tool("grid", str(self.tmp / "a.jpg"), "--center", "20", "300", "--size", "400", "--out", str(self.tmp / "g.jpg"))
        self.assertIn("已往內移", r.stdout)
        self.assertIn("x 0～400", r.stdout)


class DevtoolsPlatformImports(unittest.TestCase):
    def test_pywin32_only_checked_on_windows(self):
        from cds import devtools
        cfg = json.loads((REPO / "config" / "devtools.json").read_text(encoding="utf-8"))
        self.assertIn("pillow", cfg["packages"])
        self.assertIn("pywin32; sys_platform == 'win32'", cfg["packages"], "pywin32 用 pip 環境標記，Mac／Linux 不裝")
        self.assertEqual(cfg["platformImports"], {"win32": {"win32com": "pywin32"}})

        class Lay:
            payload = REPO
        seen = []
        orig = devtools.sys.platform
        try:
            for plat in ("win32", "darwin"):
                devtools.sys.platform = plat
                seen.clear()
                devtools.verify_rows(Lay, {"enabled": True}, importer=lambda m: seen.append(m) or "1", cmd=lambda a: (1, ""), which=lambda b: None)
                self.assertEqual("win32com" in seen, plat == "win32", plat)
                self.assertIn("PIL", seen)
        finally:
            devtools.sys.platform = orig


if __name__ == "__main__":
    unittest.main()
