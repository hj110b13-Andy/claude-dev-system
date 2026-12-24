"""回答送出前的自我檢查（0.34.0）：草稿先過這支，通過才送出，送出後就不用再補一段。

使用者 2026-11-29：「能不能在寫出來給使用者看前就先把所有處理好，確定可以後再一次傳就好了，這樣也不用再補充甚麼的」。
內容有沒有查證、有沒有照使用者的話，由 tools/gate.py 扣住整則回答檢查（0.59.0；MessageDisplay：
https://code.claude.com/docs/en/hooks）；這支管格式與來源，在回答之前跑：草稿寫進暫存檔 → 跑這支 → 有問題改草稿重跑 → 通過才送。

判斷規則與 Stop 的查證／建議守門是同一套（唯一來源：hooks/usage_guard.py 的 sg_judge／sg_reco_judge），這裡不另寫。

用法（0.35.0 起建議用標準輸入，一次 Bash 呼叫就做完，不用先 Write 草稿檔——少一次模型呼叫）：
  py -3 ~/.claude/claude-dev-system/tools/answer-check.py --excerpt --prompt "使用者的問題" <<'EOF'
  （回答裡含年份、數字、來源連結或建議的句子，一句一行；不加 --excerpt 就貼完整草稿）
  EOF
  或 --file 草稿.md。沒給 --prompt：當成「使用者在問問題、也在問建議」，兩項都嚴格檢查。

0.35.0 加「網址出處」檢查（參考 GroundCheck：github.com/frizfealer/ground-check，檢查引用的東西這場對話真的打開過，
而不只是有沒有附）：草稿裡每個網址必須出現在這場對話的工具結果、工具參數、使用者訊息或 websearch.py 存檔裡；
Claude 自己前面寫過的文字不算（可能是它自己編的）。對話紀錄自動找（~/.claude/projects/<目前資料夾>/ 最新的 .jsonl），
可用 --transcript 指定；找不到就跳過這項並說明。
0.40.0 加 --excerpt（摘錄模式，hook 提示的預設用法）：只貼草稿裡含年份、數字、來源連結或建議的句子（照要送出的原文、一句一行），
不貼整份。使用者 2026-11-30「主要成本來源還能在盡可能不失品質的情況下減少嗎?」→「好，先做第 1 項並跑評測」：這一步原本占輸出 35%
（草稿整份寫一次、正式回答再寫一次）。判斷規則不變；摘錄通常很短，所以摘錄模式不套用「回答太短就放行」的門檻（SG_MIN_ANSWER）。
結束碼：0＝通過，1＝要改（每項印一行該怎麼改），2＝用法錯誤。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STRICT_PROMPT = "你建議怎麼做？這是什麼？"  # 同時觸發「問句」與「問建議」兩個條件


def load_guard():
    """repo 與安裝副本的結構相同：tools/ 旁邊就是 hooks/。"""
    path = os.path.join(os.path.dirname(HERE), "hooks", "usage_guard.py")
    spec = importlib.util.spec_from_file_location("cds_usage_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


URL_RE = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'*+,;=%]+")
# 查「寫成連結的引用」：所有 Markdown 連結 [任何文字](網址)，加上「來源：網址」。
# 0.36.1：原本只認文字含「來源／source」的連結，實測 q3 寫成 [README](網址) 就沒被查（使用者：「把那個 README 連結的漏洞補上」）。
# 裸網址仍不查（真實紀錄重播：查全部網址時誤判多是 claude.ai 設定頁、localhost、網址後黏著中文）；本機與範例網址不是引用，跳過。
SRC_RE = re.compile(r"\[[^\]]*\]\((https?://[^)\s]+)\)|(?:來源|出處)[：:]\s*(https?://[A-Za-z0-9\-._~:/?#@!$&'*+,;=%]+)")
SKIP_HOST_RE = re.compile(r"^(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]|(?:[\w-]+\.)*example\.(?:com|org|net))(?::\d+)?(?:/|$)", re.I)
WS_DIR = os.path.join(os.path.expanduser("~"), ".claude", "state", "websearch")
WS_RECENT_SEC = 24 * 3600  # 自己定的：websearch.py 存檔只認 24 小時內的


def _norm(url: str) -> str:
    u = url.split("#")[0].rstrip(".,;:，。；：、!?！？")
    u = re.sub(r"^https?://(www\.)?", "", u, flags=re.I)
    return u.rstrip("/").lower()


def find_transcript(cwd: str | None = None) -> str | None:
    """目前資料夾對應的 ~/.claude/projects/<slug>/ 裡最新的 .jsonl（Claude Code 把路徑的非英數字元換成 -）。"""
    root = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    slug = re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(cwd or os.getcwd())).lower()
    try:
        dirs = [d for d in os.listdir(root) if d.lower() == slug]
    except OSError:
        return None
    files = [os.path.join(root, d, f) for d in dirs for f in os.listdir(os.path.join(root, d)) if f.endswith(".jsonl")]
    return max(files, key=os.path.getmtime) if files else None


# 0.74.0：草稿本身就在這次工具呼叫的參數裡（標準輸入、Write 草稿檔），退回訊息也會印出沒看過的網址；
# 這些都是 Claude 自己寫的，不能拿來證明網址真的打開過（12/24 實測：編出來的網址照樣「通過」）。
OWN_CMD = re.compile(r"answer-check\.py|\bgate\.py[\"']?\s+draft\b")
OWN_TOOLS = {"Write", "Edit", "NotebookEdit", "MultiEdit"}


def _own_words(block: dict) -> bool:
    return block.get("name") in OWN_TOOLS or bool(OWN_CMD.search(str((block.get("input") or {}).get("command") or "")))


def seen_text(transcript: str, now: float | None = None) -> str:
    """這場對話裡「外面來的」文字：工具結果、工具參數、使用者訊息，加上近期 websearch.py 存檔。不含 Claude 自己寫的文字。"""
    parts, own = [], set()
    with open(transcript, encoding="utf-8", errors="replace") as f:
        for line in f:
            if '"tool_result"' not in line and '"tool_use"' not in line and '"type":"user"' not in line and '"type": "user"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            content = (d.get("message") or {}).get("content")
            if d.get("type") == "user":
                if isinstance(content, list):
                    content = [b for b in content if not (isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in own)]
                parts.append(json.dumps(content, ensure_ascii=False))  # 使用者訊息與工具結果都在 user 列
            elif d.get("type") == "assistant" and isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        if _own_words(b):
                            own.add(b.get("id"))
                        else:
                            parts.append(json.dumps(b.get("input"), ensure_ascii=False))
    now = time.time() if now is None else now
    try:
        for fn in os.listdir(WS_DIR):
            fp = os.path.join(WS_DIR, fn)
            if now - os.path.getmtime(fp) < WS_RECENT_SEC:
                with open(fp, encoding="utf-8", errors="replace") as f:
                    parts.append(f.read())
    except OSError:
        pass
    return _norm_blob(chr(10).join(parts))


def _norm_blob(text: str) -> str:
    # 不必拿掉 https://www.：_norm 過的網址本來就不含它，留著照樣是子字串（2026-11-29：長對話裡這個 re.sub 佔檢查一半時間）
    return text.replace(chr(92) + "/", "/").lower()  # JSON 裡跳脫過的斜線


def unseen_urls(answer: str, seen: str) -> list[str]:
    out = []
    for m in SRC_RE.finditer(answer):
        url = (m.group(1) or m.group(2) or "").rstrip(".,;:")
        n = _norm(url)
        if n and not SKIP_HOST_RE.match(n) and n not in seen and url not in out:
            out.append(url)
    return out


def check(answer: str, prompt: str | None, ug=None, seen: str | None = None, excerpt: bool = False) -> list[str]:
    """回要改的項目清單；空清單＝通過。seen＝這場對話外來文字（None＝不查網址出處）。
    excerpt＝只給了關鍵句摘錄：不套用最短長度門檻（其他判斷與整份草稿相同）。"""
    ug = ug or load_guard()
    if excerpt:  # 判斷函式讀模組常數 SG_MIN_ANSWER：暫時設 0，檢查完還原（ug 可能是呼叫端共用的物件）
        old = ug.SG_MIN_ANSWER
        ug.SG_MIN_ANSWER = 0
        try:
            return check(answer, prompt, ug, seen, excerpt=False)
        finally:
            ug.SG_MIN_ANSWER = old
    prompt = ug.sg_clean_prompt(prompt) if prompt else STRICT_PROMPT
    issues = []
    if ug.sg_reco_judge(answer, prompt):
        issues.append("有建議／方案，但沒有逐項標〔已查證〕（附行內連結）或〔未查證〕→ 每一項都標上；未查證的先查，查不到就刪或明說。")
    why = ug.sg_judge(prompt, answer)
    if why:
        issues.append(f"{why}，但沒有來源 → 每個關鍵數字旁附「（[來源](網址)）」；查不到標〔未附來源〕或刪掉；"
                      "不是事實宣稱（自己算的、舉例）就在末尾加一行〔不含待查證事實〕。")
    if seen is not None:
        for u in unseen_urls(answer, seen):
            issues.append(f"這個網址這場對話沒有搜到或打開過：{u} → 先用 websearch.py fetch 確認內容真的支持那句話，或拿掉這個連結。")
    return issues


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="回答送出前的自我檢查（與 Stop 查證／建議守門同一套規則）")
    ap.add_argument("--file", help="草稿檔（UTF-8）；不給就從標準輸入讀")
    ap.add_argument("--prompt", help="使用者的問題；不給就兩項都嚴格檢查")
    ap.add_argument("--transcript", help="這場對話的 .jsonl；不給就自動找")
    ap.add_argument("--no-provenance", action="store_true", help="不查網址出處")
    ap.add_argument("--excerpt", action="store_true", help="只給了關鍵句摘錄（含年份、數字、來源連結、建議的句子）：不套用最短長度門檻")
    a = ap.parse_args(argv)
    try:
        if a.file:
            with open(a.file, encoding="utf-8") as f:
                answer = f.read()
        else:
            answer = sys.stdin.read()
    except OSError as e:
        print(f"讀不到草稿：{e}")
        return 2
    if not answer.strip():
        print("草稿是空的")
        return 2
    seen = None
    if not a.no_provenance:
        tp = a.transcript or find_transcript()
        if tp and os.path.isfile(tp):
            seen = seen_text(tp)
        else:
            print("（找不到這場對話的紀錄，這次不查網址出處）")
    issues = check(answer, a.prompt, seen=seen, excerpt=a.excerpt)
    if not issues:
        print("通過：可以送出（" + ("這些句子在正式回答裡照原文寫" if a.excerpt else "正式回答照草稿內容") + "，不要再加「補充」段）。")
        return 0
    print("要改（改草稿後重跑，通過才送出）：")
    for i in issues:
        print("- " + i)
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8")
    sys.exit(main())
