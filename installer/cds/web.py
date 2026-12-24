"""聯網來源（選用）：依 config/web-sources.json 註冊免金鑰搜尋 MCP、寫入 WebSearch 上限環境變數。

為什麼用 `claude mcp add／remove` 而不直接改 ~/.claude.json：那是 Claude Code 的主狀態檔（含登入狀態、各專案紀錄），
交給官方 CLI 寫最安全；本模組只「讀」它來判斷名稱是否已存在與 verify。
本機偏好（金鑰、啟用／停用、env 覆寫）放 <CLAUDE_HOME>/claude-dev-system/config/local.json：不在 manifest 的 files 裡，
update／uninstall 都不會動它，也不會進 repo。
"""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
import urllib.parse
import subprocess
from pathlib import Path

from .fsio import read_json, write_json
from .paths import Layout, norm

SOURCES_REL = "config/web-sources.json"
LOCAL_REL = "config/local.json"
OK, BAD, WARN = "✅", "❌", "⚠️"


def empty_record() -> dict:
    return {"enabled": False, "mcpAdded": [], "envCreatedKeys": [], "skipped": []}


def sources(lay: Layout) -> dict:
    return read_json(lay.payload / SOURCES_REL)


def local_path(lay: Layout) -> Path:
    return lay.payload / LOCAL_REL


def load_local(lay: Layout) -> dict:
    base = {"keys": {}, "enable": [], "disable": [], "env": {}}
    p = local_path(lay)
    if p.exists():
        try:
            data = read_json(p)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"本機偏好檔 {p} 不是合法 JSON：{e}；請修好或刪除後重跑") from None
        if not isinstance(data, dict):
            raise ValueError(f"本機偏好檔 {p} 最外層必須是物件（{{...}}）")
        for k, v in data.items():
            if k in base and not isinstance(v, type(base[k])):
                continue  # 手改成 null 或錯的型別（例如 "enable": null）：當成空，不讓後面丟 TypeError
            base[k] = v
    return base


def save_local(lay: Layout, d: dict) -> None:
    p = local_path(lay)
    write_json(p, d)
    if os.name != "nt":  # 含金鑰：POSIX 上只給擁有者讀寫（Windows 的 os.chmod 只能改唯讀旗標，不做；失敗不擋）
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass


def user_config_path(lay: Layout) -> Path:
    """`claude mcp add --scope user` 寫入的檔：預設 ~/.claude.json；設 CLAUDE_CONFIG_DIR／--claude-home 時在該目錄下。"""
    if norm(lay.home) == norm(Path.home() / ".claude"):  # IN-05：比 resolve 後的路徑（junction／8.3 短檔名／--claude-home ~/.claude 都算同一個）
        return Path.home() / ".claude.json"
    return lay.home / ".claude.json"


def installed_servers(lay: Layout) -> dict:
    p = user_config_path(lay)
    if not p.exists():
        return {}
    try:
        return dict(read_json(p).get("mcpServers") or {})
    except Exception:  # noqa: BLE001
        return {}


KEY_MODES = ("fallback", "always", "free")  # fallback（預設）：免金鑰版＋金鑰版（<名稱>-key）同時註冊，規則先用免金鑰；always：只註冊金鑰版；free：只註冊免金鑰版（金鑰留著不用；少一個伺服器＝每次工具呼叫少讀一段說明，2026-11-01 實測 5 個 -key 共約 9,400 token）


def _entry(spec: dict, key: str | None = None) -> dict:
    url = spec["url"]
    headers = dict(spec.get("headers") or {})
    if key and spec.get("keyParam"):
        url += ("&" if "?" in url else "?") + f"{spec['keyParam']}={urllib.parse.quote(key, safe='')}"
        headers = dict(spec.get("keyedHeaders") if spec.get("keyedHeaders") is not None else headers)
    elif key and spec.get("keyHeader"):
        headers[spec["keyHeader"]] = spec.get("keyHeaderPrefix", "") + key
    return {"url": url, "headers": headers, **({"kind": spec["kind"]} if spec.get("kind") else {})}


