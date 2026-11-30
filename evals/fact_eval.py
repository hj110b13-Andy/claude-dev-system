"""查證題評測：每題開一場 `claude -p`（stream-json），記錄對錯、token、費用、秒數、工具呼叫與送出前檢查送了多少字。

使用者 2026-11-30：「好，先做第 1 項並跑評測」（送出前檢查只送關鍵句）。2026-11-29 那套 fact_eval.py 放在暫存資料夾遺失，
這份放 repo（evals/ 不進安裝內容）。題目：evals/fact-questions.json。

用法：py -3 evals/fact_eval.py --label 0393-full --out <資料夾> [--effort medium] [--only q1,q2]
     py -3 evals/fact_eval.py --compare <A.json> <B.json>
每題在新的暫存資料夾跑（不在專案裡，專案自動化 hook 不會介入）；session 要保留，answer-check 的網址出處檢查要讀對話紀錄。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def grade(text: str, answers: list) -> bool:
    t = (text or "").replace("年", " ").replace("月", " ").replace("日", " ")
    t_raw = text or ""

    def has(s):
        if re.fullmatch(r"\d{1,2}", s):  # 月、日：要是獨立數字（避免 2024 裡的 2、4 被當成命中）
            return re.search(rf"(?<!\d)0?{s}(?!\d)", t) is not None
        return s in t_raw
    return any(all(has(s) for s in group) for group in answers)


def run_one(q: dict, effort: str, model: str | None, timeout: int) -> dict:
    cwd = tempfile.mkdtemp(prefix="facteval-")
    cmd = ["claude", "-p", q["prompt"], "--output-format", "stream-json", "--verbose", "--effort", effort,
           "--permission-mode", "acceptEdits", "--allowedTools", "Bash", "Read", "WebFetch", "WebSearch", "Grep", "Glob"]
    if model:
        cmd += ["--model", model]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout,
                           env={**os.environ, "PYTHONUTF8": "1"})
        out = (r.stdout or b"").decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace")
    secs = round(time.time() - t0, 1)
    rec = {"id": q["id"], "secs": secs, "tools": 0, "checks": 0, "check_chars": 0, "result": "", "cost": None, "usage": {}, "error": None}
    for line in out.splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "assistant":
            for b in (ev.get("message") or {}).get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    rec["tools"] += 1
                    c = json.dumps(b.get("input"), ensure_ascii=False)
                    if "answer-check.py" in c:
                        rec["checks"] += 1
                        rec["check_chars"] += len((b.get("input") or {}).get("command") or "")
        elif ev.get("type") == "result":
            rec["result"] = ev.get("result") or ""
            rec["cost"] = ev.get("total_cost_usd")
            rec["usage"] = ev.get("usage") or {}
            rec["api_secs"] = round((ev.get("duration_api_ms") or 0) / 1000, 1)
            if ev.get("is_error"):
                rec["error"] = ev.get("subtype") or "error"
    rec["answer_chars"] = len(rec["result"])
    rec["correct"] = grade(rec["result"], q["answer"])
    u = rec["usage"]
    rec["tokens"] = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
    rec["output_tokens"] = int(u.get("output_tokens") or 0)
    return rec


def summarize(recs: list) -> dict:
    ok = [r for r in recs if not r.get("error")]
    return {"n": len(recs), "errors": len(recs) - len(ok), "correct": sum(r["correct"] for r in ok),
            "tokens": sum(r["tokens"] for r in ok), "output_tokens": sum(r["output_tokens"] for r in ok),
            "cost": round(sum(r["cost"] or 0 for r in ok), 3), "secs": round(sum(r["secs"] for r in ok), 1),
            "tools": sum(r["tools"] for r in ok), "checks": sum(r["checks"] for r in ok),
            "check_chars": sum(r["check_chars"] for r in ok), "answer_chars": sum(r["answer_chars"] for r in ok)}


def compare(a_path: str, b_path: str) -> None:
    A, B = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (a_path, b_path))
    sa, sb = A["summary"], B["summary"]
    print(f"{'項目':<14}{A['label']:>16}{B['label']:>16}   變化")
    for k in ("correct", "tokens", "output_tokens", "cost", "secs", "tools", "checks", "check_chars", "answer_chars", "errors"):
        x, y = sa[k], sb[k]
        ch = f"{(y - x) / x * 100:+.0f}%" if isinstance(x, (int, float)) and x else ""
        print(f"{k:<14}{x:>16}{y:>16}   {ch}")
    print("\n逐題（對錯／token／檢查送出字數）：")
    bm = {r["id"]: r for r in B["runs"]}
    for r in A["runs"]:
        s = bm.get(r["id"], {})
        print(f"{r['id']:<5} {'✓' if r['correct'] else '✗'} {r['tokens']:>9} {r['check_chars']:>6} | "
              f"{'✓' if s.get('correct') else '✗'} {s.get('tokens', 0):>9} {s.get('check_chars', 0):>6}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--label")
    ap.add_argument("--out")
    ap.add_argument("--effort", default="medium")
    ap.add_argument("--model")
    ap.add_argument("--only")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--compare", nargs=2)
    a = ap.parse_args(argv)
    if a.compare:
        compare(*a.compare)
        return 0
    qs = json.loads((HERE / "fact-questions.json").read_text(encoding="utf-8"))["questions"]
    if a.only:
        keep = set(a.only.split(","))
        qs = [q for q in qs if q["id"] in keep]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    recs = []
    for q in qs:
        r = run_one(q, a.effort, a.model, a.timeout)
        recs.append(r)
        print(f"{r['id']} {'✓' if r['correct'] else '✗'} tok={r['tokens']} cost={r['cost']} secs={r['secs']} "
              f"checks={r['checks']}/{r['check_chars']}字 err={r['error']}", flush=True)
        (out / f"{a.label}.json").write_text(json.dumps({"label": a.label, "summary": summarize(recs), "runs": recs},
                                                        ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summarize(recs), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
