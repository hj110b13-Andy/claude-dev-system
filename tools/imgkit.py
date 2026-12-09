#!/usr/bin/env python3
"""imgkit：看懂圖、處理圖的通用工具（0.53.0）。做法與經驗見 skill cds-image。

指令（`py -3 imgkit.py <指令> -h` 看參數）：
  info      圖片尺寸、EXIF 方向（座標一律以「轉正後」為準）
  sheet     縮圖拼版（每格標檔名），多張照片先掃一輪用
  grid      裁一塊正方形並疊上「原圖絕對像素」網格，直接讀座標、不用換算
  crop      用座標裁驗證圖（不疊網格），可一次排多張
  annotate  依 JSON 規格產出「加框廣角圖」與「特寫圖」（可多張拼成一張）
  compress  壓縮（長邊上限、JPEG 品質）
  images    列出 xlsx／docx／pptx 裡每張圖的位置、尺寸、是否超出儲存格／版面，並與本地圖片比對 MD5
            （別名 xlsx-images、docx-images、pptx-images）
  render    Windows＋Office：把 Excel 範圍／Word 頁面／PowerPoint 投影片匯出成 PNG 檢查實際畫面
            （別名 xlsx-render、docx-render、pptx-render）

相依：Pillow（必要）；openpyxl（xlsx）；pywin32（render）；pymupdf（docx-render 轉頁面圖）。
都在「開發工具」選用元件裡：`install.py update --with-devtools`。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import zipfile
from pathlib import Path
from typing import NoReturn
from xml.etree import ElementTree as ET

for _stream in (sys.stdout, sys.stderr):  # 導向檔案時才不會亂碼
    _rc = getattr(_stream, "reconfigure", None)
    if _rc:
        _rc(encoding="utf-8", errors="replace")

IMG_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tif", ".tiff"}
EMU_PER_PX = 9525  # 96 DPI


def die(msg: str, code: int = 2) -> NoReturn:
    print(msg, file=sys.stderr)
    sys.exit(code)


def need(mod: str, pip: str):
    try:
        return __import__(mod)
    except ImportError:
        die(f"缺套件 {pip}：`{sys.executable} -m pip install {pip}`，或 `install.py update --with-devtools`（開發工具會一併裝）")


# ---------------- 純計算（有單元測試） ----------------

def clip(box, size):
    """把 (x0,y0,x1,y1) 限制在圖片 (w,h) 內。"""
    w, h = size
    x0, y0, x1, y1 = box
    return (max(0, int(x0)), max(0, int(y0)), min(w, int(x1)), min(h, int(y1)))


def expand(box, factor: float, size):
    """以中心等比放大 factor 倍（廣角圖預設用框的 1.75 倍）。"""
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hw, hh = (x1 - x0) * factor / 2, (y1 - y0) * factor / 2
    return clip((cx - hw, cy - hh, cx + hw, cy + hh), size)


def zoom_rect(focus, size, ratio: float = 0.14, px: int = 14):
    """特寫裁切：留白＝尺寸 × ratio ＋ px（不用大比例，否則大目標的特寫跟廣角一樣大）。"""
    x0, y0, x1, y1 = focus
    mx, my = (x1 - x0) * ratio + px, (y1 - y0) * ratio + px
    return clip((x0 - mx, y0 - my, x1 + mx, y1 + my), size)


def fit_long_side(w: int, h: int, max_long: int):
    k = max_long / max(w, h)
    return max(1, round(w * k)), max(1, round(h * k)), k


def line_width(out_w: int, out_h: int, ratio: float = 0.016, minimum: int = 4) -> int:
    """線寬依「最終輸出尺寸」算，所有圖看起來一樣粗。"""
    return max(minimum, round(min(out_w, out_h) * ratio))


def square_around(box, margin: float = 0.2):
    """把任意框擴成正方形（網格要正方形才不會讀歪）。回傳 (cx, cy, size)。"""
    x0, y0, x1, y1 = box
    s = int(max(x1 - x0, y1 - y0) * (1 + margin))
    return int((x0 + x1) / 2), int((y0 + y1) / 2), max(s, 10)


def grid_ticks(start: int, length: int, step: int):
    """回傳落在 (start, start+length) 內、step 倍數的原圖座標。"""
    first = (start // step + 1) * step
    return list(range(first, start + length, step))


def nice_step(size: int) -> int:
    """網格間距：約 10 格、取整到 10/20/25/50/100…"""
    raw = size / 10
    for s in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000):
        if s >= raw:
            return s
    return int(raw)


def cell_px(col_width_chars, row_height_pt):
    """Excel 欄寬（字元）→像素 ≈ 字元×7＋5；列高（pt）→像素 ×96/72。沒設時用 Excel 預設 8.43 字元、15pt。"""
    cw = 8.43 if col_width_chars is None else col_width_chars
    rh = 15 if row_height_pt is None else row_height_pt
    return int(cw * 7 + 5), rh * 96 / 72


def place_in_cell(img_w, img_h, cell_w, cell_h, pad: int = 6):
    """圖片放進儲存格：等比縮到可用範圍內，上下左右置中。回傳 (offx, offy, w, h)。"""
    k = min((cell_w - 2 * pad) / img_w, (cell_h - 2 * pad) / img_h)
    w, h = int(img_w * k), int(img_h * k)
    return int((cell_w - w) // 2), int((cell_h - h) // 2), w, h


def compose_geometry(sizes, gap: int):
    """多張圖縮到同高左右並排：回傳 (總寬, 高, [(x, 縮放倍率)…])。"""
    H = max(h for _, h in sizes)
    xs, x = [], 0
    for w, h in sizes:
        k = H / h
        xs.append((x, k))
        x += round(w * k) + gap
    return x - gap, H, xs


def md5_bytes(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


def local_md5(paths) -> dict:
    out = {}
    for p in paths or []:
        p = Path(p)
        files = [f for f in p.rglob("*") if f.suffix.lower() in IMG_EXT] if p.is_dir() else [p]
        for f in files:
            if f.is_file():
                out[md5_bytes(f.read_bytes())] = str(f)
    return out


# ---------------- 圖片載入 ----------------

def load(path):
    from PIL import Image, ImageOps
    im = Image.open(path)
    im = ImageOps.exif_transpose(im) or im  # 手機照片常帶旋轉標記，座標以轉正後為準
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, "white")  # 透明處貼白底，不然會露出底層隨機顏色
        bg.paste(im, mask=im.getchannel("A"))
        return bg
    return im.convert("RGB")


# 標籤常含中文檔名：先找中文字型，找不到才用英文字型（2026-12-09 驗證：只有 arial 時中文變方塊）
FONT_CANDIDATES = (
    "msjh.ttc", "NotoSansTC-VF.ttf", "msyh.ttc", "mingliu.ttc", "kaiu.ttf",                       # Windows
    "/System/Library/Fonts/PingFang.ttc", "/System/Library/Fonts/STHeiti Medium.ttc",            # macOS
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "NotoSansCJK-Regular.ttc",                                                                    # Linux
    "arial.ttf", "DejaVuSans.ttf", "Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
)
_FONT_CACHE: dict = {}


def font(size: int):
    from PIL import ImageFont
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    f = None
    for name in FONT_CANDIDATES:
        try:
            f = ImageFont.truetype(name, size)
            break
        except OSError:
            continue
    _FONT_CACHE[size] = f or ImageFont.load_default()
    return _FONT_CACHE[size]


def label(draw, xy, text, size=20, fill="yellow"):
    f = font(size)
    x, y = xy
    for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        draw.text((x + dx, y + dy), text, fill="black", font=f)
    draw.text((x, y), text, fill=fill, font=f)


def check_in_image(box, size, who: str = ""):
    """框跟圖片沒有交集（或座標顛倒）就給看得懂的訊息，不丟 Python 例外。"""
    w, h = size
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        die(f"{who}座標 {tuple(box)} 右下要大於左上")
    if x1 <= 0 or y1 <= 0 or x0 >= w or y0 >= h:
        die(f"{who}框 {tuple(box)} 完全在圖片外（圖 {w}x{h}，座標以轉正後為準）")


def fit_square(x0, y0, size, img_size):
    """正方形範圍超出圖片時往內移（不改邊長，網格仍是正方形）；圖比正方形小就維持原位。回傳 (x0, y0, 是否移動)。"""
    w, h = img_size
    nx = min(max(0, x0), w - size) if size <= w else x0
    ny = min(max(0, y0), h - size) if size <= h else y0
    return nx, ny, (nx, ny) != (x0, y0)


def parse_box(s: str):
    v = [int(float(t)) for t in re.split(r"[,\s]+", s.strip()) if t]
    if len(v) != 4 or v[2] <= v[0] or v[3] <= v[1]:
        die(f"座標要 x0,y0,x1,y1 且右下大於左上：{s}")
    return tuple(v)


def out_path(arg, default):
    p = Path(arg) if arg else Path(default)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


# ---------------- 指令 ----------------

def cmd_info(a):
    from PIL import Image
    for p in a.images:
        raw = Image.open(p)
        ori = raw.getexif().get(0x0112, 1)
        im = load(p)
        print(f"{p}：原始 {raw.size[0]}x{raw.size[1]}，EXIF 方向 {ori}{'（需轉正）' if ori not in (1, None) else ''}，"
              f"轉正後 {im.size[0]}x{im.size[1]}（座標以轉正後為準）")


def cmd_sheet(a):
    from PIL import Image, ImageDraw
    files = []
    for p in a.inputs:
        p = Path(p)
        files += sorted(f for f in p.iterdir() if f.suffix.lower() in IMG_EXT) if p.is_dir() else [p]
    if not files:
        die("沒有圖片")
    per = a.cols * a.rows
    outs = []
    for page in range(0, len(files), per):
        tiles = []
        for f in files[page:page + per]:
            im = load(f)
            im.thumbnail((a.thumb, a.thumb))
            d = ImageDraw.Draw(im)
            d.rectangle((0, 0, im.width, 34), fill="black")
            label(d, (6, 5), f.name, 22)
            tiles.append(im)
        tw = max(t.width for t in tiles)
        th = max(t.height for t in tiles)
        cols = min(a.cols, len(tiles))
        rows = (len(tiles) + cols - 1) // cols
        s = Image.new("RGB", (cols * tw + (cols - 1) * 8, rows * th + (rows - 1) * 8), "white")
        for i, t in enumerate(tiles):
            s.paste(t, ((i % cols) * (tw + 8), (i // cols) * (th + 8)))
        o = out_path(None, Path(a.out or "imgkit-out") / f"sheet{page // per + 1}.jpg")
        s.save(o, quality=85)
        outs.append(o)
    for o in outs:
        print(o)
    print(f"共 {len(files)} 張、{len(outs)} 頁。看完先把「檔名→內容」對照存成檔案，再往下做。")


def cmd_grid(a):
    from PIL import ImageDraw
    im = load(a.image)
    if a.box:
        cx, cy, size = square_around(parse_box(a.box))
    else:
        if a.center is None or a.size is None:
            die("要給 --center X Y --size S，或 --box x0,y0,x1,y1")
        (cx, cy), size = a.center, a.size
    x0, y0, moved = fit_square(cx - size // 2, cy - size // 2, size, im.size)
    if moved:
        print(f"⚠️ 範圍超出圖片（{im.size[0]}x{im.size[1]}），已往內移到圖內，邊長不變")
    elif size > min(im.size):
        print(f"⚠️ 邊長 {size} 比圖片短邊大，超出部分是黑邊")
    step = a.step or nice_step(size)
    crop = im.crop((x0, y0, x0 + size, y0 + size)).resize((a.px, a.px))
    d = ImageDraw.Draw(crop)
    k = a.px / size
    for v in grid_ticks(x0, size, step):
        X = (v - x0) * k
        d.line((X, 0, X, a.px), fill=(0, 255, 255), width=1)
        label(d, (X + 2, 2), str(v), 16)
    for v in grid_ticks(y0, size, step):
        Y = (v - y0) * k
        d.line((0, Y, a.px, Y), fill=(0, 255, 255), width=1)
        label(d, (2, Y + 2), str(v), 16)
    o = out_path(a.out, Path("imgkit-out") / f"grid_{Path(a.image).stem}_{cx}_{cy}_{size}.jpg")
    crop.save(o, quality=88)
    print(f"{o}\n範圍 x {x0}～{x0 + size}、y {y0}～{y0 + size}，格線每 {step}px，標籤＝原圖絕對座標（轉正後），直接讀、不用換算。"
          f"讀完用 `crop` 以讀到的座標裁驗證圖確認。")


def _crop_tiles(pairs, tile: int, out: Path):
    from PIL import Image, ImageDraw
    tiles = []
    for name, im, box in pairs:
        check_in_image(box, im.size, f"{name} ")
        c = im.crop(clip(box, im.size))
        c.thumbnail((tile, tile))
        t = Image.new("RGB", (tile + 20, tile + 44), "white")
        t.paste(c, (10, 10))
        ImageDraw.Draw(t).text((10, tile + 22), f"{name} {box}", fill="black", font=font(14))
        tiles.append(t)
    cols = min(5, len(tiles))
    rows = (len(tiles) + cols - 1) // cols
    W, H = tiles[0].size
    s = Image.new("RGB", (cols * W, rows * H), "white")
    for i, t in enumerate(tiles):
        s.paste(t, ((i % cols) * W, (i // cols) * H))
    s.save(out, quality=90)
    return out


def cmd_crop(a):
    pairs = []
    if a.spec:
        spec, base = _load_spec(a.spec)
        for it in spec["items"]:
            for i, part in enumerate(it["parts"]):
                im = load(base / part["image"])
                for j, b in enumerate(_boxes(part) or [part.get("focus")]):
                    if b:
                        pairs.append((f"{it['name']}-{i}{'-' + str(j) if j else ''}", im, tuple(b)))
    else:
        if not a.image or not a.boxes:
            die("要給 圖片 座標…，或 --spec 規格.json")
        im = load(a.image)
        pairs = [(f"#{i + 1}", im, parse_box(b)) for i, b in enumerate(a.boxes)]
    o = out_path(a.out, Path("imgkit-out") / "verify.jpg")
    print(_crop_tiles(pairs, a.tile, o))
    print("逐張確認：目標與它的標籤完整在框內、沒切到字、跟不相關的東西有看得出的間距、沒含進鄰居自己的標籤。")


def _load_spec(path):
    p = Path(path)
    try:
        spec = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        die(f"規格檔不是合法 JSON：{e}")
    if not spec.get("items"):
        die("規格要有 items")
    for i, it in enumerate(spec["items"], 1):
        if not it.get("name"):
            die(f"第 {i} 個 item 缺 name（輸出檔名用）")
        if not it.get("parts"):
            die(f"{it['name']}：parts 不可為空")
        for part in it["parts"]:
            if not part.get("image"):
                die(f"{it['name']}：part 缺 image")
            if not (p.parent / part["image"]).exists():
                die(f"{it['name']}：找不到圖片 {part['image']}（相對路徑以規格檔所在資料夾為準）")
    return spec, p.parent


def _boxes(part):
    if part.get("boxes"):
        return [tuple(b) for b in part["boxes"]]
    return [tuple(part["box"])] if part.get("box") else []


def _union(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def render_item(item, base: Path, opt: dict):
    """回傳 (加框廣角圖, 特寫圖或 None)。順序：裁切→縮到同高→拼接→縮到最終尺寸→最後才畫框（線寬一致）。"""
    from PIL import Image, ImageDraw
    pics, zooms = [], []
    for part in item["parts"]:
        im = load(base / part["image"])
        boxes = _boxes(part)
        for b in boxes + [tuple(part[k]) for k in ("view", "focus") if part.get(k)]:
            check_in_image(b, im.size, f"{item['name']}：")
        target = _union(boxes) if boxes else tuple(part.get("focus") or part.get("view") or (0, 0, *im.size))
        view = clip(tuple(part["view"]), im.size) if part.get("view") else expand(target, opt["view_factor"], im.size)
        for b in boxes:
            if not (view[0] <= b[0] and view[1] <= b[1] and b[2] <= view[2] and b[3] <= view[3]):
                die(f"{item['name']}：框 {b} 超出 view {view}")
        pics.append((im.crop(view), [(b[0] - view[0], b[1] - view[1], b[2] - view[0], b[3] - view[1]) for b in boxes]))
        focus = tuple(part.get("focus") or target)
        zooms.append(im.crop(zoom_rect(focus, im.size, opt["margin_ratio"], opt["margin_px"])))

    def join(crops, boxes_list, draw):
        W, H, xs = compose_geometry([c.size for c in crops], opt["gap"])
        canvas = Image.new("RGB", (W, H), "white")
        scaled_boxes = []
        for c, (x, k), bl in zip(crops, xs, boxes_list):
            canvas.paste(c.resize((round(c.width * k), H), Image.Resampling.LANCZOS), (x, 0))
            scaled_boxes += [(x + b[0] * k, b[1] * k, x + b[2] * k, b[3] * k) for b in bl]
        w, h, k = fit_long_side(W, H, opt["max"])
        out = canvas.resize((w, h), Image.Resampling.LANCZOS)
        if draw and scaled_boxes:
            d = ImageDraw.Draw(out)
            lw = line_width(w, h, opt["line"])
            for b in scaled_boxes:
                d.rectangle([round(v * k) for v in b], outline=tuple(opt["color"]), width=lw)  # PIL 線寬往框內長
        return out

    pic = join([p for p, _ in pics], [b for _, b in pics], True)
    zoom = join(zooms, [[] for _ in zooms], False) if item.get("zoom", True) else None
    return pic, zoom


DEFAULT_OPT = {"max": 900, "quality": 78, "gap": 12, "line": 0.016, "margin_ratio": 0.14, "margin_px": 14,
               "view_factor": 1.75, "color": [255, 0, 0]}


def cmd_annotate(a):
    spec, base = _load_spec(a.spec)
    opt = {**DEFAULT_OPT, **{k: v for k, v in spec.items() if k in DEFAULT_OPT}}
    out = Path(a.out or spec.get("out") or (base / "imgkit-out"))
    if not out.is_absolute() and not a.out:
        out = base / out
    out.mkdir(parents=True, exist_ok=True)
    for it in spec["items"]:
        pic, zoom = render_item(it, base, opt)
        p = out / f"{it['name']}_pic.jpg"
        pic.save(p, quality=opt["quality"], optimize=True)
        msg = f"{p} {pic.size[0]}x{pic.size[1]}"
        if zoom is not None:
            z = out / f"{it['name']}_zoom.jpg"
            zoom.save(z, quality=opt["quality"], optimize=True)
            msg += f"｜{z} {zoom.size[0]}x{zoom.size[1]}"
        print(msg)
    print("產圖後要逐張打開看（不是看網格圖）：框位置、留白、有沒有切到字或框到鄰居；特寫要涵蓋框內的全部瑕疵。")


def cmd_compress(a):
    from PIL import Image
    od = Path(a.out) if a.out else None
    for p in a.images:
        im = load(p)
        if max(im.size) > a.max:
            w, h, _ = fit_long_side(*im.size, a.max)
            im = im.resize((w, h), Image.Resampling.LANCZOS)
        dst = (od / (Path(p).stem + ".jpg")) if od else Path(p).with_name(Path(p).stem + "_c.jpg")
        if dst.resolve() == Path(p).resolve():
            dst = dst.with_name(Path(p).stem + "_c.jpg")  # 不覆蓋原檔
        dst.parent.mkdir(parents=True, exist_ok=True)
        im.save(dst, quality=a.quality, optimize=True)
        print(f"{dst} {im.size[0]}x{im.size[1]} {os.path.getsize(dst) // 1024}KB（原 {os.path.getsize(p) // 1024}KB）")


# ---------------- Office 內嵌圖片 ----------------

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
R_EMBED = "{%s}embed" % NS["r"]
R_ID = "{%s}id" % NS["r"]


def _rels(z: zipfile.ZipFile, part: str) -> dict:
    d, name = part.rsplit("/", 1)
    rp = f"{d}/_rels/{name}.rels"
    if rp not in z.namelist():
        return {}
    out = {}
    for r in ET.fromstring(z.read(rp)).findall("rel:Relationship", NS):
        t = r.get("Target") or ""
        out[r.get("Id")] = t.lstrip("/") if t.startswith("/") else os.path.normpath(f"{d}/{t}").replace("\\", "/")
    return out


def docx_images(z: zipfile.ZipFile):
    """回傳 (版面可用寬 EMU 或 None, [ {order, para, text, w, h, media, bytes} ])。"""
    root = ET.fromstring(z.read("word/document.xml"))
    rels = _rels(z, "word/document.xml")
    W = "{%s}" % NS["w"]
    text_w = None
    sect = root.findall(f".//{W}sectPr")
    if sect:
        s = sect[-1]
        pg, mar = s.find(f"{W}pgSz"), s.find(f"{W}pgMar")
        if pg is not None and mar is not None:
            tw = int(pg.get(f"{W}w") or 0) - int(mar.get(f"{W}left") or 0) - int(mar.get(f"{W}right") or 0)
            text_w = tw * 635  # twip → EMU
    parent = {c: p for p in root.iter() for c in p}

    def owner_p(el):
        while el is not None and el.tag != f"{W}p":
            el = parent.get(el)
        return el

    out, pi = [], 0
    for p in root.iter(f"{W}p"):
        pi += 1
        txt = "".join(t.text or "" for t in p.iter(f"{W}t"))[:30]
        for dr in p.iter(f"{W}drawing"):
            if owner_p(dr) is not p:
                continue
            ext = dr.find(".//wp:extent", NS)
            blip = dr.find(".//a:blip", NS)
            media = rels.get(blip.get(R_EMBED)) if blip is not None else None
            out.append({"order": len(out) + 1, "para": pi, "text": txt,
                        "w": int(ext.get("cx") or 0) if ext is not None else 0, "h": int(ext.get("cy") or 0) if ext is not None else 0,
                        "media": media, "bytes": z.read(media) if media in z.namelist() else b"",
                        "anchor": dr.find("wp:anchor", NS) is not None})
    return text_w, out


def pptx_images(z: zipfile.ZipFile):
    """回傳 ((投影片寬, 高) EMU, [ {slide, x, y, w, h, media, bytes} ])。群組內的圖座標是群組座標，會標 group。"""
    pres = ET.fromstring(z.read("ppt/presentation.xml"))
    sz = pres.find("p:sldSz", NS)
    size = (int(sz.get("cx") or 0), int(sz.get("cy") or 0)) if sz is not None else None
    prels = _rels(z, "ppt/presentation.xml")
    slides = [prels[s.get(R_ID)] for s in pres.findall("p:sldIdLst/p:sldId", NS)]
    out = []
    for si, part in enumerate(slides, 1):
        root = ET.fromstring(z.read(part))
        rels = _rels(z, part)
        parent = {c: p for p in root.iter() for c in p}
        for pic in root.iter("{%s}pic" % NS["p"]):
            off, ext = pic.find("p:spPr/a:xfrm/a:off", NS), pic.find("p:spPr/a:xfrm/a:ext", NS)
            blip = pic.find(".//a:blip", NS)
            media = rels.get(blip.get(R_EMBED)) if blip is not None else None
            g, el = False, parent.get(pic)
            while el is not None:
                g = g or el.tag == "{%s}grpSp" % NS["p"]
                el = parent.get(el)
            out.append({"slide": si, "x": int(off.get("x") or 0) if off is not None else 0, "y": int(off.get("y") or 0) if off is not None else 0,
                        "w": int(ext.get("cx") or 0) if ext is not None else 0, "h": int(ext.get("cy") or 0) if ext is not None else 0,
                        "media": media, "bytes": z.read(media) if media in z.namelist() else b"", "group": g})
    return size, out


def xlsx_images(path):
    """回傳 [ {sheet, cell, kind, offx, offy, w, h, cell_w, cell_h, fits, centered, bytes} ]（像素）。"""
    openpyxl = need("openpyxl", "openpyxl")
    need("PIL", "pillow")  # openpyxl 沒 Pillow 會默默丟掉圖片
    from openpyxl.utils import get_column_letter
    wb = openpyxl.load_workbook(path)
    out = []
    for ws in wb.worksheets:
        def colw(i0):  # 0 起算欄號 → 像素
            L = get_column_letter(i0 + 1)
            return cell_px(ws.column_dimensions[L].width if L in ws.column_dimensions else None, None)[0]

        def rowh(i0):
            return cell_px(None, ws.row_dimensions[i0 + 1].height if (i0 + 1) in ws.row_dimensions else None)[1]

        for img in ws._images:
            an = img.anchor
            kind = type(an).__name__
            fr = getattr(an, "_from", None)
            if fr is None:  # AbsoluteAnchor：用工作表絕對座標，不屬於任何儲存格，列出來但無法判斷超出
                pos, ext = getattr(an, "pos", None), getattr(an, "ext", None)
                out.append({"sheet": ws.title, "cell": None, "kind": kind,
                            "offx": (pos.x if pos else 0) / EMU_PER_PX, "offy": (pos.y if pos else 0) / EMU_PER_PX,
                            "w": (ext.width if ext else 0) / EMU_PER_PX, "h": (ext.height if ext else 0) / EMU_PER_PX,
                            "cell_w": 0, "cell_h": 0, "fits": None, "centered": None, "bytes": img._data()})
                continue
            L = get_column_letter(fr.col + 1)
            cw, ch = colw(fr.col), rowh(fr.row)
            ox, oy = fr.colOff / EMU_PER_PX, fr.rowOff / EMU_PER_PX
            if kind == "OneCellAnchor":
                w, h = an.ext.width / EMU_PER_PX, an.ext.height / EMU_PER_PX
            else:  # TwoCellAnchor：大小由起訖儲存格決定，不是圖檔原始尺寸
                to = an.to
                w = sum(colw(c) for c in range(fr.col, to.col)) - ox + to.colOff / EMU_PER_PX
                h = sum(rowh(r) for r in range(fr.row, to.row)) - oy + to.rowOff / EMU_PER_PX
            fits = ox >= 0 and oy >= 0 and ox + w <= cw + 1 and oy + h <= ch + 1
            centered = abs(ox - (cw - w - ox)) <= 3 and abs(oy - (ch - h - oy)) <= 3
            out.append({"sheet": ws.title, "cell": f"{L}{fr.row + 1}", "kind": kind, "offx": ox, "offy": oy, "w": w, "h": h,
                        "cell_w": cw, "cell_h": ch, "fits": fits, "centered": centered, "bytes": img._data()})
    return out


def cmd_images(a):
    p = Path(a.file)
    ext = p.suffix.lower()
    lm = local_md5(a.local)

    def match(b):
        if not lm:
            return ""
        return f" ← {Path(lm[md5_bytes(b)]).name}" if md5_bytes(b) in lm else " ← 本地找不到相同的圖（不是最新版？）"

    problems = 0
    if ext in (".xlsx", ".xlsm"):
        rows = xlsx_images(p)
        for r in rows:
            if r["fits"] is None:
                print(f"{r['sheet']} {r['kind']} 工作表座標({r['offx']:.0f},{r['offy']:.0f}) 圖 {r['w']:.0f}x{r['h']:.0f}"
                      f"  ⚠️ 不屬於任何儲存格，無法判斷是否超出，請用 render 看實際畫面{match(r['bytes'])}")
                continue
            flag = "" if r["fits"] else "  ❌ 超出儲存格"
            flag += "" if r["centered"] or not r["fits"] else "  ⚠️ 沒置中"
            problems += not r["fits"]
            print(f"{r['sheet']}!{r['cell']} {r['kind']} 偏移({r['offx']:.0f},{r['offy']:.0f}) 圖 {r['w']:.0f}x{r['h']:.0f}"
                  f" / 格 {r['cell_w']}x{r['cell_h']:.0f}{flag}{match(r['bytes'])}")
        print(f"共 {len(rows)} 張。")
    elif ext == ".docx":
        z = zipfile.ZipFile(p)
        tw, rows = docx_images(z)
        for r in rows:
            over = tw is not None and r["w"] > tw + 1
            problems += over
            print(f"#{r['order']} 第 {r['para']} 段「{r['text']}」 {r['w'] / EMU_PER_PX:.0f}x{r['h'] / EMU_PER_PX:.0f}px"
                  f"{'（浮動）' if r['anchor'] else ''}{'  ❌ 比版面寬（' + str(round(tw / EMU_PER_PX)) + 'px）' if over else ''}{match(r['bytes'])}")
        print(f"共 {len(rows)} 張；版面可用寬 {round(tw / EMU_PER_PX) if tw else '未知'}px。")
    elif ext == ".pptx":
        z = zipfile.ZipFile(p)
        size, rows = pptx_images(z)
        for r in rows:
            out = size and (r["x"] < 0 or r["y"] < 0 or r["x"] + r["w"] > size[0] + 1 or r["y"] + r["h"] > size[1] + 1) and not r["group"]
            problems += bool(out)
            print(f"投影片 {r['slide']} 位置({r['x'] / EMU_PER_PX:.0f},{r['y'] / EMU_PER_PX:.0f}) {r['w'] / EMU_PER_PX:.0f}x{r['h'] / EMU_PER_PX:.0f}px"
                  f"{'（群組內，座標相對群組）' if r['group'] else ''}{'  ❌ 超出投影片' if out else ''}{match(r['bytes'])}")
        print(f"共 {len(rows)} 張；投影片 {size[0] // EMU_PER_PX}x{size[1] // EMU_PER_PX}px。" if size else f"共 {len(rows)} 張。")
    else:
        die("只支援 .xlsx／.xlsm／.docx／.pptx（舊格式 .xls／.doc／.ppt 先另存新格式）")
    if problems:
        print(f"❌ {problems} 張有問題")
        sys.exit(1)


# ---------------- 用 Office 匯出實際畫面（Windows） ----------------

def is_blank(path) -> bool:
    """匯出失敗的圖只有一兩種顏色（整張白）；只有文字的範圍也有十幾種顏色（反鋸齒），不可用「顏色少」誤判。"""
    from PIL import Image
    with Image.open(path) as im:
        c = im.convert("RGB").getcolors(1 << 20)
    return c is not None and len(c) <= 3


def _dispatch(prog):
    if sys.platform != "win32":
        die("render 只支援 Windows（要用 Office 本身來畫）")
    need("win32com", "pywin32")
    import pythoncom
    import win32com.client as win32
    pythoncom.CoInitialize()
    return win32.DispatchEx(prog)


def render_xlsx(path: Path, ranges, rows_per: int, out: Path, sheet=None):
    xl = _dispatch("Excel.Application")
    xl.Visible = False
    xl.DisplayAlerts = False
    outs = []
    try:
        wb = xl.Workbooks.Open(str(path.resolve()), ReadOnly=True)
        ws = wb.Worksheets(sheet) if sheet else wb.Worksheets(1)
        used = ws.UsedRange
        last_row = used.Row + used.Rows.Count - 1
        last_col = used.Column + used.Columns.Count - 1
        if not ranges:
            lc = ws.Cells(1, last_col).Address.split("$")[1]
            ranges = [f"A{r}:{lc}{min(r + rows_per - 1, last_row)}" for r in range(1, last_row + 1, rows_per)]
        park_top = ws.Cells(last_row + 5, 1).Top  # 暫存圖表放資料範圍外，否則會被一起拍進去變白
        for rg in ranges:
            rng = ws.Range(rg)
            dst = out / f"{path.stem}_{rg.replace(':', '_')}.png"
            for _ in range(3):
                rng.CopyPicture(1, 2)
                time.sleep(0.8)  # 剪貼簿沒準備好就貼會是空的
                cht = ws.ChartObjects().Add(0, park_top, rng.Width, rng.Height)
                cht.Activate()
                cht.Chart.Paste()
                cht.Chart.Export(str(dst))
                cht.Delete()
                if not is_blank(dst):
                    break
            else:
                print(f"⚠️ {rg} 匯出仍是空白（不是檔案壞了，是匯出失敗）")
            outs.append(dst)
        wb.Close(False)
    finally:
        xl.Quit()
    return outs


def render_docx(path: Path, pages, out: Path, dpi: int):
    word = _dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    pdf = out / f"{path.stem}.pdf"
    try:
        doc = word.Documents.Open(str(path.resolve()), ReadOnly=True, AddToRecentFiles=False)
        doc.ExportAsFixedFormat(str(pdf), 17)  # wdExportFormatPDF
        doc.Close(False)
    finally:
        word.Quit()
    return _pdf_pages(pdf, pages, out, dpi, path.stem)


def _pdf_pages(pdf: Path, pages, out: Path, dpi: int, stem: str):
    try:
        import pymupdf
    except ImportError:
        print(f"已匯出 {pdf}；沒有 pymupdf 無法轉成頁面圖（`pip install pymupdf` 或開發工具）")
        return [pdf]
    d = pymupdf.open(pdf)
    sel = pages or range(1, d.page_count + 1)
    outs = []
    for n in sel:
        if 1 <= n <= d.page_count:
            dst = out / f"{stem}_p{n}.png"
            d[n - 1].get_pixmap(dpi=dpi).save(dst)
            outs.append(dst)
    return outs


def render_pptx(path: Path, pages, out: Path, width: int):
    pp = _dispatch("PowerPoint.Application")
    outs = []
    try:
        pres = pp.Presentations.Open(str(path.resolve()), ReadOnly=True, Untitled=False, WithWindow=False)
        w, h = pres.PageSetup.SlideWidth, pres.PageSetup.SlideHeight
        sel = pages or range(1, pres.Slides.Count + 1)
        for n in sel:
            if 1 <= n <= pres.Slides.Count:
                dst = out / f"{path.stem}_s{n}.png"
                pres.Slides(n).Export(str(dst.resolve()), "PNG", width, int(width * h / w))
                outs.append(dst)
        pres.Close()
    finally:
        pp.Quit()
    return outs


def parse_pages(s):
    if not s:
        return None
    out = []
    try:
        for part in s.split(","):
            if "-" in part:
                a, b = part.split("-")
                out += list(range(int(a), int(b) + 1))
            else:
                out.append(int(part))
    except ValueError:
        die(f"--pages 格式是 1-3,5：{s}")
    return out


def cmd_render(a):
    p = Path(a.file)
    if not p.is_file():
        die(f"找不到檔案：{p}")
    out = Path(a.out or "imgkit-out").resolve()  # Office COM 要絕對路徑，相對路徑會匯出失敗
    out.mkdir(parents=True, exist_ok=True)
    ext = p.suffix.lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        outs = render_xlsx(p, a.ranges.split(",") if a.ranges else None, a.rows, out, a.sheet)
    elif ext in (".docx", ".doc"):
        outs = render_docx(p, parse_pages(a.pages), out, a.dpi)
    elif ext in (".pptx", ".ppt"):
        outs = render_pptx(p, parse_pages(a.pages), out, a.width)
    else:
        die("只支援 Excel／Word／PowerPoint 檔")
    if not outs:
        die("沒有匯出任何圖（--pages 超出頁數／投影片數？）")
    for o in outs:
        print(o)
    print("逐張打開看（每張放大到看得清楚），不要只看整份縮圖就結案。")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="imgkit", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)

    s = sp.add_parser("info", help="尺寸與 EXIF 方向")
    s.add_argument("images", nargs="+")
    s.set_defaults(fn=cmd_info)

    s = sp.add_parser("sheet", help="縮圖拼版（每格標檔名）")
    s.add_argument("inputs", nargs="+", help="圖片或資料夾")
    s.add_argument("--cols", type=int, default=3)
    s.add_argument("--rows", type=int, default=2)
    s.add_argument("--thumb", type=int, default=900)
    s.add_argument("--out", help="輸出資料夾")
    s.set_defaults(fn=cmd_sheet)

    s = sp.add_parser("grid", help="正方形裁切＋原圖絕對像素網格")
    s.add_argument("image")
    s.add_argument("--center", type=int, nargs=2, metavar=("X", "Y"))
    s.add_argument("--size", type=int, help="正方形邊長（原圖像素）")
    s.add_argument("--box", help="x0,y0,x1,y1：自動擴成正方形")
    s.add_argument("--step", type=int, help="格線間距（原圖像素），預設約 10 格")
    s.add_argument("--px", type=int, default=1000, help="輸出邊長，預設 1000（看圖時 1:1 不被縮）")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_grid)

    s = sp.add_parser("crop", help="用座標裁驗證圖（不疊網格）")
    s.add_argument("image", nargs="?")
    s.add_argument("boxes", nargs="*", help="x0,y0,x1,y1 …")
    s.add_argument("--spec", help="annotate 的規格檔：裁每個 box")
    s.add_argument("--tile", type=int, default=420)
    s.add_argument("--out")
    s.set_defaults(fn=cmd_crop)

    s = sp.add_parser("annotate", help="依規格產加框廣角圖＋特寫圖")
    s.add_argument("spec", help="規格 JSON（格式見 skill cds-image）")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_annotate)

    s = sp.add_parser("compress", help="壓縮")
    s.add_argument("images", nargs="+")
    s.add_argument("--max", type=int, default=900)
    s.add_argument("--quality", type=int, default=78)
    s.add_argument("--out", help="輸出資料夾（不給就在原檔旁加 _c）")
    s.set_defaults(fn=cmd_compress)

    for name in ("images", "xlsx-images", "docx-images", "pptx-images"):
        s = sp.add_parser(name, help="Office 檔內嵌圖片的位置／尺寸／比對" if name == "images" else argparse.SUPPRESS)
        s.add_argument("file")
        s.add_argument("--local", nargs="*", help="本地圖片或資料夾：用 MD5 確認檔案裡的是不是這些圖")
        s.set_defaults(fn=cmd_images)

    for name in ("render", "xlsx-render", "docx-render", "pptx-render"):
        s = sp.add_parser(name, help="Windows：用 Office 匯出實際畫面" if name == "render" else argparse.SUPPRESS)
        s.add_argument("file")
        s.add_argument("--ranges", help="Excel：A1:H3,A4:H5（不給就整張每 --rows 列一張）")
        s.add_argument("--rows", type=int, default=3)
        s.add_argument("--sheet", help="Excel 工作表名稱（預設第一張）")
        s.add_argument("--pages", help="Word 頁／PowerPoint 投影片：1-3,5")
        s.add_argument("--dpi", type=int, default=110)
        s.add_argument("--width", type=int, default=1600, help="PowerPoint 匯出寬度 px")
        s.add_argument("--out")
        s.set_defaults(fn=cmd_render)

    a = ap.parse_args(argv)
    if not (a.fn is cmd_images and Path(a.file).suffix.lower() in (".docx", ".pptx")):
        need("PIL", "pillow")  # docx／pptx 內嵌圖只讀 zip，不需要 Pillow
    try:
        a.fn(a)
    except FileNotFoundError as e:
        die(f"找不到檔案：{e.filename or e}")
    except zipfile.BadZipFile:
        die("不是有效的 Office 檔（可能是舊格式 .xls／.doc／.ppt，或檔案損壞）")
    except Exception as e:  # noqa: BLE001
        name = type(e).__name__
        if name == "UnidentifiedImageError":
            die(f"不是可讀的圖片：{e}")
        if name == "com_error":
            die(f"Office 執行失敗（範圍／頁碼寫錯、檔案打不開，或 Office 正被其他視窗占用）：{e}")
        raise


if __name__ == "__main__":
    main()
