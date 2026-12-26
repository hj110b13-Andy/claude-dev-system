"""0.75.1 bridge_home.py 開真的程序測（使用者 12/26：「你可以用你的雲端電腦先測試看看嗎」）。
Linux：找 bridge-home 程序不能把開場提示裡有 bridge_home.py 字樣的那場漏掉。
Windows：PowerShell 找得到 claude.exe、taskkill /T 連子程序一起關；docs/cloud.md 的 start.cmd 重跑看守那段在 cmd 與 conhost --headless 下照寫的跑。
claude.exe 用複製的 cmd.exe 代替（真的 claude 要登入），看守用小程式代替。"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
import bridge_home as bh  # noqa: E402

WIN = os.name == "nt"
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def wait(pred, t=20.0):
    end = time.time() + t
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(0.5)
    return pred()


@unittest.skipIf(WIN, "Linux 的 /proc 查法")
class LinuxInstances(unittest.TestCase):
    def test_finds_new_session_whose_prompt_mentions_bridge_home_py(self):
        name = f"bh-unittest-{os.getpid()}"
        code = "import time; time.sleep(30)"
        p = subprocess.Popen([sys.executable, "-c", code, "Supervisor tools/bridge_home.py started it", "--remote-control", name])
        w = subprocess.Popen([sys.executable, "-c", code, "--remote-control", name])  # 一般的 bridge-home：算
        d = tempfile.mkdtemp()
        try:
            fake = os.path.join(d, "bridge_home.py")
            Path(fake).write_text("import time; time.sleep(30)\n", encoding="utf-8")
            sup = subprocess.Popen([sys.executable, fake, "run", "--", "--remote-control", name])  # 看守自己：不算
            try:
                wait(lambda: len(bh.Ops().instances(name)) >= 2, 10)
                self.assertEqual(set(bh.Ops().instances(name)), {p.pid, w.pid})
            finally:
                sup.kill()
                sup.wait()
        finally:
            for x in (p, w):
                x.kill()
                x.wait()
            shutil.rmtree(d, ignore_errors=True)


def ps(cmd):
    return subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=60,
                          creationflags=NOWIN).stdout


@unittest.skipUnless(WIN, "只在 Windows")
class WindowsProcesses(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, ignore_errors=True)

    def test_powershell_finds_and_taskkill_tree_kills(self):
        exe = os.path.join(self.d, "claude.exe")
        shutil.copy(os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "cmd.exe"), exe)
        name = f"bh-unittest-{os.getpid()}"
        ops = bh.Ops()
        p = ops.spawn([exe, "/c", f"ping -n 120 127.0.0.1 >nul & rem --remote-control {name} --permission-mode auto"], self.d, dict(os.environ))
        self.addCleanup(lambda: p.poll() is None and p.kill())
        self.assertEqual(wait(lambda: ops.instances(name)), [p.pid])
        kid = wait(lambda: ps(f"(Get-CimInstance Win32_Process -Filter \"ParentProcessId={p.pid}\").ProcessId").split())
        self.assertTrue(kid, "cmd 底下的 ping 子程序")
        ops.kill_tree(p.pid)
        p.wait(timeout=15)
        self.assertEqual(wait(lambda: not ops.instances(name)), True)
        self.assertEqual(ps(f"Get-Process -Id {kid[0]} -ErrorAction SilentlyContinue | ForEach-Object Id").strip(), "", "子程序也關掉")

    def start_cmd(self, codes):
        """docs/cloud.md 的那段，看守換成依序回 codes 的小程式、等 60 秒改 1 秒。回傳看守跑了幾次。"""
        doc = (REPO / "docs" / "cloud.md").read_text(encoding="utf-8")
        i = doc.index("set CDS_TRIES=0")
        block = [ln.strip() for ln in doc[i:doc.index("```", i)].splitlines() if ln.strip()]
        self.assertEqual(block[-1], "goto watch")
        stub = os.path.join(self.d, "stub.py")
        Path(stub).write_text("import os, sys\nf = os.path.join(os.path.dirname(__file__), 'n.txt')\n"
                              "n = int(open(f).read()) if os.path.exists(f) else 0\nopen(f, 'w').write(str(n + 1))\n"
                              f"codes = {codes!r}\nsys.exit(codes[min(n, len(codes) - 1)])\n", encoding="utf-8")
        out = []
        for ln in block:
            if "bridge_home.py" in ln:
                self.assertTrue(ln.startswith('py -3 "%USERPROFILE%\\.claude\\claude-dev-system\\tools\\bridge_home.py" run -- '))
                ln = f'"{sys.executable}" "{stub}"'
            out.append(ln.replace("ping -n 61 ", "ping -n 2 "))
        cmd = os.path.join(self.d, "start.cmd")
        Path(cmd).write_bytes(("@echo off\r\ncd /d \"%~dp0\"\r\n" + "\r\n".join(out) + "\r\n").encode("ascii"))
        return cmd

    def runs(self):
        f = os.path.join(self.d, "n.txt")
        return int(open(f).read()) if os.path.exists(f) else 0

    def test_start_cmd_reruns_watcher_until_it_exits_0(self):
        r = subprocess.run(["cmd.exe", "/c", self.start_cmd([1, 1, 0])], capture_output=True, timeout=120, creationflags=NOWIN)
        self.assertEqual((self.runs(), r.returncode), (3, 0))

    def test_start_cmd_gives_up_after_5_runs(self):
        subprocess.run(["cmd.exe", "/c", self.start_cmd([1])], capture_output=True, timeout=120, creationflags=NOWIN)
        self.assertEqual(self.runs(), 5)

    def test_start_cmd_under_conhost_headless(self):
        """工作排程「Claude bridge channel」實際的跑法：conhost.exe --headless cmd.exe /c start.cmd。"""
        conhost = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "conhost.exe")
        if not os.path.exists(conhost):
            self.skipTest("沒有 conhost.exe")
        probe, mark = os.path.join(self.d, "probe.cmd"), os.path.join(self.d, "probe.txt")
        Path(probe).write_bytes(f'@echo off\r\necho x>"{mark}"\r\n'.encode("ascii"))
        subprocess.run([conhost, "--headless", "cmd.exe", "/c", probe], capture_output=True, timeout=60)
        if not wait(lambda: os.path.exists(mark), 10):
            # GitHub 的 Windows 機器：conhost --headless 連只有一行 echo 的檔都不跑（12/26 CI 實測三個 Python 版本都一樣），跟 start.cmd 寫法無關
            self.skipTest("這台的 conhost --headless 不會跑 cmd，要在電腦上看")
        subprocess.run([conhost, "--headless", "cmd.exe", "/c", self.start_cmd([1, 0])], capture_output=True, timeout=120)
        self.assertEqual(wait(lambda: self.runs() == 2, 30), True)


if __name__ == "__main__":
    unittest.main()