def key_list(value) -> list[str]:
    """local.json keys[名稱] 的值 → 金鑰清單（0.48.0 起可存多把）：字串＝一把；清單＝多把依序使用；去空白、去空值、去重複。
    同一條規則在 tools/keypool.py key_list()（exe 不能 import tools/）；tests/test_keypool.py 比對兩邊一致。"""
    items = [value] if isinstance(value, str) else (value if isinstance(value, list) else [])
    out: list[str] = []
    for v in items:
        s = v.strip() if isinstance(v, str) else ""
        if s and s not in out:
            out.append(s)
    return out


def keys_of(local: dict, name: str) -> list[str]:
    return key_list((local.get("keys") or {}).get(name))


def store_keys(local: dict, name: str, values: list[str]) -> None:
    """寫回 keys[名稱]：一把存字串（與舊版、其他專案讀 local.json 的程式相容），多把存清單，零把刪掉。"""
    vals = key_list(values)
    ks = local.setdefault("keys", {})
    if not vals:
        ks.pop(name, None)
    else:
        ks[name] = vals[0] if len(vals) == 1 else vals


def key_summary(local: dict) -> str:
    """「gemini×2, tavily」：有設定的金鑰名稱與把數（不含值）。"""
    rows = []
    for k in sorted(local.get("keys") or {}):
        n = len(keys_of(local, k))
        if n:
            rows.append(f"{k}×{n}" if n > 1 else k)
    return ", ".join(rows) or "無"


def key_mode(local: dict, name: str) -> str:
    m = (local.get("keyMode") or {}).get(name)
    return m if m in KEY_MODES else "fallback"


def desired_servers(src: dict, local: dict) -> dict[str, dict]:
    """名稱 → {url, headers}；default 與 local 的 enable／disable 決定開關。
    有金鑰時依 keyMode：fallback（預設）＝免金鑰版 `<名稱>` 與金鑰版 `<名稱>-key` 都註冊，規則先用免金鑰、撞限流才用 -key；
    always＝只註冊金鑰版 `<名稱>`；free＝只註冊免金鑰版（金鑰保留在 local.json 但不用）。"""
    out: dict[str, dict] = {}
    for name, spec in (src.get("mcpServers") or {}).items():
        on = bool(spec.get("default"))
        if name in local.get("enable", []):
            on = True
        if name in local.get("disable", []):
            on = False
        if not on:
            continue
        key = (keys_of(local, spec.get("keyName") or name) or [None])[0]  # MCP 一個伺服器只能帶一把：用第一把；其餘由 websearch.py 輪替（desired_registry）
        keyable = bool(spec.get("keyParam") or spec.get("keyHeader"))
        mode = key_mode(local, name)
        if key and keyable and mode == "always":
            out[name] = _entry(spec, key)
        elif key and keyable and mode == "fallback":
            out[name] = _entry(spec)
            out[name + "-key"] = _entry(spec, key)
        else:  # 沒金鑰、不可帶金鑰、或 free
            out[name] = _entry(spec)
    return out


def desired_registry(src: dict, local: dict) -> dict[str, dict]:
    """tools/websearch.py 的伺服器清單：desired_servers()＋同一家的第 2、3…把金鑰（<名稱>-key2、-key3…）。
    0.48.0 使用者：「金鑰版也不能用再看看有沒有其他相同的但不同金鑰可用，直到都沒有才用其他替代金鑰」。
    MCP 不註冊這些（每多一個伺服器每次請求多讀一份工具說明），只給腳本輪替用。"""
    out = desired_servers(src, local)
    for name, spec in (src.get("mcpServers") or {}).items():
        if name not in out or not (spec.get("keyParam") or spec.get("keyHeader")) or key_mode(local, name) == "free":
            continue
        for i, k in enumerate(keys_of(local, spec.get("keyName") or name)[1:], start=2):
            out[f"{name}-key{i}"] = _entry(spec, k)
    return out


