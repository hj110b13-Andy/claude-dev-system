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

from .common import CAP_FIG as CAP, CAP_TAB, CHAPTER, DOT_LEADER, NOISE_DEFAULT, Doc, ask, cap_id, make_pool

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
            if len(s) >= 120 or re.search(NOISE_DEFAULT, " ".join(s.split())):
                continue  # 上一頁的頁尾（Intersil「5 FN8424.2 …」）不是章
            if (m := _heading(b, body)) and (m.re is HEAD or chapters is None or int(m.group(1)) in chapters):
                return m.group(1) if m.re is HEAD else m.group(1) + (".0" if m.group(2) else "")
    return ""


def _heading(b: dict, body: float):
    """小節「3.1.2 標題」或章「3 Title」標題 → match，不是就 None。要粗體或字比內文大、有英文字、不是直排：
    Infineon 圖裡的尺寸「1.32 Pin 1」「1.5 ±0.1」、Infineon／Renesas 表格儲存格「3.0 V ~ 32 V」「2.0 Mbps」都是內文字級的細字（2026-12-07）。"""
    s = b["text"].strip()
    if b.get("rot") or b["size"] < body - 0.6 or not (b.get("bold") or b["size"] > body + 0.5) or not re.search(r"[A-Za-z]{2,}", s):
        return None
    return HEAD.match(s) or (CHAPTER.match(" ".join(s.split())) if b["size"] >= body - 0.1 else None)


def confirm_chapters(pdf_path, heads: list) -> list:
    """文字偵測到的章（沒有書籤時）只留 PDF 上真的是章標題（粗體或大字、_heading 認得）的：
    onsemi LM358 的圖裡標籤「4 CRf R1 R2 + R1 follower buffer to」、封裝附註「5 Dimension E Is Measured…」是細字。"""
    pm = _pymupdf()
    pdf = pm.open(pdf_path)
    body = body_font_size(pdf)
    key = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())[:15]  # noqa: E731
    found = set()
    for page in pdf:
        for b in _blocks(page):
            m = _heading(b, body)
            if m and m.re is CHAPTER:
                found.add((int(m.group(1)), key(m.group(3))))
    return [h for h in heads if (h[1], key(h[2])) in found]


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
            # 行與行用換行接：Infineon 圖說「Figure 2」與標題是不同行、沒有標點，用空白接會跟內文「Figure 2 shows…」分不出來
            text = "\n".join(t for ln in b.get("lines", []) if (t := " ".join(s["text"].strip() for s in ln["spans"] if s["text"].strip())))
            out.append({"rect": b["bbox"], "text": text, "size": max(s["size"] for s in sp), "rot": rot,
                        "bold": all(s["flags"] & 16 or "bold" in s["font"].lower() for s in sp)})
    return out


def _is_body(b: dict, body: float, W: float = 612.0) -> bool:
    """圖的邊界：內文段落（字級≈內文、夠寬或夠長）、標題、章標題、圖說、表名、頁首頁尾；圖裡的標籤不算。"""
    s = b["text"].strip()
    if CAP.match(s) or CAP_TAB.match(s) or re.search(NOISE_DEFAULT, " ".join(s.split())):
        return True
    if b["size"] < body - 0.6 or b.get("rot"):  # 圖裡的小字、直排字（ST「8 MHz HSI RC」、Microchip 直排「FIFO, FLOW CONTROL…」）
        return False
    if _heading(b, body):
        return True
    # 段落要夠寬或夠長；圖裡的長標籤（「10/100 Ethernet Media Dependent Interface」）通常很窄
    return len(s) >= 80 or (len(s) >= 40 and (b["rect"][2] - b["rect"][0]) > W * 0.35)


