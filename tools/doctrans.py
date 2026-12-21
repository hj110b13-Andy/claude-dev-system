"""規格書／技術 PDF 的「台灣繁中語意整理版」翻譯流水線（Gemini 免費方案＋仿原書版面 PDF）。

用法（在要放成果的資料夾執行，或用 --dir 指定）：
  py -3 doctrans.py check                      # 先檢查：套件、Gemini 金鑰、Chrome／Edge（新電腦第一次用必跑）
  py -3 doctrans.py init <PDF> [--title 型號] [--subtitle 副標] [--doc-id 文件編號] [--copyright "© …"] [--product "產品說明"]
  py -3 doctrans.py plan                       # 看分段與各段模型（不呼叫 API）
  py -3 doctrans.py run [--limit N]            # 翻譯未完成的段（可中斷續跑；額度用完隔天再跑）
  py -3 doctrans.py redo 005 007 [--model M]   # 指定段重翻（舊檔備份到 chunks/bak/）
  py -3 doctrans.py figures                    # 擷取原書圖、圖中文字中文化（scan＋translate＋render）
  py -3 doctrans.py review [NNN…] [--model M]  # Gemini 逐段語意審閱，能精確對上的修正自動套用
  py -3 doctrans.py verify                     # 比對數字、單位、十六進位、暫存器、章節、識別名稱
  py -3 doctrans.py pdf                        # 排版輸出 PDF（含表格儲存格核對）
  py -3 doctrans.py layout <PDF> [--out X]     # 保留原版面（論文用這個）：頁數、雙欄、圖表、公式都在原位；第一次先 layout --install
  py -3 doctrans.py all                        # run → figures → review → verify → pdf

相依（選用）：markitdown[pdf]、pymupdf、markdown；Chrome 或 Edge。金鑰：GEMINI_API_KEY 或 local.json 的 keys.gemini（可多把，輪替與模型排序見 tools/gemini_pool.py）。
流程與經驗見 skill cds-doc-translate。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from doctrans_lib.common import KIND_PROFILE, Doc, auto_regions, chapter_heads, detect_noise, outline_heads  # noqa: E402


def check_env() -> int:
    """新電腦第一次用：逐項檢查前置條件，缺的給補法。全部 OK 回 0。"""
    import importlib.util
    from doctrans_lib.makepdf import CHROME
    rows = []
    for mod, pip in (("markitdown", "markitdown[pdf]"), ("pymupdf", "pymupdf"), ("markdown", "markdown")):
        ok = importlib.util.find_spec(mod) is not None
        rows.append((ok, f"套件 {mod}", "" if ok else f"`{sys.executable} -m pip install \"{pip}\"`，或 `install.py update --with-devtools`"))
    import keypool
    nk = len(keypool.load_keys("gemini", "GEMINI_API_KEY"))
    rows.append((nk > 0, f"Gemini 金鑰（{nk} 把）" if nk else "Gemini 金鑰",
                 "" if nk else "到 https://aistudio.google.com/api-keys 建金鑰（使用者自己按），再 `install.py web --key gemini=<金鑰>`（可多把：不同 Google 專案的金鑰才會多出額度）或設環境變數 GEMINI_API_KEY"))
    exe = next((c for c in CHROME if c.exists()), None)
    rows.append((bool(exe), "Chrome／Edge（印 PDF）", "" if exe else "安裝 Chrome 或 Edge"))
    for ok, name, fix in rows:
        print(("✅ " if ok else "❌ ") + name + ("" if ok else "：" + fix))
    return 0 if all(r[0] for r in rows) else 1


def init(a) -> int:
    root = Path(a.dir).resolve()
    (root / "source").mkdir(parents=True, exist_ok=True)
    pdf = Path(a.pdf).resolve()
    src = root / "source" / "source_en.md"
    two_col = paper = False
    try:  # 雙欄學術論文：markitdown 會左右欄逐行交錯 → 改用依欄位順序擷取（doctrans_lib/columns.py；雙欄規格書仍用 markitdown 保留表格）
        import pymupdf
        from doctrans_lib import columns
        with pymupdf.open(pdf) as d:
            paper = columns.is_paper(d)
            two_col = paper and columns.is_two_column(d)
            if two_col:
                src.write_text(columns.extract(d), encoding="utf-8")
    except ImportError:
        pass
    if not two_col:
        # -X utf8：不加的話 Windows 會用系統碼頁（cp950）寫檔（2026-12-03 實際踩到）
        subprocess.run([sys.executable, "-X", "utf8", "-m", "markitdown", str(pdf), "-o", str(src)], check=True)
    lines = src.read_text(encoding="utf-8").splitlines()
    text = "\n".join(lines)
    meta = pdf_meta(pdf)
    title = a.title or meta.get("title") or next((l.strip() for l in lines[:40] if re.fullmatch(r"[A-Z0-9][A-Z0-9/\-]{4,}", l.strip())), pdf.stem)
    # 文件編號：Microchip「DS00002335C」、ST「DS5319」「DocID2572」、TI「SLVS044Z – 日期」、Renesas「R01DS0244EJ0241」、Intersil「FN8424.2」
    doc_id = a.doc_id or next((m.group(1) for pat in (r"\b(DS\d{6,}[A-Z]?)\b", r"\b([A-Z]{4}\d{3}[A-Z]?)\s+[–-]\s+[A-Z]{3,}", r"\b(DS\d{4,5}|DocID\d{4,6})\s+Rev\b", r"\b(R\d{2}DS\d{4}EJ\d{4})\b", r"^(FN\d{4}(?:\.\d+)?)\b")
                               if (m := re.search(pat, text, re.M))), "")
    # 版權：「© 2025 Texas Instruments Incorporated」「© 2023 STMicroelectronics」；Microchip 轉文字後 © 會掉（「2017-2021 Microchip Technology Inc.」）
    # 有 © 的優先（Renesas 法律聲明裡另有「2012 Renesas Electronics Corporation」）
    cr_pat = r"(\d{4}(?:\s*[-–]\s*\d{4})?\s+(?:[A-Z][\w.,]*\s+){0,4}?(?:Inc\.|Incorporated|STMicroelectronics|Ltd\.?|N\.V\.|AG|Corporation|LLC))"
    m = re.search(r"©\s*" + cr_pat, text) or re.search(cr_pat, text)
    cr = a.copyright or (("© " + m.group(1).strip()) if m else "")
    # 公司在年份前：NXP「© NXP Semiconductors N.V. 2015」、Intersil「Copyright Intersil Americas LLC 2013, 2014」
    if not cr and (m := re.search(r"(?:©|Copyright)\s*((?:[A-Z][\w.,]*\s+){1,4}\d{4}(?:,\s*\d{4})?)", text)):
        cr = "© " + m.group(1).strip()
    toc = meta.get("toc") or []
    heads = outline_heads(toc, lines) if toc else []
    if len(heads) < 3:
        # 沒有書籤才用文字偵測；偵測到的章要在 PDF 上真的是粗體或大字標題才算（onsemi 沒書籤、章也沒編號，
        # 圖裡標籤「4 CRf R1 R2 …」、封裝附註「5 Dimension E Is Measured…」曾被當成章，2026-12-07 LM358）
        heads = chapter_heads(lines)
        try:
            from doctrans_lib.figures import confirm_chapters
            heads = confirm_chapters(pdf, heads)
        except ImportError:  # 沒裝 pymupdf 就照文字偵測
            pass
        heads = heads if len(heads) >= 3 else []
    cfg = {"pdf": str(pdf), "title": title, "subtitle": a.subtitle or meta.get("subtitle", ""), "doc_id": doc_id,
           "copyright": cr, "product": a.product or (f"{title}（{meta['subtitle']}）" if meta.get("subtitle") else title),
           "page_size": meta.get("page_size", "letter"), "content_width": meta.get("content_width", 488),
           "chapter_dot0": bool(heads and heads[0][3]),
           "noise_lines": detect_noise(lines, title, meta.get("pages", 50), heads),
           # 圖大多沒有圖說（Renesas 時序圖只有一行標題）→ figures 另外找沒圖說的圖
           "fig_uncaptioned": meta.get("captions", 99) < meta.get("pages", 50) / 10,
           "regions": auto_regions(lines, heads=heads), "fig_fixes": {"labels": {}, "titles": {}, "words": []}}
    if paper:  # 學術論文：圖標籤用論文版提示詞（座標軸、圖例要翻）
        cfg["doc_type"] = "paper"
    (root / "doctrans.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[init] {root / 'doctrans.json'}：型號 {title}｜文件 {doc_id or '（未偵測到）'}｜{cfg['page_size']}｜{len(cfg['regions'])} 區"
          f"｜頁首頁尾 {len(cfg['noise_lines'])} 種")
    print("  請確認 title／subtitle／product 與 regions 的 kind（deep＝語意整理、table＝表格為主）")
    return 0


CHAPTER_LIKE = re.compile(r"^\d{1,2}(\.\d+)*\.?\s+[A-Z]")  # 「1. General description」「2 Applications」


def pdf_meta(pdf: Path) -> dict:
    """首頁最大字＝型號（TI 是「LM317 3-Pin Adjustable Regulator」→ 型號＋副標）、紙張大小、內文寬度、頁數。沒裝 pymupdf 就回空。"""
    try:
        import pymupdf
    except ImportError:
        return {}
    d = pymupdf.open(pdf)
    p0 = d[0]
    # 字級大的優先；同字級依出現位置（onsemi 首頁「NCP1117, NCP1117I,」與「NCV1117」同為 18pt，要取先出現的）
    # 只看水平文字：arXiv 論文左側的直排浮水印「arXiv:1512.03385v1 [cs.CV] 10 Dec 2015」字比標題大（2026-12-21）
    spans = [(s["size"], s["text"].strip()) for s in sorted(
        (s for b in p0.get_text("dict")["blocks"] for l in b.get("lines", []) if abs(l["dir"][1]) < 1e-3
         for s in l["spans"] if s["text"].strip()),
        key=lambda s: (-round(s["size"], 1), s["bbox"][1], s["bbox"][0]))]
    from doctrans_lib.common import CAP_FIG, DOT_LEADER
    out: dict = {"pages": d.page_count, "toc": d.get_toc(),
                 "captions": len({b[4].split()[1] for p in d for b in p.get_text("blocks") if CAP_FIG.match(b[4].strip()) and not DOT_LEADER.search(b[4])})}
    # 型號要像料號（有英文也有數字、至少 4 字）：ADI 首頁最大字是量程單位「g」（±16 g），不能直接取最大字
    partlike = [x for x in spans if re.match(r"^[A-Z][A-Za-z0-9/\-]*\d[A-Za-z0-9/\-]*", x[1]) and len(x[1].split()[0]) >= 4]
    # 最大字是 4 個字以上、第一個字沒有數字的標題（論文「Deep Residual Learning for Image Recognition」）就不換成像型號的字
    # （否則會取到圖裡的「CIFAR-10」，2026-12-21）
    doc_title = bool(spans) and len(spans[0][1].split()) >= 4 and not re.search(r"\d", spans[0][1].split()[0])
    if partlike and partlike[0][0] >= spans[0][0] - 8 and not doc_title:
        spans = partlike + [x for x in spans if x not in partlike]
    if spans:
        big = spans[0][1]
        if re.match(r"^[A-Z0-9][A-Za-z0-9/\-]{3,},", big):  # 「NCP1117, NCP1117I,」多個型號並列 → 取第一個
            big = big.split(",")[0]
        m = re.match(r"^([A-Z0-9][A-Za-z0-9/\-]{3,}(?:/[A-Za-z0-9\-]+)*)\s+(.+)$", big)
        if m and not re.search(r"\d", m.group(1)):  # 第一個字不像型號（論文標題「Deep Residual Learning …」）→ 整行當標題
            m = None
        out["title"], sub = (m.group(1), m.group(2)) if m else (big, "")
        if not sub:
            # 副標＝首頁上方 1/4、字級 ≥12.5、不是型號也不是章標題的各行，依位置接起來
            # （NXP「16-channel, 12-bit PWM … controller」、ADI「3-Axis, ±2 g… Digital Accelerometer」、ST「Medium-density performance line …」）；
            # 只取第二大字會抓到內文（NXP「PCA9685. It is HIGH for…」，2026-12-07）
            rows = []
            for b in p0.get_text("dict")["blocks"]:
                for ln in b.get("lines", []):
                    t = " ".join(s["text"].strip() for s in ln["spans"] if s["text"].strip())
                    sz = max((s["size"] for s in ln["spans"]), default=0)
                    # 型號清單行（onsemi「LM358E, LM2904, LM2904A, …」）不是副標
                    partlist = all(re.match(r"^[A-Z]{2,}\d", x.strip()) for x in t.split(",") if x.strip())
                    if (t and sz >= 12.5 and ln["bbox"][1] < p0.rect.height * 0.25 and out["title"] not in t and not partlist
                            and not CHAPTER_LIKE.match(t) and not re.match(r"^(Features|Datasheet|Data Sheet|FEATURES|Description|DESCRIPTION)\b", t)):
                        rows.append((ln["bbox"][1], t))
            sub = re.sub(r"\s+", " ", " ".join(t for _, t in sorted(rows))).strip()
        out["subtitle"] = sub
    w, h = p0.rect.width, p0.rect.height
    out["page_size"] = "A4" if abs(w - 595) < 5 and abs(h - 842) < 5 else "letter"
    xs = [b[0] for p in list(d)[1:6] for b in p.get_text("blocks") if len(b[4]) > 80]
    xe = [b[2] for p in list(d)[1:6] for b in p.get_text("blocks") if len(b[4]) > 80]
    if xs and xe:
        out["content_width"] = round(sorted(xe)[len(xe) * 9 // 10] - sorted(xs)[len(xs) // 10])
    d.close()  # 不關的話 Windows 上 PDF 一直被占用（刪不掉、測試的暫存資料夾清不掉）
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "init", "plan", "run", "redo", "figures", "review", "verify", "pdf", "all", "layout"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--dir", default=".")
    ap.add_argument("--model")
    ap.add_argument("--limit", type=int)
    for k in ("title", "subtitle", "doc-id", "copyright", "product"):
        ap.add_argument(f"--{k}")
    ap.add_argument("--install", action="store_true", help="layout：安裝 BabelDOC 到獨立環境")
    ap.add_argument("--reviewed", action="store_true", help="layout：標記目前譯文已逐段對照原文核對過")
    ap.add_argument("--out", help="layout：輸出 PDF 路徑")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        return check_env()
    if a.cmd == "init":
        if not a.args:
            ap.error("init 需要 PDF 路徑")
        a.pdf = a.args[0]
        return init(a)
    if a.cmd == "layout":
        from doctrans_lib import layout
        if a.install:
            return layout.install()
        if a.reviewed:
            return layout.mark_reviewed(Path(a.dir).resolve())
        if not a.args:
            ap.error("layout 需要 PDF 路徑")
        return layout.run(Path(a.args[0]).resolve(), Path(a.dir).resolve(), Path(a.out).resolve() if a.out else None)
    from doctrans_lib import check, figures, makepdf, translate
    d = Doc(a.dir)
    ids = [x for x in a.args if re.fullmatch(r"\d{3}", x)]
    if a.cmd == "plan":
        for c in d.build_chunks():
            print(c["id"], c["kind"], (d.models(c["kind"]) or ["自動（" + KIND_PROFILE.get(c["kind"], "best") + "）"])[0], c["region"], f"第{c['part']}段", len(c["text"]))
        return 0
    if a.cmd == "run":
        return translate.run(d, a.limit)
    if a.cmd == "redo":
        return translate.redo(d, ids, a.model)
    if a.cmd == "figures":
        return figures.scan(d) or figures.translate(d) or figures.render(d)
    if a.cmd == "review":
        return check.review(d, ids, a.model)
    if a.cmd == "verify":
        return check.verify(d, makepdf.clean_latex)
    if a.cmd == "pdf":
        return makepdf.build(d)
    rc = translate.run(d)
    if rc:
        return rc
    figures.scan(d) or figures.translate(d) or figures.render(d)
    check.review(d, [])
    check.verify(d, makepdf.clean_latex)
    return makepdf.build(d)


if __name__ == "__main__":
    sys.exit(main())