def desired_env(src: dict, local: dict) -> dict[str, str]:
    env = {k: str(v) for k, v in (src.get("env") or {}).items() if not k.startswith("_")}
    env.update({k: str(v) for k, v in (local.get("env") or {}).items()})
    return env


def mask(text: str, local: dict) -> str:
    """把金鑰值遮成 ***；URL 編碼後的形式也遮（金鑰會出現在 `claude mcp add` 的命令列與 ~/.claude.json，這是 Claude Code 的設計，本工具只能保證不印出來）。"""
    for v in [k for name in (local.get("keys") or {}) for k in keys_of(local, name)]:
        if v:
            text = text.replace(str(v), "***")
            q = urllib.parse.quote(str(v), safe="")
            if q != str(v):
                text = text.replace(q, "***")
    return text


def default_runner(args: list[str]) -> tuple[int, str]:
    exe = shutil.which("claude")
    if not exe:
        return 127, "找不到 claude 指令"
    try:
        r = subprocess.run([exe, "mcp", *args], capture_output=True, timeout=90)
    except Exception as e:  # noqa: BLE001
        return 1, str(e)
    return r.returncode, ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()


# 0.24.0：註冊時加 "alwaysLoad": false，讓這些伺服器的工具全部留在工具搜尋後面（要用時才載入定義）。
# 起因（2026-11-11 量 Stock-web 對話）：firecrawl 與 firecrawl-key 的 5 個工具被伺服器標成一開始就載入，兩份定義共 45 KB，
# 每一次請求都帶著；那場對話壓縮後起跳就約 10 萬 token，2 小時內壓縮 7 次。
# 依據：code.claude.com/docs/en/mcp〈Defer a server's tools〉「To keep all of a server's tools behind tool search, set
# "alwaysLoad": false in that server's entry … Requires Claude Code v2.1.287 or later」。
DEFER_MIN_VERSION = (2, 1, 287)


def defer_supported() -> bool:
    """這台的 Claude Code 版本夠不夠新（讀不到版本就當不支援，照舊註冊）。"""
    try:
        from . import checks
        raw = checks.run_version(["claude", "--version"])
        return bool(raw) and tuple(checks.parse_ver(raw)) >= DEFER_MIN_VERSION
    except Exception:  # noqa: BLE001
        return False


def _same(have: dict | None, want: dict, defer: bool = False) -> bool:
    if not (bool(have) and have.get("url") == want["url"] and dict(have.get("headers") or {}) == want["headers"]):
        return False
    return (have.get("alwaysLoad") is False) if defer else True


WEB_TRANSPORTS = ("script", "mcp")  # 0.30.0：script（預設）＝不註冊 MCP、只寫 websearch-servers.json 給 tools/websearch.py；mcp＝照舊註冊 MCP


def transport(local: dict) -> str:
    """聯網來源怎麼接：local.json 的 webTransport；沒設或不認得＝script。使用者 2026-11-25 選「全部 12 個都拿掉」。"""
    v = local.get("webTransport")
    return v if v in WEB_TRANSPORTS else "script"


def mcp_servers(src: dict, local: dict) -> dict[str, dict]:
    """要註冊成 MCP 的伺服器：transport＝mcp 才是 desired_servers()，script 時為空（伺服器清單由 desired_registry 寫給腳本）。
    標 `"kind"` 的（jina＝reader）不是 MCP，任何接法都只給腳本用，不可註冊。"""
    return {n: s for n, s in desired_servers(src, local).items() if not s.get("kind")} if transport(local) == "mcp" else {}


def registry_path(lay: Layout) -> Path:
    """tools/websearch.py 讀的伺服器清單（0.29.0）。含金鑰，跟 local.json 一樣只在本機、不進 repo。"""
    return lay.home / "claude-dev-system" / "config" / "websearch-servers.json"


