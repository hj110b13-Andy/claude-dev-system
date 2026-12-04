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

from .common import Doc, call_chain, load_key

CAP = re.compile(r"^FIGURE (\d+-\d+):\s*(.*)", re.S)
HEAD = re.compile(r"^(\d+\.\d+(?:\.\d+)*)\s+\S")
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


def section_of(doc, page_no: int, y: float) -> str:
    for pn in range(page_no, -1, -1):
        for b in sorted(doc[pn].get_text("blocks"), key=lambda b: b[1], reverse=True):
            if pn == page_no and b[1] >= y:
                continue
            m = HEAD.match(b[4].strip())
            if m and len(b[4]) < 120:
                return m.group(1)
    return ""


def find_region(page, cap_rect):
    pm = _pymupdf()
    W = page.rect.width
    limit = page.rect.height - 60
    for b in page.get_text("blocks"):
        if b[1] > cap_rect.y1 + 5 and re.match(r"^(FIGURE|TABLE) \d+-\d+:", b[4].strip()):
            limit = min(limit, b[1] - 4)
    frames = [d["rect"] for d in page.get_drawings()
              if d["rect"].width > W * 0.45 and d["rect"].height > 40 and cap_rect.y1 - 5 <= d["rect"].y0 <= cap_rect.y1 + 40]
    if frames:
        r = max(frames, key=lambda r: r.width * r.height)
        return pm.Rect(r.x0, r.y0, r.x1, min(r.y1, limit))
    rr = pm.Rect()
    for d in page.get_drawings():
        if d["rect"].y0 >= cap_rect.y1 - 2 and d["rect"].y1 <= limit:
            rr |= d["rect"]
    for info in page.get_image_info():
        r = pm.Rect(info["bbox"])
        if r.y0 >= cap_rect.y1 - 2 and r.y1 <= limit:
            rr |= r
    return rr if not rr.is_empty else pm.Rect(36, cap_rect.y1, W - 36, limit)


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


def scan(d: Doc) -> int:
    pm = _pymupdf()
    d.figs.mkdir(exist_ok=True)
    pdf = pm.open(d.pdf)
    out = []
    for page in pdf:
        blocks = page.get_text("blocks")
        for b in blocks:
            m = CAP.match(b[4].strip())
            if not m:
                continue
            cap = pm.Rect(b[:4])
            title = " ".join(m.group(2).split())
            if not title:
                same = [x for x in blocks if abs(x[1] - b[1]) < 3 and x[0] > b[2]]
                title = " ".join(" ".join(x[4].split()) for x in same)
                for x in same:
                    cap |= pm.Rect(x[:4])
            reg = find_region(page, cap)
            out.append({"id": m.group(1), "page": page.number, "title": title, "rect": [round(v, 2) for v in reg],
                        "section": section_of(pdf, page.number, cap.y0), "spans": group_labels(page, reg)})
    (d.figs / "figs.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[圖] 找到 {len(out)} 張")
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
