"""安裝紀錄（manifest）與舊版設定遷移。

為什麼不把版本寫進 settings.json：Claude Code 會驗證 settings.json 的結構，加入非官方鍵有被警告或日後被拒的風險，
所以本工具的狀態一律記在 <CLAUDE_HOME>/claude-dev-system/manifest.json，settings.json 只放帶標記的 hook 條目。
"""
from __future__ import annotations

from pathlib import Path

from . import MANIFEST_SCHEMA
from .fsio import read_json, write_json


def empty() -> dict:
    return {
        "schemaVersion": MANIFEST_SCHEMA,
        "version": None,
        "files": {},            # 相對 CLAUDE_HOME 的路徑 -> sha256（本工具寫入的每個檔）
        "userEditable": [],     # 使用者可改的檔：update／uninstall 偵測到改動時保留
        "skills": [],
        "claudeMd": {"blockSha256": None, "sep": "", "createdFile": False},
        "settings": {"hooksAdded": [], "hooksSkippedExisting": [], "createdKeys": [], "createdFile": False,
                     "skillOverridesAdded": {}},  # 0.38.0：本工具寫進 settings.json skillOverrides 的 {名稱: 值}
        "web": {"enabled": False, "mcpAdded": [], "envCreatedKeys": [], "skipped": []},  # 聯網來源（選用）
        "video": {"enabled": False, "packages": [], "python": None},  # 影片來源（選用；0.5.0）
        # 開發工具（選用；0.41.0：markitdown＋LSP 外掛）。純新增鍵，缺了由 _fill_defaults 補；刻意不升 MANIFEST_SCHEMA（理由同 installerCode）
        "devtools": {"enabled": False, "packages": [], "plugins": [], "python": None},
        "backups": [],
        # 0.39.3：執行 apply 的安裝程式碼指紋（paths.installer_fingerprint）。舊安裝器不認得這個鍵、寫 manifest 時不會留它，
        # 所以「缺或與來源不同」＝這次是別的（較舊的）程式套用的，見 commands.stale_apply。純新增鍵、缺了由 _fill_defaults 補 None，
        # 刻意不升 MANIFEST_SCHEMA：升了 0.39.1／0.39.2 的 exe 讀 manifest 會 RuntimeError（migrate 拒絕較新的 schema）。
        "installerCode": None,
    }


def _m0_to_1(m: dict) -> dict:
    """遷移骨架範例：schemaVersion 0（或缺）→ 1，補齊新欄位、保留舊值。"""
    base = empty()
    for k, v in m.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k].update(v)
        else:
            base[k] = v
    base["schemaVersion"] = 1
    return base


def _m1_to_2(m: dict) -> dict:
    """1 → 2：補 web 紀錄（0.3.0 聯網來源）；舊安裝視為未啟用。"""
    m.setdefault("web", empty()["web"])
    m["schemaVersion"] = 2
    return m


def _m2_to_3(m: dict) -> dict:
    """2 → 3：補 video 紀錄（0.5.0 影片來源）；舊安裝視為未啟用。"""
    m.setdefault("video", empty()["video"])
    m["schemaVersion"] = 3
    return m


def _m3_to_4(m: dict) -> dict:
    """3 → 4：settings 補 skillOverridesAdded（0.38.0）；舊安裝沒加過任何項目。"""
    st = m.setdefault("settings", empty()["settings"])
    if isinstance(st, dict):
        st.setdefault("skillOverridesAdded", {})
    m["schemaVersion"] = 4
    return m


MIGRATIONS = {0: _m0_to_1, 1: _m1_to_2, 2: _m2_to_3, 3: _m3_to_4}  # 新增 schema 版本時在這裡加 {舊版: 函式}，並寫進 CHANGELOG


def migrate(m: dict) -> dict:
    v = int(m.get("schemaVersion") or 0)
    if v > MANIFEST_SCHEMA:
        raise RuntimeError(f"manifest schemaVersion {v} 比本安裝器支援的 {MANIFEST_SCHEMA} 新，請先更新 claude-dev-system repo")
    while v < MANIFEST_SCHEMA:
        m = MIGRATIONS[v](m)
        v = int(m["schemaVersion"])
    return _fill_defaults(m)


def _fill_defaults(m: dict) -> dict:
    """IN-12：手改或寫一半的 manifest 缺鍵（例如沒有 files）時補上預設值，巢狀物件缺的鍵也補；型別不對的容器換成預設。
    原本只有 v0 遷移會補欄位，缺 files 時 update／verify 直接 KeyError 噴 traceback。既有的值一律不動。"""
    for k, dv in empty().items():
        cur = m.get(k)
        if isinstance(dv, dict):
            if not isinstance(cur, dict):
                m[k] = dv
            else:
                for kk, vv in dv.items():
                    cur.setdefault(kk, vv)
        elif isinstance(dv, list):
            if not isinstance(cur, list):
                m[k] = dv
        else:
            m.setdefault(k, dv)
    return m


def load(p: Path) -> dict | None:
    if not p.exists():
        return None
    return migrate(read_json(p))


def save(p: Path, m: dict) -> None:
    write_json(p, m)
