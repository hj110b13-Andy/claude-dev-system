"""回答送出前的自我檢查（0.34.0）：草稿先過這支，通過才送出，送出後就不用再補一段。

使用者 2026-11-29：「能不能在寫出來給使用者看前就先把所有處理好，確定可以後再一次傳就好了，這樣也不用再補充甚麼的」。
Claude Code 沒有能扣住整則回答的 hook（Stop 在回答顯示之後；MessageDisplay 邊串流邊一批一批處理、只改畫面：
https://code.claude.com/docs/en/hooks），所以把檢查移到回答之前：草稿寫進暫存檔 → 跑這支 → 有問題改草稿重跑 → 通過才送。

判斷規則與 Stop 的查證／建議守門是同一套（唯一來源：hooks/usage_guard.py 的 sg_judge／sg_reco_judge），這裡不另寫。

用法：
  py -3 ~/.claude/claude-dev-system/tools/answer-check.py --file 草稿.md [--prompt "使用者的問題"]
  沒給 --prompt：當成「使用者在問問題、也在問建議」，兩項都嚴格檢查。
結束碼：0＝通過，1＝要改（每項印一行該怎麼改），2＝用法錯誤。
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STRICT_PROMPT = "你建議怎麼做？這是什麼？"  # 同時觸發「問句」與「問建議」兩個條件


def load_guard():
    """repo 與安裝副本的結構相同：tools/ 旁邊就是 hooks/。"""
    path = os.path.join(os.path.dirname(HERE), "hooks", "usage_guard.py")
    spec = importlib.util.spec_from_file_location("cds_usage_guard", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check(answer: str, prompt: str | None, ug=None) -> list[str]:
    """回要改的項目清單；空清單＝通過。"""
    ug = ug or load_guard()
    prompt = ug.sg_clean_prompt(prompt) if prompt else STRICT_PROMPT
    issues = []
    if ug.sg_reco_judge(answer, prompt):
        issues.append("有建議／方案，但沒有逐項標〔已查證〕（附行內連結）或〔未查證〕→ 每一項都標上；未查證的先查，查不到就刪或明說。")
    why = ug.sg_judge(prompt, answer)
    if why:
        issues.append(f"{why}，但沒有來源 → 每個關鍵數字旁附「（[來源](網址)）」；查不到標〔未附來源〕或刪掉；"
                      "不是事實宣稱（自己算的、舉例）就在末尾加一行〔不含待查證事實〕。")
    return issues


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="回答送出前的自我檢查（與 Stop 查證／建議守門同一套規則）")
    ap.add_argument("--file", required=True, help="草稿檔（UTF-8）")
    ap.add_argument("--prompt", help="使用者的問題；不給就兩項都嚴格檢查")
    a = ap.parse_args(argv)
    try:
        with open(a.file, encoding="utf-8") as f:
            answer = f.read()
    except OSError as e:
        print(f"讀不到草稿：{e}")
        return 2
    issues = check(answer, a.prompt)
    if not issues:
        print("通過：可以送出（正式回答照草稿內容，不要再加「補充」段）。")
        return 0
    print("要改（改草稿後重跑，通過才送出）：")
    for i in issues:
        print("- " + i)
    return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
