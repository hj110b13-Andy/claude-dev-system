#!/usr/bin/env python3
"""用到才呼叫的搜尋／抓頁工具（0.29.0）：直接當 MCP 客戶端呼叫本系統註冊的 HTTP MCP 伺服器，不靠 Claude Code 常駐載入。只用標準庫。

起因（使用者 2026-11-25）：「擋掉搜尋類 MCP這部分，有辦法不要看專案擋掉，而是要用到搜尋類時再呼叫嗎?」。實測 /context：
搜尋類 MCP 的伺服器說明每個請求都送（約 4.5k token），擋掉 8 個伺服器每請求省 7,760。改成這支腳本＋skill `cds-websearch`，
說明只在用到時才載入。第一階段與現有 MCP 並存，比較過品質再決定是否拿掉 MCP。

伺服器清單（唯一來源）：安裝器 `installer/cds/web.py` 的 desired_servers() 在同步 MCP 時寫出
`<CLAUDE_HOME>/claude-dev-system/config/websearch-servers.json`（{名稱: {url, headers}}，含金鑰，不進 repo、不印出）。

例外：`jina`（Jina Reader，免金鑰）不是 MCP，是「GET／POST 網址、回 Markdown」的一般 HTTP 服務；清單裡標 `"kind": "reader"`，只用在 fetch。

協定：MCP Streamable HTTP（initialize → notifications/initialized → tools/list／tools/call；回應可能是 JSON 或 SSE）。
2026-11-25 實測 12 個伺服器全部可用（tavily 免金鑰要 header X-Tavily-Access-Mode: keyless，registry 已含）。

用法：
  python websearch.py servers                         # 列出可用的伺服器
  python websearch.py tools exa                       # 列某個伺服器的工具與參數（用到才查）
  python websearch.py search "查詢字" [--via exa] [--n 5]
  python websearch.py fetch https://… [--via firecrawl] [--objective "要找什麼"]
  python websearch.py call context7 resolve-library-id '{"libraryName":"requests","query":"timeout"}'
  共用：--max N（印出的最多字數；預設 search 10000、其他 8000）、--grep "詞1|詞2"（只印全文中含這些詞的段落）；完整結果一律存檔並印路徑
  search 會把 JSON 結果整理成每筆「標題、網址、摘錄」（每筆最多 800 字），確保每一筆都看得到
免費優先：search／fetch 依 SEARCH_ORDER／FETCH_ORDER，每家先用免金鑰版，回限流／額度用完（HTTP 429／402／5xx，或內容含
daily／monthly_cap_reached、rate limit 等）就改用同一家的 `-key` 版（第 1 把金鑰）、`-key2`、`-key3`…（0.48.0：同一家可存多把），
同一家全部不能用才換下一家。結束碼：0 成功、2 用法錯誤、3 全部失敗。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import keypool  # noqa: E402  測試模式的金鑰額度上限（0.49.0）

PROTO = "2025-06-18"
UA = "cds-websearch/0.29"
TIMEOUT = 60
SEARCH_ORDER = ["parallel", "exa", "tavily", "firecrawl"]
FETCH_ORDER = ["parallel", "exa", "tavily", "jina", "firecrawl"]  # jina 排在 firecrawl 前：與 web-sources.md「讀整頁的三步」同順序
LIMIT_HTTP = {402, 429, 500, 502, 503, 504}
# 伺服器回 200 但內容是「額度用完／限流」的說法（tavily keyless 實測：2026-11-25 回 daily_cap_reached、2026-12-01 回 monthly_cap_reached_bonus_eligible，isError 都沒設）
LIMIT_TEXT = re.compile(r"(?:daily|monthly|weekly)_cap_reached|rate.?limit|too many requests|quota (?:exceeded|reached)|credits? (?:exhausted|insufficient)"
                        r"|insufficient credits|payment required|upgrade your plan", re.I)
# 「rate limit／too many requests」也常出現在正常搜尋結果的內文（查「Gemini rate limits」整頁都是這個詞，2026-12-08 實測 exa／tavily 6 家全被誤判成限流）：
# 成功回應（沒有 isError）只認額度專用字樣，或整份很短、像錯誤訊息的回應才看一般字樣
LIMIT_STRONG_TEXT = re.compile(r"(?:daily|monthly|weekly)_cap_reached|quota (?:exceeded|reached)|credits? (?:exhausted|insufficient)"
                               r"|insufficient credits|payment required|upgrade your plan", re.I)
LIMIT_SHORT_MAX = 600  # 自己定的：錯誤訊息通常一兩百字，正常結果至少上千字


def looks_limited(text: str, is_error: bool) -> bool:
    """回應內容是不是限流／額度用完（純函式，有測試）。"""
    head = text[:2000]
    if is_error or len(text.strip()) <= LIMIT_SHORT_MAX:
        return bool(LIMIT_TEXT.search(head))
    return bool(LIMIT_STRONG_TEXT.search(head))
KEEP_DAYS = 7  # 自己定的：存檔結果保留 7 天


def claude_home() -> Path:
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(env) if env else Path.home() / ".claude"


def registry_path(home: Path | None = None) -> Path:
    return (home or claude_home()) / "claude-dev-system" / "config" / "websearch-servers.json"


def load_registry(home: Path | None = None) -> dict:
    p = registry_path(home)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in (d.get("servers") or {}).items() if isinstance(v, dict) and v.get("url")}


class LimitError(Exception):
    """限流或額度用完：可以換金鑰版或下一家。"""


class CallError(Exception):
    """其他錯誤（連不上、參數錯）。"""


def _post(url: str, body: dict, headers: dict, sid: str | None = None, timeout: int = TIMEOUT):
    h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
         "MCP-Protocol-Version": PROTO, "User-Agent": UA, **headers}
    if sid:
        h["Mcp-Session-Id"] = sid
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ctype = r.headers.get("Content-Type", "")
            new_sid = r.headers.get("Mcp-Session-Id") or sid
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in LIMIT_HTTP:
            raise LimitError(f"HTTP {e.code}") from None
        raise CallError(f"HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise CallError(f"連線失敗：{type(e).__name__}") from None
    return parse_response(raw, ctype, body.get("id")), new_sid


def parse_response(raw: str, ctype: str, want_id=None):
    """JSON 或 SSE（data: 行）都解；SSE 取 id 相符的那則，沒有就取最後一則。"""
    if "event-stream" in ctype:
        msgs = []
        for block in raw.replace("\r\n", "\n").split("\n\n"):
            data = "\n".join(ln[5:].lstrip() for ln in block.splitlines() if ln.startswith("data:"))
            if data:
                try:
                    msgs.append(json.loads(data))
                except ValueError:
                    pass
        return next((m for m in msgs if m.get("id") == want_id), msgs[-1] if msgs else None)
    return json.loads(raw) if raw.strip() else None


def _session(spec: dict):
    headers = dict(spec.get("headers") or {})
    res, sid = _post(spec["url"], {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                   "params": {"protocolVersion": PROTO, "capabilities": {},
                                              "clientInfo": {"name": "cds-websearch", "version": "0.29"}}}, headers)
    if not res or "error" in res:
        raise CallError(f"initialize 失敗：{(res or {}).get('error')}")
    try:
        _post(spec["url"], {"jsonrpc": "2.0", "method": "notifications/initialized"}, headers, sid)
    except (CallError, LimitError):
        pass  # 有些伺服器對通知回 202 空內容或非 200
    return headers, sid


def rpc(spec: dict, method: str, params: dict):
    """開一個 session 打一次 method；回 result dict。"""
    headers, sid = _session(spec)
    res, _ = _post(spec["url"], {"jsonrpc": "2.0", "id": 2, "method": method, "params": params}, headers, sid)
    if not res:
        raise CallError("沒有回應")
    if "error" in res:
        msg = json.dumps(res["error"], ensure_ascii=False)
        if LIMIT_TEXT.search(msg):
            raise LimitError(msg[:200])
        raise CallError(msg[:300])
    return res.get("result") or {}


def result_text(result: dict) -> str:
    parts = []
    for c in result.get("content") or []:
        if isinstance(c, dict):
            if c.get("type") == "text":
                parts.append(c.get("text", ""))
            elif c.get("type") == "resource":
                parts.append(str((c.get("resource") or {}).get("text", "")))
    if not parts and result.get("structuredContent") is not None:
        parts.append(json.dumps(result["structuredContent"], ensure_ascii=False, indent=1))
    return "\n".join(parts)


# Jina Reader（`"kind": "reader"`）：免金鑰每分鐘 20 次、以 IP 計（jina.ai/reader 的速率表；2026-12-24 實測回應標頭 x-ratelimit-limit: 20）。
# 目標網站擋它時 Jina 自己仍回 HTTP 200，只在開頭寫 Warning（2026-12-24 實測 dcard.tw：200＋「Target URL returned error 403」），
# 不判斷就會把「Just a moment...」當成網頁內容交出去，而不換下一家。
READER_TOOL = "read_url"
READER_TARGET_ERROR = re.compile(r"^Warning: Target URL returned error (\d{3}[^\n]*)", re.M)
READER_BODY = "Markdown Content:"


def reader_text(raw: str) -> str:
    """檢查 Jina 的 200 回應：目標網站回錯誤或沒有正文就丟 CallError（換下一家），其他原樣回傳（純函式，有測試）。"""
    head, mark, body = raw.partition(READER_BODY)
    m = READER_TARGET_ERROR.search(head if mark else raw[:2000])  # 只看正文之前：正文本身可能在講這句話
    if m:
        raise CallError(f"目標網站回 {m.group(1).strip()}")
    if not (body if mark else raw).strip():
        raise CallError("讀到的頁面沒有內容")
    return raw


def read_page(spec: dict, url: str, timeout: int = TIMEOUT) -> str:
    """用 Jina Reader 讀一頁。網址放在 POST 內文：含 ?、# 或中文的網址不必接在路徑後面（官方建議帶 # 的網址用 POST）。"""
    req = urllib.request.Request(spec["url"], data=json.dumps({"url": url}).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "text/plain", "User-Agent": UA, **(spec.get("headers") or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code in LIMIT_HTTP:
            raise LimitError(f"HTTP {e.code}") from None
        raise CallError(f"HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise CallError(f"連線失敗：{type(e).__name__}") from None
    return reader_text(raw)


def call_tool(spec: dict, tool: str, args: dict) -> str:
    if spec.get("kind") == "reader":
        if tool != READER_TOOL or not args.get("url"):
            raise CallError(f"這個服務只能讀網頁：工具 {READER_TOOL}，參數 {{\"url\": \"https://…\"}}")
        return read_page(spec, args["url"])
    r = rpc(spec, "tools/call", {"name": tool, "arguments": args})
    text = result_text(r)
    if looks_limited(text, bool(r.get("isError"))):
        raise LimitError(text[:200].replace("\n", " "))
    if r.get("isError"):
        raise CallError(text[:300].replace("\n", " "))
    return text


# 各家搜尋／抓頁工具與參數（2026-11-25 用 tools/list 對過名稱；參數只放必要的，細節用 `tools <伺服器>` 查）
def search_args(svc: str, query: str, n: int):
    return {
        "parallel": ("web_search", {"objective": query, "search_queries": [query]}),
        "exa": ("web_search_exa", {"query": query, "numResults": n}),
        "tavily": ("tavily_search", {"query": query, "max_results": n}),
        "firecrawl": ("firecrawl_search", {"query": query, "limit": n}),
    }[svc]


def fetch_args(svc: str, url: str, objective: str | None):
    return {
        "parallel": ("web_fetch", {"urls": [url], **({"objective": objective} if objective else {})}),
        "exa": ("web_fetch_exa", {"urls": [url]}),
        "tavily": ("tavily_extract", {"urls": [url]}),
        "jina": (READER_TOOL, {"url": url}),
        "firecrawl": ("firecrawl_scrape", {"url": url, "formats": ["markdown"]}),
    }[svc]


def variants(reg: dict, svc: str) -> list[str]:
    """同一家的試用順序：免金鑰版 <svc> → 金鑰版 <svc>-key（第 1 把）→ <svc>-key2、-key3…（依序號）。只列 reg 裡有的。"""
    extra = sorted((int(m.group(1)), n) for n in reg if (m := re.fullmatch(re.escape(svc) + r"-key(\d+)", n)))
    return [n for n in (svc, svc + "-key") if n in reg] + [n for _, n in extra]


def base_of(name: str) -> str:
    """exa-key2 → exa；exa-key → exa；exa → exa。"""
    return re.sub(r"-key\d*$", "", name)


def run_chain(reg: dict, order: list, build, log=print):
    """依序試每家：免金鑰版 → 同家金鑰版第 1、2…把（限流時）→ 下一家。回 (伺服器名稱, 文字)；全部失敗丟 CallError。"""
    tried = []
    for svc in order:
        for name in variants(reg, svc):
            spec = reg.get(name)
            if not spec:
                continue
            tool, args = build(svc)
            if name != svc and keypool.test_mode():  # 測試模式：金鑰版每把最多用額度的 20%（免金鑰版不計）
                tb = keypool.TestBudget(svc)
                if not tb.allow(name):
                    tried.append(f"{name}：測試額度（20%）已用完")
                    continue
                tb.spend(name)
            try:
                return name, call_tool(spec, tool, args)
            except LimitError as e:
                tried.append(f"{name}：限流／額度用完（{e}）")
                log(f"〔{name} 限流或額度用完，改用下一個〕")
                continue
            except CallError as e:
                tried.append(f"{name}：{e}")
                if name != svc:  # 金鑰版出錯（例如這把金鑰失效 401）：同一家還有下一把就接著試
                    log(f"〔{name} 失敗：{e}，改用下一把金鑰或下一家〕")
                    continue
                log(f"〔{name} 失敗：{e}，改用下一家〕")
                break  # 免金鑰版的非限流錯誤（連不上、參數錯）：同家金鑰版大概也一樣，直接換下一家
    raise CallError("全部失敗：" + "；".join(tried) if tried else "沒有可用的伺服器（先跑 install.py web 啟用聯網來源）")


def call_with_fallback(reg: dict, name: str, tool: str, args: dict, log=print):
    """`call` 也免費優先（0.31.1）：指定免金鑰版而它限流／額度用完時，自動改用同一家的金鑰版第 1、2…把；
    指定 `-key`／`-keyN` 就從那一把開始往後試（0.48.0）。
    使用者 2026-11-25：「腳本可用也是一樣先用免金鑰，不能用免金鑰才改用金鑰版嗎?」——原本 call 沒有這個切換。"""
    names = variants(reg, base_of(name))
    names = names[names.index(name):] if name in names else [name]
    last = None
    for i, n in enumerate(names):
        try:
            return n, call_tool(reg[n], tool, args)
        except LimitError as e:
            last = e
            if i + 1 < len(names):
                log(f"〔{n} 限流或額度用完（{e}），改用 {names[i + 1]}〕")
    raise last if last else CallError("沒有可用的伺服器")


def out_dir(home: Path | None = None) -> Path:
    d = (home or claude_home()) / "state" / "websearch"
    d.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - KEEP_DAYS * 86400
    for p in d.glob("*.*"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass
    return d


ITEM_CHARS = 800  # 自己定的：每筆最多印 800 字，讓每一筆都看得到（0.36.0 從 1,500 降：印出的字會整段寫進對話快取，實測查證題的用量 60～75% 是寫快取）
DEFAULT_MAX = {"search": 10000, "fetch": 8000, "call": 8000}  # 0.30.1：原本一律 6,000，parallel 搜尋 2.7 萬字只看得到前一兩筆；0.36.0 搜尋 20000→10000（每筆已限 800 字，10 筆仍印得完）


def compact_search(text: str, item_chars: int = ITEM_CHARS) -> str | None:
    """把 parallel／tavily／firecrawl 的 JSON 搜尋結果整理成「每筆：標題、網址、摘錄」；不是這種格式回 None（照原文印）。"""
    try:
        d = json.loads(text)
    except ValueError:
        return None
    items = d.get("results") if isinstance(d, dict) else None
    if items is None and isinstance(d, dict) and isinstance(d.get("data"), dict):
        items = d["data"].get("web")
    if not isinstance(items, list) or not items:
        return None
    out = []
    if isinstance(d, dict) and d.get("answer"):
        out.append(f"〔服務給的摘要答案〕{d['answer']}")
    for i, it in enumerate(items, 1):
        if not isinstance(it, dict):
            continue
        body = it.get("excerpts") or it.get("content") or it.get("description") or it.get("snippet") or ""
        if isinstance(body, list):
            body = "\n".join(str(x) for x in body)
        body = str(body).strip()
        cut = "" if len(body) <= item_chars else f"…〔這筆共 {len(body):,} 字，其餘在存檔裡，可用 --grep 找〕"
        date = f"（{it['publish_date']}）" if it.get("publish_date") else ""
        out.append(f"{i}. {it.get('title') or '（無標題）'}{date}\n   {it.get('url', '')}\n   {body[:item_chars]}{cut}")
    return "\n\n".join(out)


BODY_KEYS = ("markdown", "raw_content", "full_content", "content", "excerpts", "text")


def readable(text: str) -> str:
    """抓頁結果常是 JSON（firecrawl：{"markdown": "…"}；tavily_extract：results[].raw_content；parallel：results[].excerpts），
    整頁擠在一個跳脫過的字串裡＝只有一行，--grep 與段落標題都失效。把正文欄位取出來還原成有換行的文字；不是 JSON 或取不到就原樣回傳。"""
    try:
        d = json.loads(text)
    except ValueError:
        return text
    docs = []

    def take(obj):
        if isinstance(obj, dict):
            body = next((obj[k] for k in BODY_KEYS if obj.get(k)), None)
            if body is not None:
                if isinstance(body, list):
                    body = "\n\n".join(str(x) for x in body)
                head = " ".join(str(obj[k]) for k in ("title", "url") if obj.get(k))
                docs.append((f"# 〔{head}〕\n\n" if head else "") + str(body))
                return
            for v in obj.values():
                take(v)
        elif isinstance(obj, list):
            for v in obj:
                take(v)
    take(d)
    return "\n\n---\n\n".join(docs) if docs else text


def grep_lines(text: str, pattern: str, context: int = 2, limit: int = 40) -> list[str]:
    """在完整結果裡找 pattern（不分大小寫；多個詞用 | 分隔＝任一），印出前後 context 行。"""
    terms = [t for t in pattern.split("|") if t.strip()]
    rx = re.compile("|".join(re.escape(t.strip()) for t in terms), re.I)
    lines = text.splitlines()
    out, last = [], -1
    for i, ln in enumerate(lines):
        if rx.search(ln):
            lo, hi = max(0, i - context, last + 1), min(len(lines), i + context + 1)
            if out and lo > last + 1:
                out.append("…")
            out.extend(f"{n + 1}: {lines[n][:500]}" for n in range(lo, hi))
            last = hi - 1
            if sum(1 for x in out if x != "…") >= limit * (2 * context + 1):
                out.append(f"…〔超過 {limit} 處，只列前面；改用更精確的詞〕")
                break
    return out


def outline_after(text: str, pos: int, limit: int = 30) -> list[str]:
    """截斷處之後的段落標題（Markdown # 開頭），讓 Claude 知道沒印出的部分在講什麼。"""
    heads = [re.sub(r"\s*\[¶\]\([^)]*\)|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", ln.strip())[:80]
             for ln in text[pos:].splitlines() if re.match(r"\s{0,3}#{1,6}\s", ln)]
    return heads[:limit] + ([f"…另有 {len(heads) - limit} 個標題"] if len(heads) > limit else [])


def save_and_print(kind: str, name: str, text: str, max_chars: int | None = None, home: Path | None = None, emit=print,
                   grep: str | None = None) -> Path:
    path = out_dir(home) / f"{time.strftime('%Y%m%d-%H%M%S')}-{kind}-{name}.md"
    shown = compact_search(text) if kind == "search" else None
    if shown is None:
        plain = readable(text)
        if plain is not text:  # 取出了正文：存檔與 grep 都用正文，原始 JSON 另存一份
            path.with_suffix(".raw.json").write_text(text, encoding="utf-8")
            text = plain
    path.write_text(text, encoding="utf-8")
    max_chars = max_chars or DEFAULT_MAX.get(kind, 8000)
    emit(f"〔來源伺服器：{name}｜全文 {len(text):,} 字已存：{path}〕")
    if grep:
        hits = grep_lines(text, grep)
        emit(f"〔--grep「{grep}」：{'找到以下段落（行號是存檔裡的行號）' if hits else '全文沒有找到'}〕")
        for h in hits:
            emit(h)
        return path
    body = shown if shown is not None else text
    if len(body) <= max_chars:
        emit(body)
        return path
    emit(body[:max_chars])
    heads = outline_after(body, max_chars)
    emit(f"…〔只印前 {max_chars:,} 字（共 {len(body):,} 字）。沒印出的部分"
         + ("有這些段落：" + "；".join(heads) if heads else "沒有段落標題")
         + "。要找的事實不在上面時，用 `--grep 關鍵字` 重跑或 Read 存檔（可帶 offset），確認全文都沒有才可寫〔未能確認〕〕")
    return path


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description="用到才呼叫的搜尋／抓頁（MCP over HTTP）")
    ap.add_argument("cmd", choices=["servers", "tools", "search", "fetch", "call"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--via", help="只用這一家（例如 exa；exa-key／exa-key2 ＝從那把金鑰開始）")
    ap.add_argument("--n", type=int, default=5, help="search：結果數")
    ap.add_argument("--objective", help="fetch：要在頁面裡找什麼（parallel 會依此摘錄）")
    ap.add_argument("--max", type=int, help="最多印出幾個字（預設 search 10000、其他 8000；完整結果一律存檔）")
    ap.add_argument("--grep", help="只印全文中含這些詞的段落（不分大小寫；多個詞用 | 分隔）")
    a = ap.parse_args(argv)
    reg = load_registry()
    if not reg:
        print(f"找不到伺服器清單 {registry_path()}：先跑 `install.py web`（或 update）啟用聯網來源")
        return 2
    if a.cmd == "servers":
        for n, s in sorted(reg.items()):
            print(f"{n}{'（金鑰版）' if n != base_of(n) else ''}")
        return 0
    try:
        if a.cmd == "tools":
            if not a.args or a.args[0] not in reg:
                print("用法：tools <伺服器>；可用：" + "、".join(sorted(reg)))
                return 2
            if reg[a.args[0]].get("kind") == "reader":
                print(f"- {READER_TOOL}(url*:string)\n  讀一個網頁、回 Markdown；平常用 `fetch <網址> --via {a.args[0]}`\n（* ＝必填）")
                return 0
            r = rpc(reg[a.args[0]], "tools/list", {})
            for t in r.get("tools") or []:
                props = ((t.get("inputSchema") or {}).get("properties") or {})
                req = set((t.get("inputSchema") or {}).get("required") or [])
                ps = ", ".join(f"{k}{'*' if k in req else ''}:{(v or {}).get('type', '?')}" for k, v in props.items())
                desc = re.sub(r"\s+", " ", t.get("description") or "")[:200]
                print(f"- {t['name']}({ps})\n  {desc}")
            print("（* ＝必填）")
            return 0
        if a.cmd == "call":
            if len(a.args) < 2 or a.args[0] not in reg:
                print("用法：call <伺服器> <工具> '<JSON 參數>'；可用：" + "、".join(sorted(reg)))
                return 2
            args = json.loads(a.args[2]) if len(a.args) > 2 else {}
            name, text = call_with_fallback(reg, a.args[0], a.args[1], args)
            save_and_print("call", name, text, a.max, grep=a.grep)
            return 0
        if not a.args:
            print(f"用法：{a.cmd} <{'查詢字' if a.cmd == 'search' else '網址'}>")
            return 2
        q = " ".join(a.args)
        order = SEARCH_ORDER if a.cmd == "search" else FETCH_ORDER
        if a.via:  # 指定一家：「exa」＝免金鑰、限流時換 exa-key、exa-key2…；「exa-key2」＝從第 2 把金鑰開始往後
            base = base_of(a.via)
            if base not in order or a.via not in reg:
                print(f"--via 只能是 {'、'.join(order)}（或加 -key、-key2…）而且要已啟用；目前可用：{'、'.join(sorted(reg))}")
                return 2
            order = [base]
            vs = variants(reg, base)
            keep = set(vs[vs.index(a.via):])
            reg = {k: v for k, v in reg.items() if k in keep}
        build = (lambda s: search_args(s, q, a.n)) if a.cmd == "search" else (lambda s: fetch_args(s, q, a.objective))
        name, text = run_chain(reg, order, build)
        save_and_print(a.cmd, name, text, a.max, grep=a.grep)
        return 0
    except (CallError, LimitError) as e:
        print(f"❌ {e}")
        return 3
    except ValueError as e:
        print(f"❌ 參數不是合法 JSON：{e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
