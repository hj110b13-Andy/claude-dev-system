"""0.52.0 設定視窗網頁式平滑捲動（gui.SmoothScroll）的純函式測試。
使用者：「上下滾動還是怪怪的，就不能用得像網頁一樣順暢嗎?」
gui.py 匯入時會修補 subprocess（隱藏主控台），所以用 ast 只取出 SmoothScroll 類別來測，不匯入整個模組。"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load():
    tree = ast.parse((REPO / "installer" / "gui.py").read_text(encoding="utf-8"))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "SmoothScroll")
    ns: dict = {}
    mod = ast.fix_missing_locations(ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias("annotations")], level=0), cls],
                                               type_ignores=[]))
    exec(compile(mod, "gui.py", "exec"), ns)
    return ns["SmoothScroll"]


SS = _load()


class FakeCanvas:
    def __init__(self, height=10_000):
        self.y, self.height, self.jobs = 0, height, []

    def yview(self):
        return (self.y / self.height,)

    def yview_scroll(self, n, _what):
        self.y = max(0, min(self.height - 500, self.y + n))

    def after(self, _ms, fn):
        self.jobs.append(fn)
        return len(self.jobs)


def run(ss, canvas, dt=0.016, limit=500):
    """模擬時間前進、依序執行排定的下一幀。"""
    n = 0
    while canvas.jobs and n < limit:
        ss.now += dt
        canvas.jobs.pop(0)()
        n += 1
    return n


class SmoothScrollTest(unittest.TestCase):
    def make(self, height=10_000):
        cv = FakeCanvas(height)
        ss = SS(cv, clock=lambda: ss.now)
        ss.now = 0.0
        return ss, cv

    def test_one_notch_reaches_exact_distance_with_easing(self):
        ss, cv = self.make()
        moves = []
        orig = cv.yview_scroll
        cv.yview_scroll = lambda n, w: (moves.append(n), orig(n, w))
        ss.wheel(-120)
        frames = run(ss, cv)
        self.assertEqual(cv.y, SS.PX_PER_NOTCH)          # 不多不少剛好一格
        self.assertGreater(len(moves), 5)                 # 分很多幀，不是一次跳完
        self.assertGreaterEqual(moves[0], moves[-1])      # 先快後慢
        self.assertLess(frames * 16, 600)                 # 0.6 秒內收尾

    def test_frame_rate_independent(self):
        """電腦慢（每幀 40ms）時，走完九成的時間跟 60fps 差不多。"""
        def t90(dt):
            ss, cv = self.make()
            ss.wheel(-600)
            t = 0.0
            while cv.jobs:
                ss.now += dt
                t += dt
                cv.jobs.pop(0)()
                if cv.y >= 0.9 * 5 * SS.PX_PER_NOTCH:
                    return t
        fast, slow = t90(0.016), t90(0.040)
        self.assertLess(abs(fast - slow), 0.06)

    def test_more_input_during_animation_extends_target(self):
        ss, cv = self.make()
        ss.wheel(-120)
        ss.now += 0.016
        cv.jobs.pop(0)()
        ss.wheel(-120)                                   # 動畫途中再滾一格
        self.assertEqual(len(cv.jobs), 1)                # 不會多開第二條動畫
        run(ss, cv)
        self.assertEqual(cv.y, 2 * SS.PX_PER_NOTCH)

    def test_reverse_direction_stops_previous(self):
        ss, cv = self.make()
        cv.y = 1000
        ss.wheel(-600)
        ss.now += 0.016
        cv.jobs.pop(0)()
        y_mid = cv.y
        ss.wheel(120)                                    # 往回滾一格：原本剩下的往下距離作廢
        run(ss, cv)
        self.assertEqual(cv.y, y_mid - SS.PX_PER_NOTCH)

    def test_stops_at_edge(self):
        ss, cv = self.make()
        ss.wheel(120)                                    # 已在最上面還往上
        run(ss, cv)
        self.assertEqual((cv.y, ss.left, cv.jobs), (0, 0.0, []))

    def test_touchpad_small_delta(self):
        ss, cv = self.make()
        for _ in range(8):
            ss.wheel(-15)                                # 觸控板小幅度：8 次合計一格
        run(ss, cv)
        self.assertEqual(cv.y, SS.PX_PER_NOTCH)


if __name__ == "__main__":
    unittest.main()
