#!/bin/bash
# claude-dev-system 雲端開機腳本（0.62.0；2026-12-22 Micro 試裝、雲端實測通過後併進 main）
# 用法：
#   bash cds-cloud-setup.sh install   開機腳本：第一次安裝（雲端環境 Setup script 貼這行的內容）
#   bash cds-cloud-setup.sh start     每場開工（SessionStart hook）：①有新版就更新 ②套用開關
#   bash cds-cloud-setup.sh apply     只套用開關
# 開關（雲端環境的環境變數；1＝開、0＝關，沒設＝開）：
#   CDS_ENABLED        總開關：0＝整套移除，1＝裝回
#   CDS_GATE           動手前確認＋回答檢查（gate.py on/off）
#   CDS_USAGE_ALERT    只關用量門檻提醒（0.60.0 起 hook 直接讀這個環境變數，不用 apply、不改檔；其他 hook 功能照常）
#   CDS_HOOKS          全部 hook 功能（用量守門、查證守門、專案自動化、兩道關卡的觸發都在同一支 hook；--usage-guard off 會整支關，2026-12-22 Micro 實測 8→0）
#   CDS_WEB            聯網搜尋（websearch 與搜尋 MCP）
#   CDS_VIDEO          影片工具
#   CDS_DEVTOOLS       開發工具（markitdown＋LSP）
#   CDS_TASKCHECK      背景任務巡檢（這 4 項與 CDS_USAGE_ALERT 由 hook 直接讀環境變數，不改檔）
#   CDS_SUBAGENT_BRIEF agent 開工補充說明
#   CDS_PROCCHECK      殘留程序提醒
#   CDS_PROJECT_AUTO   專案自動化（第一次進專案自動立規矩／盤點）
# 規則：每一步失敗都不讓腳本非 0 結束（官方：setup script 非 0 會讓對話開不起來）。

REPO="hj110b13-Andy/claude-dev-system"
SELF_URL="${CDS_SELF_URL:-https://raw.githubusercontent.com/$REPO/main/installer/cloud/cds-cloud-setup.sh}"
CH="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
SRC="${CDS_SRC:-$HOME/.cds-src}"
PY="${CDS_PY:-python3}"
LOG="$CH/cds-cloud.log"
mkdir -p "$CH"
# Ubuntu 24.04 的系統 Python 標成 externally-managed（PEP 668），不設這個 pip 會拒裝；雲端是用完即丟的 VM
export PIP_BREAK_SYSTEM_PACKAGES=1
export PATH="$HOME/.local/bin:$PATH"
[ -f "$LOG" ] && [ "$(wc -c <"$LOG")" -gt 500000 ] && tail -c 100000 "$LOG" >"$LOG.part" && mv "$LOG.part" "$LOG"  # 0.74.0：紀錄檔不無限長大
MODE="${1:-install}"
say() {  # 全部寫進紀錄檔；start 是 SessionStart hook，印出來的字會進對話（耗 token），只印更新與失敗（0.74.0）
  local l; l="[cds-cloud $(date -u +%H:%M:%S)] $*"
  echo "$l" >>"$LOG"
  case "$MODE:$*" in start:❌*|start:更新*|start:*沒裝上*|start:*結束碼\ [1-9]*) echo "$l";; start:*) ;; *) echo "$l";; esac
}

