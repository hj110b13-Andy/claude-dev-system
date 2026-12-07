"""原書圖片：找每張圖的範圍與圖中文字 → Gemini 翻成中文 → 在原位置換字（不塗白、保留框線）後裁成 PNG。

經驗（2026-12-04 KSZ8863）：圖範圍以圖說下方外框為準並切到下一個 FIGURE/TABLE 前（否則會把參數表包進來）；
圖中文字要以「上下緊鄰、左右對齊的行」組成標籤（PyMuPDF 的 block 會把不相干標籤併在一起）；
redaction 用 fill=False 只刪字，用白色填會蓋掉框線；Gemini 偶爾回傳原字串清單而非對照表，當作全部保留原文。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .common import CAP_FIG as CAP, CAP_TAB, CHAPTER, DOT_LEADER, NOISE_DEFAULT, Doc, call_chain, load_key

# 小節標題「3.1.2 Xxx」；1～9 開頭（圖裡的「0.1 µF」不算，2026-12-07 LM317 8-23）。
# 不可要求後面接英文字：Microchip「3.4.5 802.1P PRIORITY」後面是數字（改嚴後 KSZ 6 張圖找錯小節）
HEAD = re.compile(r"^([1-9]\d*(?:\.\d+)+)\s+\S")
CJK_FONTS = [Path(r"C:\Windows\Fonts\msjh.ttc"), Path("/System/Library/Fonts/PingFang.ttc"),
             Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")]
# 通用的用詞統一（與內文一致）；文件專屬的放 doctrans.json 的 fig_fixes
DEFAULT_WORDS = [["前文", "前置碼"], ["地址", "位址"], ["命令", "指令"], ["迴圈", "迴路"], ["連接埠", "埠"], ["鏈結", "連結"],
                 ["脈波", "脈衝"], ["框架", "封包"], ["影格", "訊框"], ["帶狀設定", "開機腳位設定"]]

TPROMPT = """以下是 {product} 規格書中各張圖的「圖說標題」與「圖中英文標籤」，JSON 格式。
請翻成台灣繁體中文工程用語，回傳相同結構的 JSON（只要 JSON）：{"<圖號>": {"title": "中文圖說", "labels": {"<英文原字串>": "<中文>"}}}
規則：訊號／腳位／暫存器名稱、縮寫、數字與單位原樣保留（labels 填原字串）；只翻一般英文字詞（YES→是、NO→否）；
譯文要短（放回原圖相同位置）；不可用 LaTeX；labels 必須是物件且每個輸入字串都要有一筆；strap-in＝開機腳位設定、frame＝訊框。

