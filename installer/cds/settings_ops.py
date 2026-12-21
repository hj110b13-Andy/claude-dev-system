"""settings.json 操作：只新增／移除帶 HOOK_MARK 標記的 hook 條目，其他鍵一律不碰。"""
from __future__ import annotations

import copy

from . import HOOK_MARK

# (事件, matcher)；matcher None 表示該事件不需要 matcher（UserPromptSubmit）
# PostToolUse 只掛在「會推進工作」的工具：每次觸發都要啟動一個 Python 程序（2026-11-01 實測每次約 120 ms），
# Read／Grep／Glob 這類一場對話幾十上百次的工具不掛，用量檢查本來就有 5 分鐘 TTL，不會漏
# Stop（0.11.8）：查證守門——回覆結束時看最後一則回答，問答題含年份／數字卻沒「來源」段就 block 一次讓它補（stop_hook_active 時不再擋，不會無限迴圈）
# SessionStart（0.12.0）：壓縮／接續後重新注入開工檢查（Stock-web 一場對話開 19 天、壓縮 20 次，開工檢查只在第一天做過）
HOOK_SPECS = [("UserPromptSubmit", None), ("PostToolUse", "Bash|PowerShell|Agent|Task|Edit|Write|NotebookEdit|Workflow|Monitor|CronCreate|CronDelete"), ("Stop", None), ("SessionStart", None),
              ("SubagentStart", None),
              ("PreToolUse", "SubagentHandback|WebSearch|Edit|Write|NotebookEdit|Bash|PowerShell"),  # 0.33.0：WebSearch 起手時擋一次、改走 websearch.py
              ("MessageDisplay", None),  # 0.58.0：整則回答檢查過才顯示（tools/gate.py）
              ("SubagentStop", None)]  # 0.22.0：agent 交報告時核對語言、數字出處、web-quick、記憶、commit 分支，不合格退回一次  # 0.21.0：agent 開工時補語言、工作目錄與分支、記憶內文路徑、自我核對清單
HOOK_SCRIPT = "usage_guard.py"
# 0.28.0：Stop 要跑專案的驗證指令（verifyGate，預設最多 120 秒），共用的 15 秒不夠；其他事件仍用 add_hooks 的預設值。
HOOK_TIMEOUTS = {"Stop": 180, "MessageDisplay": 100}  # MessageDisplay：最多兩次模型呼叫，各 40 秒


def hook_command(python: str, script_path: str) -> str:
    return f'"{python}" "{script_path}" {HOOK_MARK}'


def _iter_hooks(settings: dict, event: str):
    for group in (settings.get("hooks") or {}).get(event) or []:
        for h in group.get("hooks") or []:
            yield group, h


def find_unmarked_equivalent(settings: dict, event: str) -> str | None:
    """使用者自己掛的同功能 hook（指令含 usage_guard.py 但沒有本工具標記）。"""
    for _, h in _iter_hooks(settings, event):
        cmd = str(h.get("command", ""))
        if HOOK_SCRIPT in cmd and HOOK_MARK not in cmd:
            return cmd
    return None


def has_marked(settings: dict, event: str) -> list[str]:
    return [str(h.get("command")) for _, h in _iter_hooks(settings, event) if HOOK_MARK in str(h.get("command", ""))]


def add_hooks(settings: dict, command: str, timeout: int = 15) -> tuple[dict, dict]:
    """回傳 (新 settings, 紀錄)。不修改傳入物件。已有同功能的使用者 hook 時不重複註冊。"""
    s = copy.deepcopy(settings)
    rec = {"hooksAdded": [], "hooksSkippedExisting": [], "createdKeys": []}
    for event, matcher in HOOK_SPECS:
        existing = find_unmarked_equivalent(s, event)
        if existing:
            rec["hooksSkippedExisting"].append({"event": event, "command": existing})
            continue
        if "hooks" not in s:
            s["hooks"] = {}
            rec["createdKeys"].append("hooks")
        if event not in s["hooks"]:
            s["hooks"][event] = []
            rec["createdKeys"].append(f"hooks.{event}")
        group = {"hooks": [{"type": "command", "command": command, "timeout": HOOK_TIMEOUTS.get(event, timeout)}]}
        if matcher is not None:
            group = {"matcher": matcher, **group}
        s["hooks"][event].append(group)
        rec["hooksAdded"].append({"event": event, "matcher": matcher, "command": command})
    return s, rec


def remove_marked(settings: dict, created_keys: list[str] | None = None) -> tuple[dict, list[str]]:
    """移除所有帶標記的 hook；因此變空的 group 移除；本工具建立的空事件／空 hooks 鍵也移除。"""
    s = copy.deepcopy(settings)
    created = set(created_keys or [])
    removed: list[str] = []
    hooks = s.get("hooks")
    if not isinstance(hooks, dict):
        return s, removed
    for event in list(hooks.keys()):
        groups = hooks.get(event)
        if not isinstance(groups, list):
            continue
        new_groups = []
        for g in groups:
            hs = g.get("hooks") or []
            keep = [h for h in hs if HOOK_MARK not in str(h.get("command", ""))]
            removed += [f"{event}: {h.get('command')}" for h in hs if HOOK_MARK in str(h.get("command", ""))]
            if len(keep) == len(hs):
                new_groups.append(g)
            elif keep:
                new_groups.append({**g, "hooks": keep})
        hooks[event] = new_groups
        if not new_groups and f"hooks.{event}" in created:
            del hooks[event]
    if not hooks and "hooks" in created:
        del s["hooks"]
    return s, removed


# 0.38.0：skillOverrides（官方鍵，https://code.claude.com/docs/en/settings-reference#skilloverrides）。清單唯一來源 config/skill-overrides.json。
SKILL_OVERRIDES_KEY = "skillOverrides"


def add_skill_overrides(settings: dict, wanted: dict) -> tuple[dict, dict]:
    """回傳 (新 settings, 本次加的 {名稱: 值})。只補還沒有的名稱：使用者自己設過的值（不論是什麼）都不覆蓋。不修改傳入物件。"""
    s = copy.deepcopy(settings)
    cur = s.get(SKILL_OVERRIDES_KEY)
    if cur is not None and not isinstance(cur, dict):
        return s, {}  # 型別不對：不碰使用者的檔
    cur = dict(cur or {})
    added = {k: v for k, v in (wanted or {}).items() if k not in cur}
    if added:
        cur.update(added)
        s[SKILL_OVERRIDES_KEY] = cur
    return s, added


def remove_skill_overrides(settings: dict, added: dict | None) -> tuple[dict, list[str]]:
    """只移除本工具加的、而且值沒被改過的名稱；因此變空就連 skillOverrides 鍵一起移除。回傳 (新 settings, 移除的名稱)。"""
    s = copy.deepcopy(settings)
    cur = s.get(SKILL_OVERRIDES_KEY)
    if not isinstance(cur, dict) or not added:
        return s, []
    removed = [k for k, v in added.items() if cur.get(k) == v]
    for k in removed:
        cur.pop(k)
    if cur:
        s[SKILL_OVERRIDES_KEY] = cur
    else:
        s.pop(SKILL_OVERRIDES_KEY, None)
    return s, removed