def write_registry(lay: Layout, want: dict[str, dict]) -> None:
    """把 desired_registry() 的結果寫給 tools/websearch.py（唯一來源是 desired_servers／desired_registry，腳本不自己組網址與金鑰）。
    want 為空（聯網來源關閉）就刪檔。"""
    p = registry_path(lay)
    if not want:
        try:
            p.unlink()
        except FileNotFoundError:
            pass
        return
    write_json(p, {"_comment": "claude-dev-system 自動產生（install.py web／update）；tools/websearch.py 讀。含金鑰，勿分享、勿進 repo。",
                   "servers": {n: {"url": s["url"], "headers": dict(s.get("headers") or {}), **({"kind": s["kind"]} if s.get("kind") else {})} for n, s in sorted(want.items())}})


def sync_mcp(lay: Layout, old: dict, runner=default_runner, log: list | None = None, defer: bool | None = None) -> dict:
    """把 user scope 的 MCP 對齊 desired：只動本工具加過的名稱；使用者自己同名的略過；關掉的移除。
    defer＝註冊成工具延後載入（None：真的呼叫 claude 時依版本自動判斷；測試用的假 runner 預設不開）。"""
    log = log if log is not None else []
    if defer is None:
        defer = runner is default_runner and defer_supported()
    src, local = sources(lay), load_local(lay)
    write_registry(lay, desired_registry(src, local))
    want, have = mcp_servers(src, local), installed_servers(lay)
    mine = set(old.get("mcpAdded", []))
    rec = {"mcpAdded": [], "skipped": []}
    for name, spec in want.items():
        if name in have and name not in mine:
            rec["skipped"].append(name)
            log.append(f"{WARN} MCP {name} 已由使用者自行設定，略過不覆蓋（想交給本工具管理：先 `claude mcp remove -s user {name}` 再重跑）")
            continue
        if name in mine and _same(have.get(name), spec, defer):
            rec["mcpAdded"].append(name)
            continue
        if name in mine and name in have:  # 連線設定變了（例如新增金鑰、改成延後載入），重建
            code, out = runner(["remove", "--scope", "user", name])
            if code != 0:  # IN-03：舊設定移不掉就不接著 add（會撞 already exists）；名稱仍登記為本工具的，下次重跑接著重建
                rec["mcpAdded"].append(name)
                log.append(f"{BAD} MCP {name} 重建失敗（移除舊設定失敗，未重新註冊）：{mask(out, local)}")
                continue
        if defer:
            entry = {"type": "http", "url": spec["url"], "alwaysLoad": False}
            if spec["headers"]:
                entry["headers"] = dict(spec["headers"])
            args = ["add-json", "--scope", "user", name, json.dumps(entry, ensure_ascii=False)]
        else:
            args = ["add", "--scope", "user", "--transport", "http", name, spec["url"]]
            for k, v in spec["headers"].items():
                args += ["--header", f"{k}: {v}"]
        code, out = runner(args)
        if code != 0:
            log.append(f"{BAD} MCP {name} 註冊失敗：{mask(out, local)}")
            continue
        rec["mcpAdded"].append(name)
        log.append(f"MCP 註冊 {name} → {mask(spec['url'], local)}" + ("（含 header）" if spec["headers"] else "") + ("（工具延後載入）" if defer else ""))
    for name in sorted(mine - set(want)):
        if name in have:
            code, out = runner(["remove", "--scope", "user", name])
            log.append(f"MCP 移除 {name}" if code == 0 else f"{BAD} MCP {name} 移除失敗：{mask(out, local)}")
            if code != 0:  # IN-03：移不掉的仍登記為本工具的，否則重新啟用時會被當成使用者自己的而略過
                rec["mcpAdded"].append(name)
    rec["mcpAdded"].sort()
    return rec


