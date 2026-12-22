# claude-dev-system（給在這個 repo 目錄裡工作的 Claude Code 看）

這個 repo 是「可跨裝置安裝的 Claude Code 全域優化系統」。使用者在新裝置 clone 後，通常會直接說「幫我安裝這套系統」。

## 使用者要安裝或更新時

1. **先讀 `README.md` 的「新裝置安裝流程（給在新裝置上執行安裝的 Claude Code 看）」**，照它的 1–12 步做（第 2 步可改用設定視窗 `install.py gui`）。
2. 流程裡每一個標「**問：**」的項目（聯網來源、哪些金鑰、firecrawl、影片來源與 faster-whisper、開發工具（markitdown＋LSP 外掛）、Claude in Chrome、PowerShell 7、用量門檻）**都要停下來問使用者**（這裡原列「系統碼頁、訂閱方案」：系統碼頁在 README 第 10 步是「告知、不代做」不是問；0.7.0 起沒有訂閱方案概念，第 11 步問的是用量門檻），一次問一組即可，不可自行決定或全部跳過；使用者沒提到的就當「不要」，但要讓他看到清單。
3. 金鑰由使用者**自己在終端機**輸入 `install.py web --key 名稱=值`；不要請他貼在對話裡，也不要把金鑰值印出來。
4. 每步完成跑 `python installer/install.py verify`（Windows `py -3`），全 ✅ 才算完成；正在跑的對話會即時套用，不用請使用者重開（2026-12-23 實測）。
5. 已裝過舊版的機器：`git pull` → `update --with-web --with-video --with-devtools`（依他原本啟用的）→ `verify`。

## 改這個 repo 時

- 規則在 `rules/`（`core.md` 會合併進使用者的全域 CLAUDE.md，要短；細則放 `web-sources.md` 等）；安裝器在 `installer/`（只用標準庫）；工具在 `tools/`。
- 改完：`python -m unittest discover -s tests`、更新 `config/VERSION` 與 `CHANGELOG.md`（每條寫觸發的使用者原話或測試）、本機 `update` 後 `verify`，再 commit／push。
- **每次改 `config/VERSION` 都要更新 `docs/whats-new.md`**（設定視窗「功能總覽」按鈕顯示的「版本／類型／內容」表）：在表格最上面加一列白話摘要（相近的小版可合併成一列「0.48.0～0.48.1」），並把標題的版本改成新版；`tests/test_gui_model.py` 的 `WhatsNew` 會擋。（2026-12-08 使用者：「可以把每一版改了甚麼都加在視窗上，用成點開一個按鈕後顯示出來嗎?」「更正，不用每一版，用長像你剛剛那樣整理的那種內容就好」「一樣版本、類型、內容就好」。）
- **每次改 `config/VERSION` 都要發 Release**：push main 後立刻 `git tag v<版本>` 並 push tag，等 GitHub Actions 建好 exe 與 `.sha256` 再回報（`gh release view v<版本>` 確認兩個附件都在）。不可因為「只改規則、沒改視窗」就省略：exe 會比對內建版本與已安裝版本，沒有對應 Release 會一直顯示「來源比已安裝舊」或「exe 還沒建好」。（2026-11-03 使用者：「之後也都要記得，這次就有這個問題」——0.12.0 只推程式碼漏發 Release。）manifest 結構有變要 +1 `MANIFEST_SCHEMA` 並加遷移。0.62.0 起 main 的 `config/VERSION` 改變時 `.github/workflows/auto-tag.yml` 會自動打 tag 並觸發建 exe（雲端推不了 tag 也能發版）；電腦照舊推 tag 也可，仍要用 `gh release view` 確認兩個附件。雲端安裝與開關見 `docs/cloud.md`。
- **多場對話會同時改這個 repo**（Stock-web、AI-Search&Fetch 等專案的對話也會來改）：動手前先 `git pull`；目前 `config/VERSION` 已經打過 tag（`git tag -l v<版本>` 有結果）就一定要往上加，不可沿用。`tests/test_release_hygiene.py` 會在「已發布版本之後又有改到發布內容的 commit」時失敗。（2026-11-04：18:27 發 v0.14.2，18:32 另一場又以 0.14.2 提交 project-scan 修正，不在任何 Release，其他裝置拿不到。）
- 金鑰、`local.json`、`~/.claude.json` 永遠不進 repo。

## 新電腦接手

- **新電腦接手**：Claude 的本機記憶不跨電腦（官方：auto memory 是 machine-local，https://code.claude.com/docs/en/memory）。2026-11-28 把這個專案的記憶匯出到 `docs/claude-memory.md`；新電腦上沒有對應記憶時，開工先讀它（內容與 CLAUDE.md 衝突時以 CLAUDE.md 為準）。
