"""claude-dev-system 安裝器核心模組（只用 Python 標準庫，需 Python ≥ 3.10）。"""
MARK = "claude-dev-system"
HOOK_MARK = "# claude-dev-system"
SKILL_MARKER_FILE = ".claude-dev-system"
MANIFEST_SCHEMA = 4  # 2：新增 web（聯網來源）紀錄；3：新增 video（影片來源）紀錄；4：settings 新增 skillOverridesAdded（0.38.0）