def remove_mcp(lay: Layout, old: dict, runner=default_runner, log: list | None = None) -> list[str]:
    """移除本工具登記的 MCP；回傳移除失敗（仍在 user scope）的名稱，呼叫端要把它們留在紀錄裡，重跑才能接著移除。"""
    log = log if log is not None else []
    have = installed_servers(lay)
    try:
        local = load_local(lay)
    except ValueError:
        local = {}  # 只用來遮罩；偏好檔壞掉不該擋住移除
    write_registry(lay, {})
    failed: list[str] = []
    for name in old.get("mcpAdded", []):
        if name not in have:
            continue
        code, out = runner(["remove", "--scope", "user", name])
        log.append(f"MCP 移除 {name}" if code == 0 else f"{BAD} MCP {name} 移除失敗：{mask(out, local)}")
        if code != 0:
            failed.append(name)
    return failed


def apply_env(settings: dict, env: dict[str, str], old_created: list[str]) -> tuple[dict, list[str], list[str]]:
    """回傳 (新 settings, createdKeys, skipped)。使用者自己設過的鍵（不論值）不覆蓋、不登記；env 不是物件時整個略過。"""
    s = copy.deepcopy(settings)
    created, skipped = [], []
    old = set(old_created or [])
    if "env" in s and not isinstance(s.get("env"), dict):
        return s, [], ["env"]
    if "env" not in s:
        s["env"] = {}
        created.append("env")
    elif "env" in old:
        created.append("env")
    for k, v in env.items():
        if k in s["env"] and f"env.{k}" not in old:
            skipped.append(k)
            continue
        s["env"][k] = v
        created.append(f"env.{k}")
    for key in old:  # 本工具以前寫的、新版不再要的鍵：拿掉（0.10.9 撤回 CLAUDE_CODE_MAX_MCP_DESCRIPTION_LENGTH 時發現殘留）
        if key.startswith("env.") and key[4:] not in env and key[4:] in s["env"]:
            del s["env"][key[4:]]
    return s, created, skipped


def remove_env(settings: dict, created: list[str]) -> tuple[dict, list[str]]:
    s = copy.deepcopy(settings)
    removed: list[str] = []
    env = s.get("env")
    if not isinstance(env, dict):
        return s, removed
    for key in created or []:
        if key.startswith("env.") and key[4:] in env:
            del env[key[4:]]
            removed.append(key[4:])
    if not env and "env" in (created or []):
        del s["env"]
    return s, removed


def verify_rows(lay: Layout, rec: dict, settings: dict) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    if not rec.get("enabled"):
        rows.append((OK, "聯網來源：未啟用（選用；`install.py web` 可開）"))
        return rows
    src, local = sources(lay), load_local(lay)
    want, have = mcp_servers(src, local), installed_servers(lay)
    if transport(local) == "script":
        reg = (read_json(registry_path(lay)) or {}).get("servers") if registry_path(lay).exists() else None
        n = len(desired_registry(src, local))
        rows.append((OK, f"聯網來源走 tools/websearch.py（不註冊 MCP）：伺服器清單 {len(reg)} 個") if reg is not None and len(reg) == n
                    else (BAD, f"tools/websearch.py 的伺服器清單不存在或過期（應有 {n} 個；重跑 `install.py web`）"))
    for name in rec.get("mcpAdded", []):
        if name not in want:
            rows.append((WARN, f"MCP {name} 已在設定中關閉，但仍登記在紀錄（重跑 `install.py web` 會移除）"))
        elif _same(have.get(name), want[name]):
            rows.append((OK, f"MCP {name} 已註冊（user scope）"))
        else:
            rows.append((BAD, f"MCP {name} 不在 user scope 或連線設定不符（重跑 `install.py web`）"))
    for name in rec.get("skipped", []):
        rows.append((WARN, f"MCP {name} 沿用使用者自己的設定"))
    for name in want:
        if name not in rec.get("mcpAdded", []) and name not in rec.get("skipped", []):
            rows.append((BAD, f"MCP {name} 應啟用但未註冊"))
    env = (settings.get("env") or {}) if isinstance(settings.get("env"), dict) else {}
    for k, v in desired_env(src, local).items():
        if f"env.{k}" in rec.get("envCreatedKeys", []):
            rows.append((OK if str(env.get(k)) == v else BAD, f"env {k}={env.get(k)}（預期 {v}）"))
        elif k in env:
            rows.append((WARN, f"env {k}={env.get(k)} 為使用者自行設定，未覆蓋"))
        else:
            rows.append((BAD, f"env {k} 未寫入"))
    rows.append((OK, "本機金鑰：" + key_summary(local) + f"（{local_path(lay)}）"))
    return rows


