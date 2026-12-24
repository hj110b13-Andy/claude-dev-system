# 問題清單（還開著的；2026-11-12 全方位健檢，2026-12-24 更新）

盤點工具與健檢找到的問題全部列在 `PROJECT-AUDIT-REPORT.md` 第 B 節（116 條，108 條已修）。這裡只留**還開著的**，每條寫：位置、證據、原因、影響、嚴重度、修法、預期改善、驗證方式、回復方式。

重整決定：**不做分階段重整**（2026-11-12；健檢文件要求「避免不必要的大規模重構」，四個大檔不拆）。記在 `.claude/project-scan.json` 的 `refactorDecision`，之後不再問。

| # | 位置 | 證據 | 原因 | 影響 | 嚴重度 | 修法 | 預期改善 | 驗證方式 | 回復方式 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `hooks/usage_guard.py`（3,203 行）、`installer/gui.py`（1,632）、`installer/cds/gui_model.py`（1,591）、`tools/video.py`（1,389）、`tools/gate.py`（1,262）、`tools/imgkit.py`（865） | `docs/PROJECT-INVENTORY.md`〈問題清單〉 | hook 與工具要能單檔獨立執行；視窗層與模型各一檔 | 閱讀與審查成本高 | 低（維護成本） | 之後改到某一塊時順手把那一塊抽成同資料夾的小模組，不做一次性大拆 | 單檔行數下降 | 全套測試、`project-scan.py --max-cycles 0` | `git revert` 那個 commit |
| 2 | `tools/procs.py` load_cfg、`tools/resgate.py` load_cfg、`hooks/usage_guard.py` `_section` | 稽核 TA-20：三份各自實作「全域設定＋專案覆蓋」，resgate 要 >0、另兩份 >=0 | 三支都是獨立腳本；hook 的測試靠改模組常數隔離，另兩支讀環境變數 | 要改讀法得改三處 | 低 | 先把 hook 的測試隔離方式改成環境變數，再抽共用函式 | 一個來源 | 三個模組既有測試 | `git revert` |
| 3 | `tests/test_gui_window.py` | 視窗測試只在 Linux 虛擬螢幕跑過（`gui.py` 覆蓋率 0% → 77%） | Windows 會一直跳視窗，預設略過；沒確認過 CI 的 Windows 能不能開 Tk | Windows 專屬的畫面問題（縮放、字型）仍靠人工發現 | 低（測試缺口） | 在電腦設 `CDS_WINDOW_TEST=1` 跑一次，過了再在 `tests.yml` 打開 | 視窗層在實際使用的平台有自動化驗證 | 測試在 Windows 通過 | 拿掉環境變數 |
| 4 | `tools/video.py`（覆蓋率 42% → 68%） | `tests/test_video_online.py` 的樣本是照官方格式寫的，不是真的回應 | 測試環境連不到 YouTube，也不用使用者的額度 | 外部服務改格式時測試抓不到 | 低（測試缺口） | 在電腦抓一次真的回應（VTT、`extract_info`、Data API），去掉個資後換成樣本 | 樣本等於真實格式 | 既有測試照樣通過 | 還原樣本 |
| 5 | `tools/cleanup.py` plan_temp | 稽核 TA-10 | 沒有可靠方法知道別場對話是否還開著 | 別場閒置超過 24 小時的對話暫存可能被列為可刪（要使用者同意才刪） | 低 | 待 Claude Code 提供可查的工作階段清單再做（2026-12-24 再查：`~/.claude/sessions/` 只有 `<pid>.<hash>.key`，沒有對話編號，還是對不起來） | — | — | — |
| 7 | macOS、一般 Linux 桌機 | `config/compat.json` | 沒有實機 | macOS 只有單元測試通過；Linux 只在雲端主機（Ubuntu 24.04）實際裝過並執行 hook | 低（目前沒在用） | 在實機照 `docs/cross-device.md` 走一遍並回報 | 平台標成已驗證 | `verify` 全 ✅、hook 實際觸發 | — |