def find_region(page, cap_rect, side: str = "above", body: float = 9.0, notes: bool = False):
    """side＝圖說相對於圖的位置：above（Microchip、ST：圖說在上、圖在下）、below（TI：圖在上、圖說在下）。
    範圍＝圖說與最近一個邊界（_is_body）之間的繪圖、點陣圖與小字標籤；圖說窄（左右並排的圖）就只取同一欄；
    Microchip 有外框就用外框。
    notes：跳過緊貼圖說、連續的說明文字（onsemi 圖與圖說之間夾一段「Resistor R2 sets…」），遇到圖說／標題／表格／頁首頁尾就停；
    第一次只得到細條時由 scan 重試。"""
    pm = _pymupdf()
    W, Hh = page.rect.width, page.rect.height
    blocks = _blocks(page)
    # 左右並排（同一列還有另一個圖說，TI 常見）才只取圖說所在那一欄；
    # 不能只看圖說寬度——Microchip 的「FIGURE 1-1:」與標題是分開的窄區塊（2026-12-07 回歸：1-1、7-15 只抓到半邊）
    # 兩個圖說中心高度差 25pt 內、左右分開就算並排（LM317 左右圖說高度差 15pt 以上、不重疊，2026-12-07 實測）
    cy = (cap_rect.y0 + cap_rect.y1) / 2
    # 同一列的圖說用 _split_captions 找（並排的兩三個圖說常在同一個文字區塊：ST 圖 12／13、Intersil 圖 1／2、NXP 圖 13～15）
    row = [pm.Rect(b[:4]) for b in _split_captions(page) if CAP.match(b[4].strip()) and abs((b[1] + b[3]) / 2 - cy) < 45]
    # 寬度相關的判斷用整個圖說區塊：caption_rect 只取「Fig 7.」那一段時很窄（NXP、Atmel 編號與標題分開），會被誤當成窄欄圖說
    cap_full = next((r for r in row if r.intersects(cap_rect)), cap_rect) | cap_rect
    # 水平不重疊就算另一張（onsemi 首頁三張圖靠得很近，左緣相距不到頁寬 25%，曾把圖 1、2 合成一張）
    others = [r for r in row if r.x0 > cap_rect.x1 + 5 or r.x1 < cap_rect.x0 - 5]
    # 雙欄排版（ADI）：這頁的內文段落大多不到半頁寬，且圖說也只在一欄裡 → 只取圖說那一欄（另一欄的內文不能當邊界）
    paras = [b for b in blocks if len(b["text"]) >= 80]
    two_col = len(paras) >= 3 and sum(1 for b in paras if (b["rect"][2] - b["rect"][0]) < W * 0.5) >= len(paras) * 0.7
    centered = abs((cap_full.x0 + cap_full.x1) / 2 - W / 2) < W * 0.08  # 置中圖說＝跨兩欄的整頁寬圖（ADI 圖 1）
    mid = (cap_rect.x0 + cap_rect.x1) / 2
    # 局部雙欄（onsemi LM358 圖 3：左欄內文、右欄曲線圖）：圖說整個在半頁內，且圖說附近另一半有 2 段以上不到半頁寬的內文
    one_half = cap_full.x1 < W * 0.55 or cap_full.x0 > W * 0.45
    side_paras = [b for b in blocks if _is_body(b, body, W) and (b["rect"][2] - b["rect"][0]) < W * 0.5
                  and not re.search(NOISE_DEFAULT, " ".join(b["text"].split()))  # 圖裡的分數「1/2」長得像頁碼
                  and Hh * 0.1 < b["rect"][1] and b["rect"][3] < Hh * 0.9 and abs((b["rect"][1] + b["rect"][3]) / 2 - cy) < 200
                  and (b["rect"][0] > cap_full.x1 + 20 or b["rect"][2] < cap_full.x0 - 20)]
    local_col = not centered and one_half and cap_full.width < W * 0.5 and len(side_paras) >= 2
    if len(others) >= 2:  # 三張以上並排：欄界＝相鄰圖說中心的中點
        cs = sorted([(r.x0 + r.x1) / 2 for r in others] + [mid])
        k = cs.index(mid)
        x_lo = (cs[k - 1] + mid) / 2 - 10 if k else 0
        x_hi = (mid + cs[k + 1]) / 2 + 10 if k + 1 < len(cs) else W
    elif others or local_col or (two_col and not centered and cap_rect.width < W * 0.5 and (cap_rect.x1 < W * 0.55 or cap_rect.x0 > W * 0.45)):
        x_lo, x_hi = (0, W / 2 + 10) if mid < W / 2 else (W / 2 - 10, W)
    else:
        x_lo, x_hi = 0, W
    def in_col(r) -> bool:
        cx = (r[0] + r[2]) / 2
        return x_lo <= cx <= x_hi
    # Microchip 圖有外框：外框裡的文字是圖的一部分，不能當邊界；寬度依欄寬算（ST 圖 12 並排在左欄，外框不到整頁 45%）
    frames = [d["rect"] for d in page.get_drawings()
              if d["rect"].width > (x_hi - x_lo) * 0.45 and d["rect"].x1 > x_lo and d["rect"].x0 < x_hi and d["rect"].height > 40
              and cap_rect.y1 - 5 <= d["rect"].y0 <= cap_rect.y1 + 40] if side == "above" else []
    frame = max(frames, key=lambda r: r.width * r.height) if frames else None
    # 頁首頁尾不分欄都是邊界（ST 頁尾「DS5319 Rev 20」靠右，左欄的圖 12 曾包到頁尾的 ST 商標）
    bounds = [b for b in blocks if _is_body(b, body, W) and pm.Rect(b["rect"]) != cap_rect
              and (in_col(b["rect"]) or re.search(NOISE_DEFAULT, " ".join(b["text"].split())))
              and not (frame and pm.Rect(frame).contains(pm.Rect(b["rect"])))
              # 局部雙欄（Intersil 圖 13：圖在左欄、右欄是內文）：圖說不到半頁寬時，完全在圖說另一側、本身也不到半頁寬的段落
              # 是另一欄的內文，不當邊界。置中圖說（ADI 圖 1 整頁寬圖）、整頁寬內文（NXP 內文從 x=150 起、圖說從 x=50 起）、
              # 頁首頁尾區（上下 10%，NXP 頁首副標在右半邊）不適用
              and not (cap_full.width < W * 0.5 and not centered and (b["rect"][2] - b["rect"][0]) < W * 0.5
                       and Hh * 0.1 < b["rect"][1] and b["rect"][3] < Hh * 0.9
                       and (b["rect"][0] > cap_full.x1 + 20 or b["rect"][2] < cap_full.x0 - 20))]
    # 表格（3 列 2 欄以上）也是邊界：NXP 圖 13～15 正上方是表 12，表格儲存格是小字、不算內文，會被包進圖（2026-12-07 PCA9685）
    try:
        tabs = [t for t in page.find_tables().tables if t.row_count >= 3 and t.col_count >= 2]
    except Exception:  # noqa: BLE001  舊版 pymupdf 沒有 find_tables
        tabs = []
    # 緊貼圖說（25pt 內、在圖那一側）的「表格」就是圖本身（Atmel 圖 4-2 暫存器圖畫成格子，距圖說 16pt）
    def is_fig(t) -> bool:
        return (0 <= t.bbox[1] - cap_rect.y1 < 25) if side == "above" else (0 <= cap_rect.y0 - t.bbox[3] < 25)
    bounds += [{"rect": tuple(t.bbox), "text": ""} for t in tabs
               if t.bbox[2] > x_lo and t.bbox[0] < x_hi and not pm.Rect(t.bbox).intersects(cap_rect) and not is_fig(t)
               and not (frame and pm.Rect(frame).intersects(pm.Rect(t.bbox)))]
    # 別的圖說／表名也是邊界，用拆開後的範圍：同一列兩個圖說併成一個區塊時中心會落在欄外（onsemi 圖 29／30，曾讓圖 31 包到圖 29）
    bounds += [{"rect": tuple(b[:4]), "text": b[4]} for b in _split_captions(page)
               if (CAP.match(b[4].strip()) or CAP_TAB.match(b[4].strip())) and not pm.Rect(b[:4]).intersects(cap_full) and in_col(b[:4])]
    # 邊界是頁首頁尾時再往內留 12pt：頁尾旁的廠牌商標（ST logo）比頁尾文字高一點，會被當成圖（2026-12-07 LD1117 圖 1）
    def edge(b, inward: float) -> float:
        return inward if re.search(NOISE_DEFAULT, " ".join(b["text"].split())) else 0.0

    def plain(b) -> bool:  # 一般說明文字（不是圖說、表名、標題、頁首頁尾、表格）
        t = b["text"].strip()
        return bool(t) and not (CAP.match(t) or CAP_TAB.match(t) or _heading(b, body) or re.search(NOISE_DEFAULT, " ".join(t.split())))

    def skip_notes(near: list, start: float, up: bool) -> int:
        i, last = 0, start
        while notes and i < len(near) and plain(near[i]) and (last - near[i]["rect"][3] if up else near[i]["rect"][1] - last) < 25:
            last = near[i]["rect"][1] if up else near[i]["rect"][3]
            i += 1
        return i
    if side == "below":
        above = sorted((b for b in bounds if b["rect"][3] < cap_rect.y0 - 2), key=lambda b: -b["rect"][3])
        k = skip_notes(above, cap_rect.y0, True)
        top = above[k] if len(above) > k else None
        lo = max(top["rect"][3] + edge(top, 12), Hh * 0.06) if top else Hh * 0.06
        hi = cap_rect.y0 - 1
    else:
        lo = cap_rect.y1
        below = sorted((b for b in bounds if b["rect"][1] > cap_rect.y1 + 2), key=lambda b: b["rect"][1])
        k = skip_notes(below, cap_rect.y1, False)
        bot = below[k] if len(below) > k else None
        hi = min(bot["rect"][1] - edge(bot, 12), Hh * 0.94) if bot else Hh * 0.94  # 頁尾區不算
    rr = pm.Rect()
    col = pm.Rect(x_lo, 0, x_hi, Hh)
    # 並排時，比一欄還寬的繪圖或點陣圖（Intersil 首頁圖 1／2 共用的底圖）裁到這一欄；
    # 小的不裁（NXP 圖 2 的腳位標籤會超過欄中線，裁了會切掉）
    narrow = x_lo > 0 or x_hi < W
    for r in [d["rect"] for d in page.get_drawings()] + [pm.Rect(i["bbox"]) for i in page.get_image_info()]:
        if r.height < 2.5 and r.width > W * 0.6:
            continue  # 頁首頁尾的分隔線不算圖（否則 Microchip 外框會「包不住」而改用錯的範圍）
        ov = min(r.y1, hi - 1) - max(r.y0, lo - 2)
        # 大部分落在範圍內就算（LM317 8-23 的佈線圖與圖說稍微重疊），最後再裁到邊界；欄內與否用原始範圍判斷，再裁
        if ov > 0 and ov >= 0.6 * max(r.height, 0.1) and (r.width > 1 or r.height > 1) and in_col(r):
            if narrow and r.width > (x_hi - x_lo):
                r = r & col
            rr |= pm.Rect(r.x0, max(r.y0, lo - 2), r.x1, min(r.y1, hi - 1))
    for b in blocks:  # 圖中的文字標籤也要包進來
        r = pm.Rect(b["rect"])
        if r.y0 >= lo - 1 and r.y1 <= hi + 1 and not _is_body(b, body, W) and in_col(b["rect"]) and not rr.is_empty:
            rr |= r
    # 外框要真的包住圖裡的繪圖才用（ST 會抓到一條軸線而截斷，2026-12-07）
    if frame and (rr.is_empty or pm.Rect(frame.x0 - 5, frame.y0 - 5, frame.x1 + 5, frame.y1 + 5).contains(rr)):
        rr = pm.Rect(frame.x0, frame.y0, frame.x1, min(frame.y1, hi - 3)) & col  # ST 圖 12／13 共用一個外框 → 裁到欄
    elif rr.is_empty or rr.height < 15:
        rr = pm.Rect(max(x_lo, 30), lo, min(x_hi, W - 30), hi)
    return rr