def _kv_error(flag: str, fmt: str, kv: str) -> ValueError:
    """IN-07：格式錯的參數只顯示「=」前的名稱部分，值一律不印（等號旁多空格、名稱打錯、貼上夾帶換行時，原本會把金鑰整段印出來）。"""
    name, sep, _ = kv.strip().partition("=")
    shown = f"（名稱部分：{name.strip()!r}）" if sep else "（缺少「=」；為避免印出金鑰，不顯示輸入內容）"
    return ValueError(f"{flag} 格式應為 {fmt}{shown}；名稱與「=」之間不可有空格，值不可含換行")


def _split_kv(flag: str, kv: str) -> tuple[str, str]:
    m = re.fullmatch(r"([A-Za-z0-9_-]+)=(.*)", kv.strip())
    if not m:
        raise _kv_error(flag, "名稱=值", kv)
    return m.group(1), m.group(2).strip()


def set_key_arg(local: dict, kv: str) -> None:
    """單一 `--key 名稱=值`：把這個名稱換成只有這一把（值空白＝清除）。"""
    set_key_args(local, [kv])


def set_key_args(local: dict, kvs) -> None:
    """`--key` 可重複：同一名稱給幾次就存幾把，順序即使用順序（`--key gemini=A --key gemini=B`）；值全空＝清除這個名稱。
    一次呼叫內同名的全部值一起取代舊清單——視窗按套用時把每個名稱的完整清單這樣傳進來。"""
    groups: dict[str, list[str]] = {}
    for kv in kvs:
        n, v = _split_kv("--key", kv)
        groups.setdefault(n, []).append(v)
    for n, vals in groups.items():
        store_keys(local, n, vals)


def add_key_arg(local: dict, kv: str) -> None:
    """`--add-key 名稱=值`：在這個名稱的清單最後再加一把（已存在就不重複加）。"""
    n, v = _split_kv("--add-key", kv)
    if not v:
        raise ValueError("--add-key 的值不可空白")
    store_keys(local, n, keys_of(local, n) + [v])


def del_key_arg(local: dict, kv: str) -> None:
    """`--del-key 名稱=序號`：刪掉第幾把（從 1 算；`web --show` 會列每個名稱有幾把）。"""
    n, v = _split_kv("--del-key", kv)
    cur = keys_of(local, n)
    if not v.isdigit() or not 1 <= int(v) <= len(cur):
        raise ValueError(f"--del-key 格式應為 名稱=序號；{n} 目前有 {len(cur)} 把，序號要在 1～{len(cur)}" if cur else f"--del-key：{n} 沒有金鑰")
    del cur[int(v) - 1]
    store_keys(local, n, cur)


def set_key_mode_arg(local: dict, kv: str) -> None:
    m = re.fullmatch(r"([A-Za-z0-9_-]+)=(fallback|always|free)", kv.strip())
    if not m:
        raise _kv_error("--key-mode", "名稱=fallback|always|free", kv)
    local.setdefault("keyMode", {})[m.group(1)] = m.group(2)


def set_env_arg(local: dict, kv: str) -> None:
    m = re.fullmatch(r"([A-Z0-9_]+)=(.*)", kv.strip())
    if not m:
        raise _kv_error("--env", "大寫鍵=值", kv)
    local.setdefault("env", {})[m.group(1)] = m.group(2)
