#!/usr/bin/env python3
"""claude-dev-system 安裝器（只用 Python 標準庫，需 Python ≥ 3.10）。

用法：python installer/install.py [--claude-home 路徑] <check|install|verify|update|uninstall|status|web|video|devtools|gui|selftest> [選項]
  --claude-home     目標設定目錄（預設：環境變數 CLAUDE_CONFIG_DIR，否則 ~/.claude）；測試時指向暫存資料夾
  --python          hook 用的 Python 執行檔（預設：執行本安裝器的這個 Python）
  --force           install／update：覆蓋使用者改過的本工具檔案或區塊；uninstall：連使用者改過的也刪
  --restore-backup  uninstall 後用「第一次 install 前」那份備份還原 settings.json（備份裡若有本工具的 hook 會先清掉）；
                    安裝前沒有 settings.json、或那份備份已不在（0.27.0 前安裝且 update 超過 10 次）時不還原，保留已移除本工具條目的檔
  --no-claude       verify 時不呼叫 claude --version（測試用）
  --with-web        install／update：同時啟用聯網來源（免金鑰搜尋 MCP＋WebSearch 上限 env；細節 docs/web-sources.md）
  --with-video      install／update：同時啟用影片來源（pip 裝 yt-dlp 等，讓 tools/video.py 可用；細節 docs/video.md）
  --with-devtools   install／update：同時啟用開發工具（pip 裝 markitdown；npm 補語言伺服器並裝官方 LSP 外掛 pyright-lsp、typescript-lsp）
web 子命令（改本機偏好；偏好存 <CLAUDE_HOME>/claude-dev-system/config/local.json，不進 repo）：
  聯網來源已啟用時立即套用；未啟用時只帶 --key／--env／--key-mode／--usage-guard 只存偏好、不會順便啟用；
  不帶參數、或帶 --enable／--disable 才會啟用（--usage-guard 一律立即同步 settings.json 的 hook）
  --key 名稱=值     存金鑰（tavily、exa、cwa、youtube、gemini…）；同一名稱給多次＝存多把，依序輪替   --enable／--disable 名稱   開關某個 MCP
  --add-key 名稱=值  在這個名稱再加一把（不動原有的）   --del-key 名稱=序號  刪掉第幾把（從 1 算；--show 列把數）
  --env 鍵=值       覆寫 env 值                   --off  關閉聯網來源並移除   --show  只顯示不套用
  --key-mode 名稱=fallback|always|free   fallback（預設）：免金鑰版與 <名稱>-key 金鑰版並存、規則先用免金鑰；always：只用金鑰版；free：只用免金鑰版（金鑰留著不用，少一個伺服器省 token）
  --usage-alert on|off              只開關用量門檻提醒（hook 其他功能照常；環境變數 CDS_USAGE_ALERT=0 也能關）
  --usage-guard on|off              開關用量守門 hook（立即同步 settings.json；off：移除且之後 update 也不註冊；規則仍在；加 --show 時只存偏好）
video 子命令：不帶參數＝啟用（pip 安裝並登記）；--off 取消登記；--show 只檢查依賴與金鑰
devtools 子命令：不帶參數＝啟用（markitdown＋LSP 外掛，設定在 config/devtools.json）；--off 取消登記（不解除安裝）；--show 只檢查
gui 子命令：開設定視窗（同 `python installer/gui.py`）：所有開關、金鑰、門檻在視窗裡改，按套用才生效
selftest 子命令：用全新無頭 claude -p 重跑 config/selftest.json 的全部題目（題數以 --list 為準），比對實際呼叫的工具（--list 列題目、--only 題號 只跑幾題、
  --report-dir 路徑 存每題呼叫清單、--dry-run 只印指令不跑、--smoke 快測三題）；每題印 token 用量，並檢查回答有沒有來源與網址；每題約一場短對話的用量、全部約 20～40 分鐘，只手動跑
coding-eval 子命令：config/coding-eval.json 的寫程式題，在「裝了本系統」（with）與「沒裝」（without＝claude --safe-mode）各跑一次無頭 claude -p，
  跑完放隱藏測試判定，記錄 token、耗時、工具次數、有沒有自己跑測試（--list、--dry-run、--only 題號、--condition with|without|both、
  --report-dir 存 JSON、--work-dir 保留每場的工作目錄）；每場一次寫程式對話的用量，只手動跑；樣本小，只比成本與耗時
結束碼：0 成功／全部通過；1 check 或 verify 有 ❌，或 install／update／web／video／devtools／uninstall 做完但有項目失敗（輸出有 ❌）；
  2 用法或狀態錯誤（尚未安裝、已安裝、參數格式錯、settings.json／CLAUDE.md／local.json 讀不懂、另一個安裝程序正在執行）。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cds import commands  # noqa: E402
from cds.checks import env_report  # noqa: E402
from cds.paths import Layout, claude_home  # noqa: E402


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    if sys.version_info < (3, 10):
        print("需要 Python 3.10 以上")
        return 2
    ap = argparse.ArgumentParser(description="claude-dev-system 安裝器")
    ap.add_argument("--claude-home")
    ap.add_argument("cmd", choices=["check", "install", "verify", "update", "uninstall", "status", "web", "video", "devtools", "gui", "selftest", "coding-eval"])
    ap.add_argument("--python", default=Path(sys.executable).as_posix())
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--restore-backup", action="store_true")
    ap.add_argument("--no-claude", action="store_true")
    ap.add_argument("--with-web", action="store_true")
    ap.add_argument("--with-video", action="store_true")
    ap.add_argument("--with-devtools", action="store_true")
    ap.add_argument("--key", action="append", default=[], metavar="名稱=值")
    ap.add_argument("--add-key", action="append", default=[], metavar="名稱=值")
    ap.add_argument("--del-key", action="append", default=[], metavar="名稱=序號")
    ap.add_argument("--enable", action="append", default=[], metavar="MCP名稱")
    ap.add_argument("--disable", action="append", default=[], metavar="MCP名稱")
    ap.add_argument("--env", action="append", default=[], metavar="鍵=值")
    ap.add_argument("--key-mode", action="append", default=[], metavar="名稱=fallback|always|free")
    ap.add_argument("--usage-alert", choices=["on", "off"], help="web 子命令：只開關用量門檻提醒（local.json usageAlert；hook 其他功能照常，立即生效）")
    ap.add_argument("--usage-guard", choices=["on", "off"], help="web 子命令：開關用量守門 hook（立即同步 settings.json；off＝移除且 update 也不註冊）")
    ap.add_argument("--language", metavar="語言", help="web 子命令：設定 settings.json 的回覆語言（例如 繁體中文）；off＝移除本工具寫的值")
    ap.add_argument("--web-transport", choices=["script", "mcp"], help="web 子命令：聯網來源走 tools/websearch.py（script，預設）或註冊成 MCP")
    ap.add_argument("--off", action="store_true")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--list", action="store_true", help="selftest：只列題目")
    ap.add_argument("--only", action="append", default=[], metavar="題號", help="selftest：只跑這些題（可重複）")
    ap.add_argument("--report-dir", help="selftest：把每題的工具呼叫清單與回答存成 JSON 的資料夾")
    ap.add_argument("--dry-run", action="store_true", help="selftest：只印每題會執行的指令，不跑（零用量）")
    ap.add_argument("--smoke", action="store_true", help="selftest：只跑 selftest.json 的 smoke 三題（約 10 分鐘）")
    ap.add_argument("--condition", choices=["with", "without", "both"], default="both", help="coding-eval：跑哪個條件（without＝claude --safe-mode）")
    ap.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], help="coding-eval：覆蓋設定檔的努力程度（兩條件同一個值）")
    ap.add_argument("--work-dir", help="coding-eval：每場的工作目錄放這裡並保留（預設用暫存資料夾、跑完刪）")
    a = ap.parse_args(argv)
    lay = Layout(claude_home(a.claude_home))
    if a.cmd == "gui":
        import gui  # noqa: PLC0415
        return gui.main(["--claude-home", str(lay.home)])
    if a.cmd == "selftest":
        from cds import selftest  # noqa: PLC0415
        return selftest.run(only=a.only or None, list_only=a.list, report_dir=Path(a.report_dir) if a.report_dir else None, dry_run=a.dry_run, smoke=a.smoke)
    if a.cmd == "coding-eval":
        from cds import codingeval  # noqa: PLC0415
        return codingeval.run(only=a.only or None, list_only=a.list, dry_run=a.dry_run, condition=a.condition,
                              report_dir=Path(a.report_dir) if a.report_dir else None, work_dir=Path(a.work_dir) if a.work_dir else None,
                              effort=a.effort)
    if a.cmd == "check":
        rows = env_report(lay.home)
        for name, ok, msg in rows:
            mark = "✅" if ok else ("⚠️" if ok is None else "❌")
            print(f"{mark} {name}：{msg}")
        return 1 if any(ok is False for _, ok, _ in rows) else 0
    try:
        if a.cmd in ("install", "update"):
            code, log = commands.apply(lay, a.python, force=a.force, mode=a.cmd, with_web=True if a.with_web else None,
                                       with_video=True if a.with_video else None, with_devtools=True if a.with_devtools else None)
        elif a.cmd == "web" and a.usage_alert is not None:
            code, log = commands.set_usage_alert(lay, a.usage_alert)
        elif a.cmd == "web" and a.language is not None:
            code, log = commands.set_language(lay, a.language)
        elif a.cmd == "web":
            code, log = commands.web_config(lay, keys=a.key, add_keys=a.add_key, del_keys=a.del_key, enable=a.enable, disable=a.disable, env=a.env, off=a.off, show=a.show,
                                            key_mode=a.key_mode, usage_guard=a.usage_guard, transport=a.web_transport)
        elif a.cmd == "video":
            code, log = commands.video_config(lay, a.python, off=a.off, show=a.show)
        elif a.cmd == "devtools":
            code, log = commands.devtools_config(lay, a.python, off=a.off, show=a.show)
        elif a.cmd == "uninstall":
            code, log = commands.uninstall(lay, force=a.force, restore_backup=a.restore_backup)
        elif a.cmd == "verify":
            code, log = commands.verify(lay, check_claude=not a.no_claude)
        else:
            code, log = commands.status(lay)
    except ValueError as e:  # 例如 local.json 壞掉：印一行中文，不噴 traceback
        print(f"❌ {e}")
        return 2
    print("\n".join(log))
    return code


if __name__ == "__main__":
    sys.exit(main())
