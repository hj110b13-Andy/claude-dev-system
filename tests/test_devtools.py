"""0.41.0 開發工具（markitdown＋LSP 外掛）與 grep.app 來源。外部指令（claude、npm、pip）一律用替身，不碰真機。"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "installer"))

from cds import commands, devtools, manifest as mf  # noqa: E402
from cds.paths import Layout  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_installer import PY, fake_importer, fake_mcp_runner, fake_pip  # noqa: E402

CFG = json.loads((REPO / "config" / "devtools.json").read_text(encoding="utf-8"))
PLUGINS = [x["plugin"] for x in CFG["lsp"]]
BINARIES = [x["binary"] for x in CFG["lsp"]]


class FakeClaude:
    """模擬 claude plugin marketplace list/add、plugin install/list 與 npm install -g（輸出格式照 2.1.318 實測）。"""

    def __init__(self, marketplace=False, npm_ok=True, install_ok=True):
        self.calls: list = []
        self.marketplace = marketplace
        self.plugins: set = set()
        self.npm_ok, self.install_ok = npm_ok, install_ok

    def __call__(self, args, timeout=600):
        self.calls.append(list(args))
        if args[:4] == ["claude", "plugin", "marketplace", "list"]:
            return 0, json.dumps([{"name": "claude-plugins-official"}] if self.marketplace else [])
        if args[:4] == ["claude", "plugin", "marketplace", "add"]:
            self.marketplace = True
            return 0, "✔ Successfully added marketplace: claude-plugins-official (declared in user settings)"
        if args[:3] == ["claude", "plugin", "install"]:
            if not self.marketplace:
                return 0, f'Plugin "{args[3]}" not found in marketplace'
            if not self.install_ok:
                return 1, json.dumps({"command": "install", "outcome": "error", "message": "boom"})
            already = args[3] in self.plugins
            self.plugins.add(args[3])
            msg = f'Plugin "{args[3]}" is already installed (scope: user)' if already else f"Successfully installed plugin: {args[3]} (scope: user)"
            return 0, json.dumps({"command": "install", "outcome": "ok", "plugin": args[3], "message": msg})
        if args[:3] == ["claude", "plugin", "list"]:
            return 0, json.dumps([{"id": p, "enabled": True} for p in sorted(self.plugins)])
        if args[:3] == ["npm", "install", "-g"]:
            return (0, "added 4 packages") if self.npm_ok else (1, "npm ERR!")
        return 1, "unexpected"


def which_with(*names):
    have = set(names)
    return lambda n: f"/bin/{n}" if n in have else None


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="cds-dev-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.lay = Layout(self.tmp)
        self.pip_calls: list = []

    def apply(self, cl, which, mode="install", with_devtools=None):
        return commands.apply(self.lay, PY, repo=REPO, mode=mode, with_devtools=with_devtools, pip=fake_pip(self.pip_calls),
                              runner=fake_mcp_runner(self.lay, []), dev_cmd=cl, dev_which=which)


class DevtoolsInstall(Base):
    def test_default_install_touches_nothing(self):
        cl = FakeClaude()
        code, _ = self.apply(cl, which_with("claude", "npm"))
        self.assertEqual(code, 0)
        self.assertEqual(cl.calls, [])
        self.assertEqual(self.pip_calls, [])
        self.assertFalse(mf.load(self.lay.manifest)["devtools"]["enabled"])
        code, out = commands.verify(self.lay, repo=REPO, check_claude=False, importer=fake_importer({}), ffmpeg=lambda: None,
                                    dev_cmd=cl, dev_which=which_with())
        self.assertTrue(any("開發工具：未啟用" in x for x in out))

    def test_enable_adds_marketplace_npm_and_plugins(self):
        cl = FakeClaude(marketplace=False)
        code, log = self.apply(cl, which_with("claude", "npm"), with_devtools=True)
        self.assertEqual(code, 0, "\n".join(log))
        self.assertEqual(self.pip_calls, [(PY, CFG["packages"])])
        self.assertIn(["claude", "plugin", "marketplace", "add", "anthropics/claude-plugins-official"], cl.calls,
                      "只用 VS Code 的機器沒有官方市集，要先 add（2026-12-01 實測）")
        self.assertEqual(sum(1 for c in cl.calls if c[:3] == ["npm", "install", "-g"]), len(CFG["lsp"]), "語言伺服器不在 PATH 就 npm 裝")
        rec = mf.load(self.lay.manifest)["devtools"]
        self.assertEqual(rec, {"enabled": True, "packages": CFG["packages"], "plugins": PLUGINS, "python": PY})
        # verify：語言伺服器在 PATH＋外掛已裝＋markitdown 匯入得到 → 全 ✅
        code, out = commands.verify(self.lay, repo=REPO, check_claude=False, importer=fake_importer({"markitdown": "0.1.9"}),
                                    ffmpeg=lambda: None, dev_cmd=cl, dev_which=which_with("claude", *BINARIES))
        dev = [x for x in out if "LSP" in x or "markitdown" in x]
        self.assertEqual(len(dev), 1 + len(PLUGINS), dev)
        self.assertTrue(all(x.startswith("✅") for x in dev), dev)

    def test_update_keeps_enabled_and_is_idempotent(self):
        cl = FakeClaude(marketplace=True)
        w = which_with("claude", "npm", *BINARIES)
        self.apply(cl, w, with_devtools=True)
        code, log = self.apply(cl, w, mode="update")
        self.assertEqual(code, 0, "\n".join(log))
        self.assertTrue(mf.load(self.lay.manifest)["devtools"]["enabled"])
        self.assertFalse(any(c[:4] == ["claude", "plugin", "marketplace", "add"] for c in cl.calls), "已有市集不重加")
        self.assertFalse(any(c[0] == "npm" for c in cl.calls), "語言伺服器已在 PATH 不重裝")
        self.assertTrue(any("已是最新" in x for x in log))

    def test_no_npm_warns_and_skips_plugin(self):
        cl = FakeClaude(marketplace=True)
        code, log = self.apply(cl, which_with("claude"), with_devtools=True)
        self.assertEqual(code, 0, "沒 npm 只是 ⚠️，不算失敗")
        self.assertTrue(any(x.startswith("⚠️") and "沒有 npm" in x for x in log))
        self.assertEqual(mf.load(self.lay.manifest)["devtools"]["plugins"], [])
        self.assertEqual(self.pip_calls, [(PY, CFG["packages"])], "markitdown 不靠 npm，照裝")

    def test_no_claude_cli_warns(self):
        cl = FakeClaude()
        code, log = self.apply(cl, which_with("npm"), with_devtools=True)
        self.assertEqual(code, 0)
        self.assertTrue(any(x.startswith("⚠️") and "找不到 claude" in x for x in log))
        self.assertEqual(cl.calls, [])

    def test_plugin_failure_sets_exit_code(self):
        cl = FakeClaude(marketplace=True, install_ok=False)
        code, log = self.apply(cl, which_with("claude", "npm", *BINARIES), with_devtools=True)
        self.assertEqual(code, 1)
        self.assertTrue(any(x.startswith("❌") and "LSP 外掛" in x for x in log))

    def test_verify_flags_missing_plugin_and_binary(self):
        cl = FakeClaude(marketplace=True)
        self.apply(cl, which_with("claude", "npm", *BINARIES), with_devtools=True)
        cl.plugins.clear()  # 使用者手動解除安裝
        code, out = commands.verify(self.lay, repo=REPO, check_claude=False, importer=fake_importer({"markitdown": "0.1.9"}),
                                    ffmpeg=lambda: None, dev_cmd=cl, dev_which=which_with("claude", BINARIES[0]))
        self.assertTrue(any(x.startswith("❌") and PLUGINS[0] in x for x in out))
        self.assertTrue(any(x.startswith("⚠️") and BINARIES[1] in x for x in out))

    def test_subcommand_show_and_off(self):
        cl = FakeClaude(marketplace=True)
        w = which_with("claude", "npm", *BINARIES)
        self.apply(cl, w)
        code, out = commands.devtools_config(self.lay, PY, show=True, cmd=cl, importer=fake_importer({}), which=w)
        self.assertEqual(code, 0)
        self.assertTrue(any("markitdown 未安裝" in x for x in out), out)
        self.assertFalse(mf.load(self.lay.manifest)["devtools"]["enabled"], "--show 不改狀態")
        code, log = commands.devtools_config(self.lay, PY, pip=fake_pip(self.pip_calls), cmd=cl, which=w)
        self.assertEqual(code, 0, "\n".join(log))
        self.assertTrue(mf.load(self.lay.manifest)["devtools"]["enabled"])
        code, log = commands.devtools_config(self.lay, PY, off=True, cmd=cl, which=w)
        self.assertEqual(code, 0)
        self.assertFalse(mf.load(self.lay.manifest)["devtools"]["enabled"])
        self.assertFalse(any(c[:3] == ["claude", "plugin", "uninstall"] for c in cl.calls))

    def test_payload_ships_config(self):
        self.apply(FakeClaude(), which_with())
        self.assertTrue((self.lay.payload / "config" / "devtools.json").exists())


class OldManifestWithoutDevtools(unittest.TestCase):
    def test_fill_defaults_adds_devtools(self):
        m = mf.empty()
        del m["devtools"]
        self.assertEqual(mf.migrate(m)["devtools"], {"enabled": False, "packages": [], "plugins": [], "python": None})


class GrepApp(unittest.TestCase):
    def test_grepapp_is_default_keyless_source(self):
        src = json.loads((REPO / "config" / "web-sources.json").read_text(encoding="utf-8"))
        spec = src["mcpServers"]["grepapp"]
        self.assertTrue(spec["default"])
        self.assertEqual(spec["url"], "https://mcp.grep.app")
        self.assertEqual(spec["tools"], ["searchGitHub"])
        self.assertFalse(spec.get("keyParam") or spec.get("keyHeader"))


if __name__ == "__main__":
    unittest.main()
