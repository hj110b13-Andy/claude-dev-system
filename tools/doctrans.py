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
  py -3 doctrans.py all                        # run → figures → review → verify → pdf

相依（選用）：markitdown[pdf]、pymupdf、markdown；Chrome 或 Edge。金鑰：GEMINI_API_KEY 或 local.json 的 keys.gemini。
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
from doctrans_lib.common import Doc, auto_regions  # noqa: E402


def check_env() -> int:
    """新電腦第一次用：逐項檢查前置條件，缺的給補法。全部 OK 回 0。"""
    import importlib.util
    from doctrans_lib.makepdf import CHROME
    rows = []
    for mod, pip in (("markitdown", "markitdown[pdf]"), ("pymupdf", "pymupdf"), ("markdown", "markdown")):
        ok = importlib.util.find_spec(mod) is not None
        rows.append((ok, f"套件 {mod}", "" if ok else f"`{sys.executable} -m pip install \"{pip}\"`，或 `install.py update --with-devtools`"))
    try:
        from doctrans_lib.common import load_key
        load_key()
        rows.append((True, "Gemini 金鑰", ""))
    except SystemExit:
        rows.append((False, "Gemini 金鑰", "到 https://aistudio.google.com/api-keys 建金鑰（使用者自己按），再 `install.py web --key gemini=<金鑰>` 或設環境變數 GEMINI_API_KEY"))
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
    # -X utf8：不加的話 Windows 會用系統碼頁（cp950）寫檔（2026-12-03 實際踩到）
    subprocess.run([sys.executable, "-X", "utf8", "-m", "markitdown", str(pdf), "-o", str(src)], check=True)
    lines = src.read_text(encoding="utf-8").splitlines()
    title = a.title or next((l.strip() for l in lines[:40] if re.fullmatch(r"[A-Z0-9][A-Z0-9/\-]{4,}", l.strip())), pdf.stem)
    doc_id = a.doc_id or (m.group(1) if (m := re.search(r"\b(DS\d{6,}[A-Z]?)\b", "\n".join(lines))) else "")
    cfg = {"pdf": str(pdf), "title": title, "subtitle": a.subtitle or "", "doc_id": doc_id,
           "copyright": a.copyright or "", "product": a.product or title, "content_width": 488,
           "regions": auto_regions(lines), "fig_fixes": {"labels": {}, "titles": {}, "words": []}}
    (root / "doctrans.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[init] {root / 'doctrans.json'}：{len(cfg['regions'])} 區；請確認 title／subtitle／product 與 regions 的 kind（deep＝語意整理、table＝表格為主）")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "init", "plan", "run", "redo", "figures", "review", "verify", "pdf", "all"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--dir", default=".")
    ap.add_argument("--model")
    ap.add_argument("--limit", type=int)
    for k in ("title", "subtitle", "doc-id", "copyright", "product"):
        ap.add_argument(f"--{k}")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        return check_env()
    if a.cmd == "init":
        if not a.args:
            ap.error("init 需要 PDF 路徑")
        a.pdf = a.args[0]
        return init(a)
    from doctrans_lib import check, figures, makepdf, translate
    d = Doc(a.dir)
    ids = [x for x in a.args if re.fullmatch(r"\d{3}", x)]
    if a.cmd == "plan":
        for c in d.build_chunks():
            print(c["id"], c["kind"], d.models(c["kind"])[0], c["region"], f"第{c['part']}段", len(c["text"]))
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