def uncaptioned(page, body: float, have: list, is_noise=None) -> list:
    """沒有圖說的圖（Renesas RL78 的時序圖、連接圖只在上方印一行粗體標題）：
    這頁的向量繪圖扣掉表格（find_tables）、頁首頁尾分隔線、已找到的圖後，相鄰的聚成一群；
    夠大（寬 ≥60、高 ≥25、至少 3 筆繪圖）才算圖，再把群組旁邊的小字標籤包進來；標題＝正上方 40pt 內最近的短行。
    find_tables 漏掉的格線表（Renesas 參數表）＝有 3 條以上橫跨整群的細橫線、2 條以上縱貫整群的細直線，不算圖。
    is_noise：doctrans.json 的頁首頁尾（Renesas 每頁「RL78/I1D 3. PACKAGE DRAWINGS」）。回傳 [(範圍, 標題)]，依由上而下。"""
    def noisy(t: str) -> bool:
        t = " ".join(t.split())
        return bool(re.search(NOISE_DEFAULT, t) or (is_noise and is_noise(t)))
    pm = _pymupdf()
    W, Hh = page.rect.width, page.rect.height
    blocks = _blocks(page)
    noise = [pm.Rect(b["rect"]) for b in blocks if noisy(b["text"])]
    top = max([r.y1 for r in noise if r.y1 < Hh * 0.2] + [Hh * 0.06])
    bot = min([r.y0 for r in noise if r.y0 > Hh * 0.8] + [Hh * 0.94])
    try:
        tables = [pm.Rect(t.bbox) + (-3, -3, 3, 3) for t in page.find_tables().tables]
    except Exception:  # noqa: BLE001  舊版 pymupdf 沒有 find_tables
        tables = []
    skip = tables + [r + (-3, -3, 3, 3) for r in have]
    rects = [d["rect"] for d in page.get_drawings()
             if d["rect"].y0 >= top + 2 and d["rect"].y1 <= bot - 2 and not (d["rect"].height < 2.5 and d["rect"].width > W * 0.6)
             and not any(t.contains(d["rect"]) for t in skip) and (d["rect"].width > 0.5 or d["rect"].height > 0.5)]
    groups: list[list] = []
    for r in rects:  # 相距 15pt 內的繪圖併成一群（併到不能再併為止）
        g = [r]
        for other in [x for x in groups if any((y + (-15, -15, 15, 15)).intersects(r) for y in x)]:
            g += other
            groups.remove(other)
        groups.append(g)
    out = []
    for g in groups:
        rr = pm.Rect()
        for r in g:
            rr |= r
        if len(g) < 3 or rr.width < 60 or rr.height < 25:
            continue
        hl = sum(1 for r in g if r.height < 2 and r.width >= rr.width * 0.9)
        vl = sum(1 for r in g if r.width < 2 and r.height >= rr.height * 0.9)
        if hl >= 3 and vl >= 2:
            continue  # 格線表格
        for _ in range(2):  # 圖旁的訊號名、方塊名稱（不是內文段落）
            for b in blocks:
                br = pm.Rect(b["rect"])
                if (rr + (-20, -12, 20, 12)).intersects(br) and not _is_body(b, body, W) and top <= br.y0 and br.y1 <= bot:
                    rr |= br
        # 標題＝粗體，或單行且不像句子（不以「.」結尾）；Note／Remark／Caution 與內文段落的最後一行不算（RL78 P93、P94）
        above = [b for b in blocks if b["rect"][3] <= rr.y0 + 1 and rr.y0 - b["rect"][3] < 40 and len(b["text"]) < 160
                 and not noisy(b["text"]) and b["rect"][2] > rr.x0 - 40 and b["rect"][0] < rr.x1 + 40
                 and not re.match(r"(Notes?|Remarks?|Caution)\b", b["text"].strip())
                 and (b.get("bold") or ("\n" not in b["text"].strip() and not b["text"].strip().endswith(".")))]
        t = max(above, key=lambda b: b["rect"][3], default=None)
        if t and CAP_TAB.match(t["text"].strip()):
            continue  # 上方是表名＝這是表格（Atmel「Table 1-1. Pin Configuration」格線表）
        out.append((rr, " ".join(t["text"].split()) if t else ""))
    return sorted(out, key=lambda x: (x[0].y0, x[0].x0))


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

