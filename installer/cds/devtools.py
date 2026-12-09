"""開發工具（選用，0.41.0）：markitdown（本機把 PDF／Word／Excel／PPT 轉 Markdown）＋官方 LSP 外掛（改檔後立刻看到型別錯誤、依符號找定義）。

依 config/devtools.json。為什麼這樣接：
- markitdown 用 CLI（`py -3 -m markitdown 檔案`）不註冊成 MCP：MCP 要常駐程序，CLI 用到才跑、零固定 token。
- LSP 外掛是 Claude Code 官方做法（code.claude.com/docs/en/plugins/code-intelligence）；`claude plugin details` 實測
  Always-on ~0 tok（語言伺服器在 context 外執行）。語言伺服器用 npm 裝（npm 的全域 bin 在 PATH，pip 版的 Scripts 常不在）。
- 狀態記在 manifest 的 devtools；`--off` 只取消登記、不解除安裝（可能被別處使用），與影片來源一致。
"""
from __future__ import annotations

import importlib
import json
import shutil
import subprocess
import sys

from .fsio import read_json
from .paths import Layout
from .video import default_pip

CONFIG_REL = "config/devtools.json"
OK, BAD, WARN = "✅", "❌", "⚠️"


def empty_record() -> dict:
    return {"enabled": False, "packages": [], "plugins": [], "python": None}


def config(lay: Layout) -> dict:
    return read_json(lay.payload / CONFIG_REL)


def default_cmd(args: list[str], timeout: int = 600) -> tuple[int, str]:
    """執行外部指令（claude、npm）；找不到回 127。"""
    exe = shutil.which(args[0])
    if not exe:
        return 127, f"找不到 {args[0]} 指令"
    try:
        r = subprocess.run([exe, *args[1:]], capture_output=True, timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return 1, str(e)
    return r.returncode, ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()


def default_importer(mod: str) -> str | None:
    try:
        m = importlib.import_module(mod)
    except Exception:  # noqa: BLE001
        return None
    return str(getattr(m, "__version__", "") or "")


def _last_json(out: str) -> dict:
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {}


def ensure_marketplace(cfg: dict, cmd=default_cmd, log: list | None = None) -> bool:
    mk = cfg.get("marketplace") or {}
    name, source = mk.get("name"), mk.get("source")
    if not name:
        return True
    code, out = cmd(["claude", "plugin", "marketplace", "list", "--json"])
    try:
        have = {x.get("name") for x in json.loads(out)} if code == 0 else set()
    except ValueError:
        have = set()
    if name in have:
        return True
    code, out = cmd(["claude", "plugin", "marketplace", "add", source])
    if code != 0 or "Successfully" not in out and "already" not in out.lower():
        (log if log is not None else []).append(f"{BAD} 官方外掛市集註冊失敗（claude plugin marketplace add {source}）：{out[-300:]}")
        return False
    return True


def installed_plugins(cmd=default_cmd) -> set[str]:
    code, out = cmd(["claude", "plugin", "list", "--json"])
    try:
        return {x.get("id") for x in json.loads(out) if x.get("enabled", True)} if code == 0 else set()
    except ValueError:
        return set()


def sync(lay: Layout, python: str, enable: bool, pip=default_pip, cmd=default_cmd, which=shutil.which,
         log: list | None = None) -> dict:
    """enable → pip 裝 packages、補語言伺服器、裝 LSP 外掛；回傳要寫進 manifest 的紀錄。"""
    log = log if log is not None else []
    if not enable:
        return empty_record()
    cfg = config(lay)
    rec = {"enabled": True, "packages": [], "plugins": [], "python": python}
    pk = list(cfg.get("packages") or [])
    if pk:
        code, out = pip(python, pk)
        if code != 0:
            log.append(f"{BAD} 開發工具套件安裝失敗（{python} -m pip install {' '.join(pk)}）：{out[-400:]}")
        else:
            rec["packages"] = pk
            log.append(f"開發工具套件已安裝／更新：{', '.join(pk)}")
    lsp = list(cfg.get("lsp") or [])
    if not lsp:
        return rec
    if not which("claude"):
        log.append(f"{WARN} 找不到 claude 指令，LSP 外掛沒裝（裝好 Claude Code CLI 後重跑 `install.py devtools`）")
        return rec
    if not ensure_marketplace(cfg, cmd, log):
        return rec
    for item in lsp:
        plugin, binary, lang = item["plugin"], item["binary"], item.get("language", "")
        if not which(binary):
            if not which("npm"):
                log.append(f"{WARN} {lang} 語言伺服器 {binary} 不在 PATH，且沒有 npm：跳過 {plugin}（裝 Node.js 後重跑）")
                continue
            code, out = cmd(["npm", "install", "-g", *item.get("npm", [])])
            if code != 0:
                log.append(f"{BAD} npm install -g {' '.join(item.get('npm', []))} 失敗：{out[-300:]}")
                continue
            log.append(f"已用 npm 安裝 {lang} 語言伺服器：{' '.join(item.get('npm', []))}")
        code, out = cmd(["claude", "plugin", "install", plugin, "--scope", "user", "--json"])
        res = _last_json(out)
        if code == 0 and res.get("outcome") == "ok":
            rec["plugins"].append(plugin)
            log.append(f"LSP 外掛 {plugin}：{'已是最新' if 'already' in (res.get('message') or '') else '已安裝'}（新對話生效）")
        else:
            log.append(f"{BAD} LSP 外掛 {plugin} 安裝失敗：{(res.get('message') or out)[-300:]}")
    return rec


def verify_rows(lay: Layout, rec: dict, importer=default_importer, cmd=default_cmd, which=shutil.which) -> list[tuple[str, str]]:
    if not rec.get("enabled"):
        return [(OK, "開發工具：未啟用（選用；`install.py devtools` 或 `update --with-devtools` 可開：markitdown＋LSP 外掛）")]
    cfg = config(lay)
    rows: list[tuple[str, str]] = []
    imports = dict(cfg.get("imports") or {})
    imports.update((cfg.get("platformImports") or {}).get(sys.platform) or {})  # 0.53.0：pywin32 只在 Windows 檢查
    for mod, name in imports.items():
        v = importer(mod)
        rows.append((OK, f"開發工具 {name} {v}".rstrip()) if v is not None else (BAD, f"開發工具 {name} 未安裝（重跑 `install.py devtools`）"))
    have = installed_plugins(cmd) if which("claude") else set()
    for item in cfg.get("lsp") or []:
        plugin, binary = item["plugin"], item["binary"]
        if not which(binary):
            rows.append((WARN, f"LSP {item.get('language', '')}：語言伺服器 {binary} 不在 PATH（外掛裝了也不會動；`npm install -g {' '.join(item.get('npm', []))}`）"))
        elif plugin not in have:
            rows.append((BAD, f"LSP 外掛 {plugin} 未安裝或已停用（重跑 `install.py devtools`）"))
        else:
            rows.append((OK, f"LSP 外掛 {plugin}（{binary} 在 PATH）"))
    return rows