fetch_src() {  # 取公開 repo 到 $SRC：有 git 用 git，沒有就抓 tarball
  if command -v git >/dev/null 2>&1; then
    if [ -d "$SRC/.git" ]; then git -C "$SRC" pull -q --ff-only || return 1
    else rm -rf "$SRC"; git clone -q --depth 1 "https://github.com/$REPO.git" "$SRC" || return 1; fi
  else
    local t; t="$(mktemp -d)"
    curl -fsSL "https://codeload.github.com/$REPO/tar.gz/refs/heads/main" | tar xz -C "$t" || { rm -rf "$t"; return 1; }
    rm -rf "$SRC"; mv "$t"/*/ "$SRC"; rm -rf "$t"
  fi
}

inst() { "$PY" "$SRC/installer/install.py" --claude-home "$CH" "$@"; }
on() { [ "${!1:-1}" != "0" ]; }   # 變數沒設或不是 0 ＝開


need_ssh_keygen() {  # 用量中繼要 ssh-keygen 簽章（Duet 12/23 實測容器沒有它就讀不到用量）；install 與每次 start 都檢查
  if [ "$(id -u)" = 0 ] && ! command -v ssh-keygen >/dev/null 2>&1; then
    apt-get install -y -q openssh-client >>"$LOG" 2>&1 || { apt-get update -q >>"$LOG" 2>&1 && apt-get install -y -q openssh-client >>"$LOG" 2>&1; } || say "openssh-client 沒裝上"
  fi
}

do_install() {
  say "安裝開始（$CH）"
  fetch_src || { say "❌ 取不到 $REPO"; return 0; }
  # 規則與 skill 寫的是 Windows 的 `py -3 …`；雲端只有 python3 → 建 py 轉接（去掉 -3 之類的版本參數），規則不用改
  if [ "$(id -u)" = 0 ] && ! command -v py >/dev/null 2>&1; then
    printf '%s\n' '#!/bin/sh' '# claude-dev-system 雲端：py -3 → python3' 'case "$1" in -3|-3.*) shift;; esac' 'exec python3 "$@"' >/usr/local/bin/py \
      && chmod 755 /usr/local/bin/py && say "已建 py 轉接（py -3 → python3）"
  fi
  # ffmpeg 要 apt（只有 root 能裝；雲端開機腳本是 root）
  if [ "$(id -u)" = 0 ] && ! command -v ffmpeg >/dev/null 2>&1; then apt-get install -y -q ffmpeg >>"$LOG" 2>&1 || say "ffmpeg 沒裝上"; fi
  need_ssh_keygen
  if [ -f "$CH/claude-dev-system/manifest.json" ]; then inst update --with-web --with-video --with-devtools >>"$LOG" 2>&1
  else inst install --with-web --with-video --with-devtools >>"$LOG" 2>&1; fi
  say "install 結束碼 $?"
  inst verify --no-claude >>"$LOG" 2>&1; say "verify 結束碼 $?"
  register_start
}

register_start() {  # 把本腳本留在 ~/.claude，並在 settings.json 加 SessionStart（startup）hook：每場開工跑 start（更新＋開關＋金鑰）
  # 不靠 $0：雲端「Setup script」框可能用 bash -c 或標準輸入執行，$0 不是檔案路徑；直接從 GitHub 抓一份（公開 repo）
  curl -fsSL "$SELF_URL" -o "$CH/cds-cloud-setup.sh.part" && mv "$CH/cds-cloud-setup.sh.part" "$CH/cds-cloud-setup.sh" \
    || say "❌ 下載開工腳本失敗：$SELF_URL"
  "$PY" - "$CH/settings.json" "bash $CH/cds-cloud-setup.sh start" "$PY $CH/claude-dev-system/tools/statusline_usage.py" <<'EOF'
import json, os, sys
p, cmd, sl = sys.argv[1:]
s = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
def save():  # 0.74.0：先寫暫存檔再換上，寫到一半被砍不會留下壞掉的 settings.json
    with open(p + ".part", "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)
    os.replace(p + ".part", p)
# 雲端沒有登入憑證、hook 讀不到用量 → 狀態列轉接把 Claude Code 給的 rate_limits 寫進 state/usage.json（已有狀態列就不動）
if "statusLine" not in s:
    s["statusLine"] = {"type": "command", "command": sl}
    save()
    print("已註冊狀態列用量轉接")
ss = s.setdefault("hooks", {}).setdefault("SessionStart", [])
if not any(h.get("command") == cmd for m in ss for h in m.get("hooks", [])):
    ss.append({"matcher": "startup", "hooks": [{"type": "command", "command": cmd, "timeout": 300}]})
    save()
    print("已註冊開工 hook")
EOF
}

fetch_peers() {  # 有權杖了就把其他 Claude 的現況抓好，hook 直接帶進對話（只存檔不印）；原本第一則訊息時沒掛 secrets 就一直帶不進來（12/27 雲端實測）
  on CDS_BRIDGE_STATUS || return 0
  local b="$CH/claude-dev-system/tools/bridge.py"
  [ -f "$b" ] || return 0
  if CLAUDE_CONFIG_DIR="$CH" "$PY" "$b" recent 100 --save >>"$LOG" 2>&1; then say "已抓其他 Claude 現況"
  else rm -f "$CH/state/bridge-try.json"; say "抓不到其他 Claude 現況，下一則訊息由 hook 再試"; fi
}

fetch_keys() {  # 這場對話有掛私人 secrets repo 才拿得到；只合併 keys／keyMode，不印值
  command -v gh >/dev/null 2>&1 || return 0
  local t; t="$(mktemp)"
  if gh api -H "Accept: application/vnd.github.raw" "repos/hj110b13-Andy/secrets/contents/claude-dev-system/local.json" >"$t" 2>/dev/null; then
    if "$PY" - "$t" "$CH/claude-dev-system/config/local.json" <<'EOF'
import json, os, sys
src, dst = sys.argv[1:]
r = json.load(open(src, encoding="utf-8"))
d = json.load(open(dst, encoding="utf-8")) if os.path.exists(dst) else {}
for k in ("keys", "keyMode"):
    if k in r:
        d[k] = r[k]
fd = os.open(dst + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # 有金鑰：只有自己能讀；寫完才換上（0.74.0）
with os.fdopen(fd, "w", encoding="utf-8") as f:
    json.dump(d, f, ensure_ascii=False, indent=2)
os.replace(dst + ".part", dst)
EOF
    then say "金鑰已從 secrets 合併"; fetch_peers; else say "secrets 的 local.json 讀不懂，略過"; fi
  else
    say "讀不到 secrets（這場對話沒掛 secrets repo），金鑰略過"
    # 2026-12-22 雲端實測：開新對話時選了專案，環境設定的「存放庫」（secrets）不會一起掛上 → 交給 Claude 自己掛（SessionStart 輸出會進對話）
    echo "【雲端金鑰（hook）】這場對話沒掛 hj110b13-Andy/secrets：先用 add_repo 掛上它，再跑 bash $CH/cds-cloud-setup.sh start（金鑰、用量門檻才會和電腦相同，也才帶得進其他 Claude 的現況）；不印任何金鑰值。"
  fi
  # 電腦的 dispatch-config.json（用量門檻、派工表、各功能設定）：放在 secrets 的同一個資料夾，雲端照抄，和電腦相同
  if gh api -H "Accept: application/vnd.github.raw" "repos/hj110b13-Andy/secrets/contents/claude-dev-system/dispatch-config.json" >"$t" 2>/dev/null \
     && "$PY" -c 'import json,sys; json.load(open(sys.argv[1], encoding="utf-8"))' "$t" 2>/dev/null; then
    cmp -s "$t" "$CH/claude-dev-system/config/dispatch-config.json" || { cp "$t" "$CH/claude-dev-system/config/dispatch-config.json.part" && mv "$CH/claude-dev-system/config/dispatch-config.json.part" "$CH/claude-dev-system/config/dispatch-config.json"; say "已套用電腦的 dispatch-config.json"; }
  fi
  rm -f "$t"
}

refresh_self() {  # 0.71.6：更新只換系統本體，~/.claude/cds-cloud-setup.sh 一直是第一次下載的舊版（12/23 雲端實測 0.71.5 主機的開機腳本仍是 12/22 版、沒有 need_ssh_keygen）
  local n="$SRC/installer/cloud/cds-cloud-setup.sh"
  [ -f "$n" ] && ! cmp -s "$n" "$CH/cds-cloud-setup.sh" || return 1
  cp "$n" "$CH/cds-cloud-setup.sh.part" && mv "$CH/cds-cloud-setup.sh.part" "$CH/cds-cloud-setup.sh" && say "開機腳本已換成新版" && return 0
  return 1
}

do_update() {  # C：GitHub 上的 VERSION 比已安裝新就更新
  local have want
  have="$(cat "$CH/claude-dev-system/config/VERSION" 2>/dev/null)"
  want="$(curl -fsSL "https://raw.githubusercontent.com/$REPO/main/config/VERSION" 2>/dev/null | tr -d '[:space:]')"
  [ -z "$want" ] && { say "查不到最新版本，略過更新"; return 0; }
  if [ "$have" != "$want" ]; then
    say "更新 $have → $want"; fetch_src && inst update --with-web --with-video --with-devtools >>"$LOG" 2>&1; say "update 結束碼 $?"
  else say "已是最新 $have"; fi
}

do_apply() {  # B：套用開關
  if ! on CDS_ENABLED; then
    [ -f "$CH/claude-dev-system/manifest.json" ] && { inst uninstall >>"$LOG" 2>&1; say "總開關關：已移除（結束碼 $?）"; }
    return 0
  fi
  [ -f "$CH/claude-dev-system/manifest.json" ] || do_install
  need_ssh_keygen
  local G="$CH/claude-dev-system/tools/gate.py"
  if on CDS_GATE; then "$PY" "$G" on >>"$LOG" 2>&1; else "$PY" "$G" off >>"$LOG" 2>&1; fi
  if on CDS_HOOKS; then inst web --usage-guard on >>"$LOG" 2>&1; else inst web --usage-guard off >>"$LOG" 2>&1; fi
  for f in WEB:web VIDEO:video DEVTOOLS:devtools; do
    v="CDS_${f%%:*}"; c="${f##*:}"
    if on "$v"; then inst "$c" >>"$LOG" 2>&1; else inst "$c" --off >>"$LOG" 2>&1; fi
  done
  # CDS_USAGE_ALERT／CDS_TASKCHECK／CDS_SUBAGENT_BRIEF／CDS_PROCCHECK／CDS_PROJECT_AUTO：hook 每次直接讀環境變數（0.60.0／0.61.0），這裡不改設定檔
  say "開關已套用"
}

case "${1:-install}" in
  install) do_install ;;
  start)   if on CDS_ENABLED && [ -f "$CH/claude-dev-system/manifest.json" ]; then do_update; refresh_self && exec bash "$CH/cds-cloud-setup.sh" start; fi; do_apply
           if on CDS_ENABLED && [ -f "$CH/claude-dev-system/manifest.json" ]; then fetch_keys; fi ;;
  apply)   do_apply ;;
esac
exit 0