# 學術論文（doctrans.json 的 doc_type＝paper）：座標軸名稱、圖例說明要翻（規格書版的「縮寫原樣保留」會讓 Gemini 全部留英文，
# 2026-12-21 He et al. 2016 七張圖的標籤全部原樣保留）
TPROMPT_PAPER = """以下是論文《{product}》中各張圖的「圖說標題」與「圖中英文標籤」，JSON 格式。
請翻成台灣繁體中文學術用語，回傳相同結構的 JSON（只要 JSON）：{"<圖號>": {"title": "中文圖說", "labels": {"<英文原字串>": "<中文>"}}}
規則：座標軸名稱、圖例說明、一般英文字詞要翻，用詞與正文一致（error→錯誤率、training error→訓練錯誤率、test error→測試錯誤率、
iter.→迭代、output size→輸出大小、image→影像、20-layer→20 層、plain→一般網路、residual→殘差網路、identity→恆等）；
模型與方法名稱（ResNet-20、VGG-19、plain-20）、層的規格（3x3 conv, 64、fc 1000、avg pool、relu、pool, /2）一律原樣保留（labels 填原字串），
數學符號、數字與單位也原樣保留；譯文要短（放回原圖相同位置）；不可用 LaTeX；
labels 必須是物件且每個輸入字串都要有一筆。

{data}"""


