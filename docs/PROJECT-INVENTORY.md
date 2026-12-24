# 專案盤點（project-scan.py 產生，2026-12-24T01:40:00）

原始碼 22、測試 38、腳本 31、設定 19、文件 48、資源 0、其他 1；語言：.py 60；依賴邊 84。

## 入口與啟動方式
- evals/fact_eval.py（有 __main__ 守衛）
- hooks/usage_guard.py（有 __main__ 守衛）
- installer/build_exe.py（有 __main__ 守衛）
- installer/gui.py（有 __main__ 守衛）
- installer/install.py（有 __main__ 守衛）
- installer/selfupdate_exe.py（有 __main__ 守衛）
- tools/agent-audit.py（有 __main__ 守衛）
- tools/answer-check.py（有 __main__ 守衛）
- tools/bridge.py（有 __main__ 守衛）
- tools/cleanup.py（有 __main__ 守衛）
- tools/depgraph.py（有 __main__ 守衛）
- tools/doctrans.py（有 __main__ 守衛）
- tools/gate.py（有 __main__ 守衛）
- tools/gemini_pool.py（有 __main__ 守衛）
- tools/imgkit.py（有 __main__ 守衛）
- tools/keypool.py（有 __main__ 守衛）
- tools/model_quality.py（有 __main__ 守衛）
- tools/moduleInventory.py（有 __main__ 守衛）
- tools/procs.py（有 __main__ 守衛）
- tools/progress-diff.py（有 __main__ 守衛）

## 最大的檔（行數）
- hooks/usage_guard.py：2992 行
- installer/gui.py：1631 行
- installer/cds/gui_model.py：1590 行
- tools/video.py：1373 行
- tools/gate.py：1061 行
- installer/cds/commands.py：914 行
- tools/imgkit.py：865 行
- tools/project-scan.py：677 行
- tools/screen.py：641 行
- tools/doctrans_lib/figures.py：589 行

## 循環依賴
- 無

## 被引用最多的模組（改到要走 cds-blast-radius）
- installer/cds/paths.py：被 11 個檔引用
- installer/cds/fsio.py：被 7 個檔引用
- installer/cds/checks.py：被 6 個檔引用
- installer/cds/__init__.py：被 5 個檔引用
- tools/keypool.py：被 5 個檔引用
- tools/doctrans_lib/common.py：被 5 個檔引用
- installer/cds/web.py：被 4 個檔引用
- tests/test_installer.py：被 4 個檔引用
- installer/cds/commands.py：被 3 個檔引用
- installer/cds/selftest.py：被 3 個檔引用

## 問題清單（門檻：單檔 > 800 行、循環依賴、≥10 個原始碼檔卻沒有測試）
- big-file：hooks/usage_guard.py — 2992 行 > 800
- big-file：installer/gui.py — 1631 行 > 800
- big-file：installer/cds/gui_model.py — 1590 行 > 800
- big-file：tools/video.py — 1373 行 > 800（腳本）
- big-file：tools/gate.py — 1061 行 > 800（腳本）
- big-file：installer/cds/commands.py — 914 行 > 800
- big-file：tools/imgkit.py — 865 行 > 800（腳本）

## 已知例外（.claude/dispatch-config.json projectAutomation.bigFileExceptions，不算問題）
- 無

## 無法讀取的檔
- 無

## 設定檔
- .gitattributes
- .github/workflows/auto-tag.yml
- .github/workflows/release.yml
- .github/workflows/tests.yml
- .gitignore
- config/coding-eval.json
- config/compat.json
- config/devtools.json
- config/dispatch-config.json
- config/selftest.json
- config/skill-overrides.json
- config/video.json
- config/web-sources.json
- evals/fact-questions.json
- evals/results/0393-full.json
- evals/results/0400-excerpt.json
- tools/bridge-plugin/.claude-plugin/marketplace.json
- tools/bridge-plugin/bridge/.claude-plugin/plugin.json
- tools/bridge-plugin/bridge/.mcp.json

每個檔的雜湊在 `.claude/project-scan.json`；`python project-scan.py <root> --check` 列出自上次盤點後改過的檔。