{data}"""


def _pymupdf():
    import pymupdf  # 選用相依：pip install pymupdf
    return pymupdf


def section_of(doc, page_no: int, y: float, body: float = 0.0, chapters: set | None = None) -> str:
    """圖所在的小節編號（往前找最近的「3.1.2 標題」）；該章沒有分小節就回章號（LD1117、LM317 第 5 章）。
    章標題要字級不小於內文、且章號是 init 偵測到的章（KSZ SPI 時序圖附近的「38 …」標籤曾被當成第 38 章）。"""
    for pn in range(page_no, -1, -1):
        for b in sorted(_blocks(doc[pn]), key=lambda b: b["rect"][1], reverse=True):
            if pn == page_no and b["rect"][1] >= y:
                continue
            s = b["text"].strip()
            if len(s) >= 120:
                continue
            if (m := HEAD.match(s)):
                return m.group(1)
            if ((m := CHAPTER.match(re.sub(r"\s+", " ", s))) and b["size"] >= body - 0.1 and not b.get("rot")
                    and (chapters is None or int(m.group(1)) in chapters)):
                return m.group(1) + (".0" if m.group(2) else "")
    return ""


def body_font_size(pdf) -> float:
    """內文字級＝前 15 頁字數最多的字級（圖裡的標籤通常比內文小）。"""
    from collections import Counter
    c: Counter = Counter()
    for p in list(pdf)[:15]:
        for b in p.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for s in ln["spans"]:
                    c[round(s["size"], 1)] += len(s["text"].strip())
    return c.most_common(1)[0][0] if c else 9.0


def _blocks(page) -> list[dict]:
    out = []
    for b in page.get_text("dict")["blocks"]:
        sp = [s for ln in b.get("lines", []) for s in ln["spans"] if s["text"].strip()]
        if sp:
            rot = any(abs(ln["dir"][0] - 1) > 0.01 for ln in b.get("lines", []))
            out.append({"rect": b["bbox"], "text": " ".join(s["text"].strip() for s in sp), "size": max(s["size"] for s in sp), "rot": rot})
    return out


def _is_body(b: dict, body: float, W: float = 612.0) -> bool:
    """圖的邊界：內文段落（字級≈內文、夠寬或夠長）、標題、章標題、圖說、表名、頁首頁尾；圖裡的標籤不算。"""
    s = b["text"].strip()
    if CAP.match(s) or CAP_TAB.match(s) or re.search(NOISE_DEFAULT, s):
        return True
    if b["size"] < body - 0.6 or b.get("rot"):  # 圖裡的小字、直排字（ST「8 MHz HSI RC」、Microchip 直排「FIFO, FLOW CONTROL…」）
        return False
    if HEAD.match(s) or CHAPTER.match(s):
        return True
    # 段落要夠寬或夠長；圖裡的長標籤（「10/100 Ethernet Media Dependent Interface」）通常很窄
    return len(s) >= 80 or (len(s) >= 40 and (b["rect"][2] - b["rect"][0]) > W * 0.35)


def find_region(page, cap_rect, side: str = "above", body: float = 9.0):
    """side＝圖說相對於圖的位置：above（Microchip、ST：圖說在上、圖在下）、below（TI：圖在上、圖說在下）。
    範圍＝圖說與最近一個邊界（_is_body）之間的繪圖、點陣圖與小字標籤；圖說窄（左右並排的圖）就只取同一欄；
    Microchip 有外框就用外框。"""
    pm = _pymupdf()
    W, Hh = page.rect.width, page.rect.height
    blocks = _blocks(page)
    # 左右並排（同一列還有另一個圖說，TI 常見）才只取圖說所在那一欄；
    # 不能只看圖說寬度——Microchip 的「FIGURE 1-1:」與標題是分開的窄區塊（2026-12-07 回歸：1-1、7-15 只抓到半邊）
    # 兩個圖說中心高度差 25pt 內、左右分開就算並排（LM317 左右圖說高度差 15pt 以上、不重疊，2026-12-07 實測）
    cy = (cap_rect.y0 + cap_rect.y1) / 2
    side_by_side = any(CAP.match(b["text"]) and abs((b["rect"][1] + b["rect"][3]) / 2 - cy) < 45
                       and abs(b["rect"][0] - cap_rect.x0) > W * 0.25 for b in blocks)
    # 雙欄排版（ADI）：這頁的內文段落大多不到半頁寬，且圖說也只在一欄裡 → 只取圖說那一欄（另一欄的內文不能當邊界）
    paras = [b for b in blocks if len(b["text"]) >= 80]
    two_col = len(paras) >= 3 and sum(1 for b in paras if (b["rect"][2] - b["rect"][0]) < W * 0.5) >= len(paras) * 0.7
    centered = abs((cap_rect.x0 + cap_rect.x1) / 2 - W / 2) < W * 0.08  # 置中圖說＝跨兩欄的整頁寬圖（ADI 圖 1）
    if side_by_side or (two_col and not centered and cap_rect.width < W * 0.5 and (cap_rect.x1 < W * 0.55 or cap_rect.x0 > W * 0.45)):
        mid = (cap_rect.x0 + cap_rect.x1) / 2
        x_lo, x_hi = (0, W / 2 + 10) if mid < W / 2 else (W / 2 - 10, W)
    else:
        x_lo, x_hi = 0, W
    def in_col(r) -> bool:
        cx = (r[0] + r[2]) / 2
        return x_lo <= cx <= x_hi
    # Microchip 圖有外框：外框裡的文字是圖的一部分，不能當邊界
    frames = [d["rect"] for d in page.get_drawings()
              if d["rect"].width > W * 0.45 and d["rect"].height > 40 and cap_rect.y1 - 5 <= d["rect"].y0 <= cap_rect.y1 + 40] if side == "above" else []
    frame = max(frames, key=lambda r: r.width * r.height) if frames else None
    bounds = [b for b in blocks if _is_body(b, body, W) and in_col(b["rect"]) and pm.Rect(b["rect"]) != cap_rect
              and not (frame and pm.Rect(frame).contains(pm.Rect(b["rect"])))]
    # 邊界是頁首頁尾時再往內留 12pt：頁尾旁的廠牌商標（ST logo）比頁尾文字高一點，會被當成圖（2026-12-07 LD1117 圖 1）
    def edge(b, inward: float) -> float:
        return inward if re.search(NOISE_DEFAULT, b["text"].strip()) else 0.0
    if side == "below":
        above = [b for b in bounds if b["rect"][3] < cap_rect.y0 - 2]
        top = max(above, key=lambda b: b["rect"][3], default=None)
        lo = max(top["rect"][3] + edge(top, 12), Hh * 0.06) if top else Hh * 0.06
        hi = cap_rect.y0 - 1
    else:
        lo = cap_rect.y1
        below = [b for b in bounds if b["rect"][1] > cap_rect.y1 + 2]
        bot = min(below, key=lambda b: b["rect"][1], default=None)
        hi = min(bot["rect"][1] - edge(bot, 12), Hh * 0.94) if bot else Hh * 0.94  # 頁尾區不算
    rr = pm.Rect()
    for r in [d["rect"] for d in page.get_drawings()] + [pm.Rect(i["bbox"]) for i in page.get_image_info()]:
        if r.height < 2.5 and r.width > W * 0.6:
            continue  # 頁首頁尾的分隔線不算圖（否則 Microchip 外框會「包不住」而改用錯的範圍）
        ov = min(r.y1, hi - 1) - max(r.y0, lo - 2)
        # 大部分落在範圍內就算（LM317 8-23 的佈線圖與圖說稍微重疊），最後再裁到邊界
        if ov > 0 and ov >= 0.6 * max(r.height, 0.1) and (r.width > 1 or r.height > 1) and in_col(r):
            rr |= pm.Rect(r.x0, max(r.y0, lo - 2), r.x1, min(r.y1, hi - 1))
    for b in blocks:  # 圖中的文字標籤也要包進來
        r = pm.Rect(b["rect"])
        if r.y0 >= lo - 1 and r.y1 <= hi + 1 and not _is_body(b, body, W) and in_col(b["rect"]) and not rr.is_empty:
            rr |= r
    # 外框要真的包住圖裡的繪圖才用（ST 會抓到一條軸線而截斷，2026-12-07）
    if frame and (rr.is_empty or pm.Rect(frame.x0 - 5, frame.y0 - 5, frame.x1 + 5, frame.y1 + 5).contains(rr)):
        return pm.Rect(frame.x0, frame.y0, frame.x1, min(frame.y1, hi - 3))
    if rr.is_empty or rr.height < 15:
        rr = pm.Rect(max(x_lo, 30), lo, min(x_hi, W - 30), hi)
    return rr


CAPTION_BELOW_VENDORS = re.compile(r"Texas Instruments|www\.ti\.com|Analog Devices|www\.analog\.com|NXP Semiconductors|www\.nxp\.com")


def caption_side(pdf) -> str:
    """圖說在圖的上方（above：Microchip、ST）或下方（below：TI）。
    先看每個圖說離上方、下方最近的繪圖哪邊近（全書投票）；TI 的圖上下堆疊太密會打平（2026-12-07 實測 LM317 25:25），
    打平時依廠牌慣例：TI／ADI／NXP 圖說在下，其他在上。doctrans.json 的 fig_caption 可手動指定。"""
    pm = _pymupdf()
    up = down = 0
    for p in pdf:
        # 細長的分隔線不算（NXP 每個圖說正下方都有一條橫線，曾讓投票 2:33 判反，2026-12-07 PCA9685）
        W = p.rect.width
        g = [d["rect"] for d in p.get_drawings() if (d["rect"].width > 3 or d["rect"].height > 3)
             and not (d["rect"].height < 2.5 and d["rect"].width > W * 0.3)] + [pm.Rect(i["bbox"]) for i in p.get_image_info()]
        for b in p.get_text("blocks"):
            s = b[4].strip()
            if not CAP.match(s) or DOT_LEADER.search(s):
                continue
            da = min([b[1] - r.y1 for r in g if r.y1 <= b[1] + 1] + [999])
            db = min([r.y0 - b[3] for r in g if r.y0 >= b[3] - 1] + [999])
            up += da < db
            down += db < da
    if up > down * 1.3:
        return "below"
    if down > up * 1.3:
        return "above"
    text = pdf[0].get_text() + pdf[-1].get_text()
    return "below" if CAPTION_BELOW_VENDORS.search(text) else "above"


def group_labels(page, reg) -> list[dict]:
    pm = _pymupdf()
    lines = []
    for blk in page.get_text("dict", clip=reg)["blocks"]:
        for ln in blk.get("lines", []):
            if abs(ln["dir"][0] - 1) > 0.01:
                continue  # 旋轉文字保留原文
            cur = None
            for sp in ln["spans"]:
                if not sp["text"].strip():
                    continue
                r = pm.Rect(sp["bbox"])
                if cur and r.x0 - cur["rect"].x1 < sp["size"] * 1.2:
                    cur["text"] += " " + sp["text"].strip()
                    cur["rect"] |= r
                else:
                    cur = {"text": sp["text"].strip(), "rect": r, "size": sp["size"], "color": sp["color"]}
                    lines.append(cur)
    lines.sort(key=lambda l: (l["rect"].y0, l["rect"].x0))
    groups: list[dict] = []
    for l in lines:
        r = l["rect"]
        hit = None
        for g in groups:
            last = g["last"]
            ov = min(r.x1, last.x1) - max(r.x0, last.x0)
            cx = abs((r.x0 + r.x1) / 2 - (last.x0 + last.x1) / 2)
            if -1 <= r.y0 - last.y1 < l["size"] * 0.7 and abs(g["size"] - l["size"]) < 0.6 and ov > 0 and cx < max(r.width, last.width) * 0.5:
                hit = g
                break
        if hit:
            hit["text"] += ("" if hit["text"].endswith("-") else " ") + l["text"]
            hit["rect"] |= r
            hit["last"] = r
        else:
            groups.append({"text": l["text"], "rect": pm.Rect(r), "last": r, "size": l["size"], "color": l["color"]})
    return [{"text": g["text"], "bbox": [round(v, 2) for v in g["rect"]], "size": round(g["size"], 2), "color": g["color"]}
            for g in groups if re.search(r"[A-Za-z]{2,}", g["text"])]


def caption_rect(page, b):
    """圖說的實際範圍＝以「Figure N」開頭的那一行＋它下面同字級的接續行。
    PDF 有時把圖裡最後一列標籤和圖說放在同一個文字區塊（ADI 圖 3 的 SCLK 列），用整個區塊會把圖從中間切斷。"""
    pm = _pymupdf()
    lines = [ln for blk in page.get_text("dict", clip=pm.Rect(b[:4]) + (-1, -1, 1, 1))["blocks"] for ln in blk.get("lines", [])]
    texts = [(" ".join(s["text"] for s in ln["spans"]).strip(), ln) for ln in lines]
    i = next((k for k, (t, _) in enumerate(texts) if CAP.match(t)), None)
    if i is None:
        return None
    first = texts[i][1]
    size = max((s["size"] for s in first["spans"]), default=0)
    r = pm.Rect(first["bbox"])
    for t, ln in texts[i + 1:i + 4]:
        lr = pm.Rect(ln["bbox"])
        if t and 0 <= lr.y0 - r.y1 < size * 0.9 and abs(max((s["size"] for s in ln["spans"]), default=0) - size) < 0.6:
            r |= lr
    return r


def scan(d: Doc) -> int:
    pm = _pymupdf()
    d.figs.mkdir(exist_ok=True)
    pdf = pm.open(d.pdf)
    side = d.cfg.get("fig_caption") or caption_side(pdf)
    body = body_font_size(pdf)
    chapters = {int(m.group(1)) for r in d.cfg.get("regions", []) if (m := re.match(r"第 (\d+) 章", r.get("name", "")))} or None
    out, seen = [], set()
    for page in pdf:
        blocks = page.get_text("blocks")
        for b in blocks:
            s = b[4].strip()
            m = CAP.match(s)
            if not m or DOT_LEADER.search(s) or m.group(1) in seen:
                continue  # 圖目錄（點線）與重複出現的同一圖號（續頁）跳過
            seen.add(m.group(1))
            cap = caption_rect(page, b) or pm.Rect(b[:4])
            title = " ".join(m.group(2).split())
            if not title:
                same = [x for x in blocks if abs(x[1] - b[1]) < 3 and x[0] > b[2]]
                title = " ".join(" ".join(x[4].split()) for x in same)
                for x in same:
                    cap |= pm.Rect(x[:4])
            reg = find_region(page, cap, side, body)
            out.append({"id": m.group(1), "page": page.number, "title": title, "rect": [round(v, 2) for v in reg],
                        "section": section_of(pdf, page.number, cap.y0, body, chapters), "spans": group_labels(page, reg)})
    (d.figs / "figs.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[圖] 找到 {len(out)} 張（圖說在圖的{'下方' if side == 'below' else '上方'}）")
    return 0


def translate(d: Doc) -> int:
    figs = json.loads((d.figs / "figs.json").read_text(encoding="utf-8"))
    tf = d.figs / "trans.json"
    done = json.loads(tf.read_text(encoding="utf-8")) if tf.exists() else {}
    todo = [f for f in figs if f["id"] not in done]
    key = load_key()
    for i in range(0, len(todo), 6):
        batch = {f["id"]: {"title": f["title"], "labels": sorted({s["text"] for s in f["spans"]})} for f in todo[i:i + 6]}
        prompt = TPROMPT.replace("{product}", d.cfg.get("product") or d.cfg.get("title", "")).replace("{data}", json.dumps(batch, ensure_ascii=False))
        for _ in range(3):
            res = call_chain(d.models("figure"), key, prompt, set(), log=print)
            if not res:
                break
            try:
                obj = json.loads(re.sub(r"^```(json)?|```$", "", res[0].strip(), flags=re.M).strip())
                for v in obj.values():
                    if isinstance(v.get("labels"), list):
                        v["labels"] = {s: s for s in v["labels"]}
                if all(isinstance(obj.get(k, {}).get("labels"), dict) or not batch[k]["labels"] for k in batch):
                    done.update(obj)
                    tf.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
                    print("[圖譯]", ", ".join(batch), res[1])
                    break
            except Exception as e:  # noqa: BLE001
                print("[重試]", type(e).__name__, str(e)[:80])
            time.sleep(10)
        else:
            return 3
        time.sleep(5)
    return 0


def load_trans(d: Doc) -> dict:
    """trans.json＋修正（通用 DEFAULT_WORDS＋doctrans.json 的 fig_fixes）；render 與 pdf 都從這裡拿。"""
    tf = d.figs / "trans.json"
    trans = json.loads(tf.read_text(encoding="utf-8")) if tf.exists() else {}
    fx = d.cfg.get("fig_fixes") or {}
    words = DEFAULT_WORDS + (fx.get("words") or []) + [["(", "（"], [")", "）"]]

    def fix(s: str) -> str:
        for a, b in words:
            s = s.replace(a, b)
        return s
    for fid, v in trans.items():
        v["title"] = (fx.get("titles") or {}).get(fid) or fix(v.get("title", ""))
        v["labels"] = {en: (fx.get("labels") or {}).get(en) or (fix(zh) if zh != en else zh) for en, zh in (v.get("labels") or {}).items()}
    return trans


def render(d: Doc, dpi: int = 200) -> int:
    pm = _pymupdf()
    figs = json.loads((d.figs / "figs.json").read_text(encoding="utf-8"))
    trans = load_trans(d)
    font = next((f for f in CJK_FONTS if f.exists()), None)
    pdf = pm.open(d.pdf)
    by_page: dict[int, list] = {}
    for f in figs:
        by_page.setdefault(f["page"], []).append(f)
    for pn, flist in by_page.items():
        page = pdf[pn]
        repl = []
        for f in flist:
            labels = trans.get(f["id"], {}).get("labels", {})
            repl += [(pm.Rect(s["bbox"]), labels[s["text"]], s["size"], s["color"]) for s in f["spans"]
                     if labels.get(s["text"]) and labels[s["text"]] != s["text"]]
        if repl and font:
            for r, *_ in repl:
                page.add_redact_annot(r, fill=False)
            page.apply_redactions(images=pm.PDF_REDACT_IMAGE_NONE, graphics=pm.PDF_REDACT_LINE_ART_NONE)
            for r, zh, size, color in repl:
                rgb = tuple(((color >> k) & 255) / 255 for k in (16, 8, 0))
                placed = False
                for pad in (1, 6, 14):
                    box = pm.Rect(r.x0 - pad, r.y0 - 1.5, r.x1 + pad, r.y1 + 1.5)
                    fs = size
                    while fs >= size * 0.55 and not placed:
                        sh = page.new_shape()
                        if sh.insert_textbox(box, zh, fontname="cjk", fontfile=str(font), fontsize=fs, color=rgb, align=1) >= 0:
                            sh.commit()
                            placed = True
                        fs -= 0.25
                    if placed:
                        break
        for f in flist:
            page.get_pixmap(dpi=dpi, clip=pm.Rect(f["rect"]) + (-2, -2, 2, 2)).save(d.figs / f"fig_{f['id']}.png")
    print(f"[圖] 輸出 {len(figs)} 張到 {d.figs}")
    return 0