NUMERIC = re.compile(r"^[\d.,+\-−%]+$")


def group_labels(page, reg) -> list[dict]:
    pm = _pymupdf()
    lines, rotated = [], []
    for blk in page.get_text("dict", clip=reg)["blocks"]:
        for ln in blk.get("lines", []):
            if abs(ln["dir"][0] - 1) > 0.01:
                # 直排文字（論文的 Y 軸名稱「training error (%)」）：整行一個標籤，放回時照原方向旋轉；斜排的不動
                t = " ".join(sp["text"].strip() for sp in ln["spans"] if sp["text"].strip())
                if abs(ln["dir"][0]) < 0.01 and abs(abs(ln["dir"][1]) - 1) < 0.01 and re.search(r"[A-Za-z]{2,}", t):
                    sp0 = next(sp for sp in ln["spans"] if sp["text"].strip())
                    rotated.append({"text": t, "bbox": [round(v, 2) for v in ln["bbox"]], "size": round(max(sp["size"] for sp in ln["spans"]), 2),
                                    "color": sp0["color"], "rot": 90 if ln["dir"][1] < 0 else 270})
                continue
            cur = None
            for sp in ln["spans"]:
                if not sp["text"].strip():
                    continue
                r = pm.Rect(sp["bbox"])
                # 刻度數字和旁邊的軸名不併（He et al. 2016 圖 4「30」＋「iter. (1e4)」併成「30 迭代 (1e4)」擠成兩行）
                tick = cur and (NUMERIC.match(cur["text"]) or NUMERIC.match(sp["text"].strip())) and r.x0 - cur["rect"].x1 > sp["size"] * 0.25
                if cur and r.x0 - cur["rect"].x1 < sp["size"] * 1.2 and not tick:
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
            if (-1 <= r.y0 - last.y1 < l["size"] * 0.7 and abs(g["size"] - l["size"]) < 0.6 and ov > 0 and cx < max(r.width, last.width) * 0.5
                    and not NUMERIC.match(g["text"]) and not NUMERIC.match(l["text"])):  # 刻度數字不和上下的軸名併成一組
                hit = g
                break
        if hit:
            hit["text"] += ("" if hit["text"].endswith("-") else " ") + l["text"]
            hit["rect"] |= r
            hit["last"] = r
        else:
            groups.append({"text": l["text"], "rect": pm.Rect(r), "last": r, "size": l["size"], "color": l["color"]})
    return [{"text": g["text"], "bbox": [round(v, 2) for v in g["rect"]], "size": round(g["size"], 2), "color": g["color"]}
            for g in groups if re.search(r"[A-Za-z]{2,}", g["text"])] + rotated


def _split_captions(page) -> list[tuple]:
    """同 page.get_text("blocks")，但左右並排的兩個圖說若在同一個文字區塊（Intersil 首頁「FIGURE 1. …」「FIGURE 2. …」同一列），
    拆成兩個區塊；否則第二張圖會被漏掉（2026-12-07 ISL29125）。"""
    W = page.rect.width
    out = []
    for b in page.get_text("dict")["blocks"]:
        # 同 get_text("blocks")：span 直接接，不加空白（「I2C」「VOUT」的上下標）
        lines = [(ln["bbox"], "".join(s["text"] for s in ln["spans"]).strip()) for ln in b.get("lines", [])]
        lines = [(r, t) for r, t in lines if t]
        if not lines:
            continue
        caps = [k for k, (_, t) in enumerate(lines) if CAP.match(t)]
        if len(caps) >= 2 and max(lines[k][0][0] for k in caps) - min(lines[k][0][0] for k in caps) > W * 0.25:
            groups = {k: [lines[k]] for k in caps}
            for k, (r, t) in enumerate(lines):
                if k not in groups:  # 接續行歸給水平位置重疊最多的圖說
                    best = max(caps, key=lambda c: min(r[2], lines[c][0][2]) - max(r[0], lines[c][0][0]))
                    groups[best].append((r, t))
            for g in groups.values():
                out.append((min(r[0] for r, _ in g), min(r[1] for r, _ in g), max(r[2] for r, _ in g), max(r[3] for r, _ in g),
                            "\n".join(t for _, t in g)))
        else:
            out.append((*b["bbox"], "\n".join(t for _, t in lines)))
    return out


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
    # init 沒偵測到有編號的章（ADI、Intersil）就不認章號，否則頁尾頁碼會被當成章（2026-12-07 ISL29125）
    chapters = {int(m.group(1)) for r in d.cfg.get("regions", []) if (m := re.match(r"第 (\d+) 章", r.get("name", "")))}
    out, seen = [], set()
    for page in pdf:
        blocks = _split_captions(page)
        for b in blocks:
            s = b[4].strip()
            m = CAP.match(s)
            if not m or DOT_LEADER.search(s) or cap_id(m.group(1)) in seen:
                continue  # 圖目錄（點線）與重複出現的同一圖號（續頁）跳過
            fid = cap_id(m.group(1))
            seen.add(fid)
            cap = caption_rect(page, b) or pm.Rect(b[:4])
            title = " ".join(m.group(2).split())
            if not title:
                same = [x for x in blocks if abs(x[1] - b[1]) < 3 and x[0] > b[2]]
                title = " ".join(" ".join(x[4].split()) for x in same)
                for x in same:
                    cap |= pm.Rect(x[:4])
            reg = find_region(page, cap, side, body)
            if reg.height < 30:  # 只得到細條：圖與圖說之間夾著說明文字（onsemi），跳過那段文字重試
                reg2 = find_region(page, cap, side, body, notes=True)
                reg = reg2 if reg2.height > reg.height else reg
            # 沒有有編號的章（onsemi、ADI、Intersil）就不找小節：封面「1.0 A Low-Dropout」曾被當成小節 1.0
            sec = section_of(pdf, page.number, cap.y0, body, chapters) if chapters else ""
            out.append({"id": fid, "page": page.number, "title": title, "rect": [round(v, 2) for v in reg],
                        "section": sec, "spans": group_labels(page, reg)})
        if d.cfg.get("fig_uncaptioned"):
            have = [pm.Rect(f["rect"]) for f in out if f["page"] == page.number]
            for k, (reg, title) in enumerate(uncaptioned(page, body, have, d.is_noise), 1):
                out.append({"id": f"P{page.number + 1}-{k}", "page": page.number, "title": title, "uncaptioned": True,
                            "rect": [round(v, 2) for v in reg], "section": section_of(pdf, page.number, reg.y0, body, chapters),
                            "spans": group_labels(page, reg)})
    (d.figs / "figs.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    nu = sum(1 for f in out if f.get("uncaptioned"))
    print(f"[圖] 找到 {len(out)} 張（圖說在圖的{'下方' if side == 'below' else '上方'}）" + (f"，其中 {nu} 張沒有圖說（以上方標題行命名）" if nu else ""))
    return 0


def translate(d: Doc) -> int:
    figs = json.loads((d.figs / "figs.json").read_text(encoding="utf-8"))
    tf = d.figs / "trans.json"
    done = json.loads(tf.read_text(encoding="utf-8")) if tf.exists() else {}
    todo = [f for f in figs if f["id"] not in done]
    pool = make_pool(print)
    for i in range(0, len(todo), 6):
        batch = {f["id"]: {"title": f["title"], "labels": sorted({s["text"] for s in f["spans"]})} for f in todo[i:i + 6]}
        prompt = (TPROMPT_PAPER if d.cfg.get("doc_type") == "paper" else TPROMPT).replace("{product}", d.cfg.get("product") or d.cfg.get("title", "")).replace("{data}", json.dumps(batch, ensure_ascii=False))
        for _ in range(3):
            res = ask(pool, "figure", prompt, d.models("figure"), log=print)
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


def _clip(page, r, pad: float = 2.0):
    """圖的輸出範圍：四邊各多留 pad，但那一邊 pad 範圍內有圖外的文字（圖說、內文）就不多留。
    He et al. 2016 圖 6 的圖說在圖下緣 0.02pt 處，多留 2pt 會切到半行圖說（2026-12-21）。"""
    pm = _pymupdf()
    out = pm.Rect(r.x0 - pad, r.y0 - pad, r.x1 + pad, r.y1 + pad)
    for b in page.get_text("blocks"):
        br = pm.Rect(b[:4])
        if not b[4].strip() or br.is_empty or (br & r) == br or not br.intersects(out):
            continue  # 空白區塊、整個在圖裡（圖中標籤）、離得遠的不管
        if br.y0 >= r.y1 - 0.5:
            out.y1 = min(out.y1, max(r.y1, br.y0 - 0.1))
        elif br.y1 <= r.y0 + 0.5:
            out.y0 = max(out.y0, min(r.y0, br.y1 + 0.1))
        elif br.x0 >= r.x1 - 0.5:
            out.x1 = min(out.x1, max(r.x1, br.x0 - 0.1))
        elif br.x1 <= r.x0 + 0.5:
            out.x0 = max(out.x0, min(r.x0, br.x1 + 0.1))
    return out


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
            repl += [(pm.Rect(s["bbox"]), labels[s["text"]], s["size"], s["color"], s.get("rot", 0)) for s in f["spans"]
                     if labels.get(s["text"]) and labels[s["text"]] != s["text"]]
        if repl and font:
            for r, *_ in repl:
                page.add_redact_annot(r, fill=False)
            page.apply_redactions(images=pm.PDF_REDACT_IMAGE_NONE, graphics=pm.PDF_REDACT_LINE_ART_NONE)
            for r, zh, size, color, rot in repl:
                rgb = tuple(((color >> k) & 255) / 255 for k in (16, 8, 0))
                placed = False
                for pad in (1, 6, 14):
                    # 直排標籤：沿文字方向（直向）放寬
                    box = pm.Rect(r.x0 - 1.5, r.y0 - pad, r.x1 + 1.5, r.y1 + pad) if rot else pm.Rect(r.x0 - pad, r.y0 - 1.5, r.x1 + pad, r.y1 + 1.5)
                    fs = size
                    while fs >= size * 0.55 and not placed:
                        sh = page.new_shape()
                        if sh.insert_textbox(box, zh, fontname="cjk", fontfile=str(font), fontsize=fs, color=rgb, align=1, rotate=rot) >= 0:
                            sh.commit()
                            placed = True
                        fs -= 0.25
                    if placed:
                        break
        for f in flist:
            page.get_pixmap(dpi=dpi, clip=_clip(page, pm.Rect(f["rect"]))).save(d.figs / f"fig_{f['id']}.png")
    print(f"[圖] 輸出 {len(figs)} 張到 {d.figs}")
    return 0
