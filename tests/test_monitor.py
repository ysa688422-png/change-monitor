import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import monitor


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def run_check(self, text, source="test", **kwargs):
        return monitor.check(text, source, store=self.root, **kwargs)

    def test_demo_matches_published_example(self):
        expected = (monitor.EXAMPLES / "report.md").read_text(encoding="utf-8")
        self.assertEqual(monitor.demo(), expected)

    def test_first_check_and_unchanged_data(self):
        first = self.run_check("甲\n乙\n甲\n\n   ", ignore_prefixes=["时间"])
        self.assertIn("首次建立基线，共记录 2 条", first)
        result = self.run_check("  时间  9\r\n乙\n甲", ignore_prefixes=["时间"])
        self.assertIn("未发现实质变化", result)

    def test_html_and_unique_fields(self):
        body = "<head><title>旧</title></head><main><p>标题</p><p>场次：<i>上午</i></p></main>"
        self.run_check(body, is_html=True)
        next_body = """<nav>菜单</nav><script>hidden()</script><p>场次：下午</p>
                       <div>标题</div><footer>页脚</footer>"""
        result = self.run_check(next_body, is_html=True)
        self.assertIn("新增 0 条，变更 1 条，撤销 0 条", result)
        self.assertIn("场次：上午 → 场次：下午", result)

    def test_repeated_labels_are_not_paired(self):
        self.run_check("展品：山\n展品：海")
        result = self.run_check("展品：云\n展品：海")
        self.assertIn("新增 1 条，变更 0 条，撤销 1 条", result)

    def test_different_sources_and_filters_get_separate_baselines(self):
        self.run_check("a")
        self.assertIn("首次", self.run_check("b", source="other"))
        self.assertIn("首次", self.run_check("c", ignore_prefixes=["注意"]))
        self.assertIn("首次", self.run_check("<p>d</p>", is_html=True))
        self.assertIn("未发现", self.run_check("a"))

    def test_rejects_invalid_snapshots_without_changing_state(self):
        self.run_check("昨天", is_html=True)
        state = next((self.root / "state").glob("*.json"))
        before = state.read_bytes()
        for invalid in ("  ", "<script>空</script>", "<nav>缺结束", "内容\0", "a" * (monitor.MAX_BYTES + 1)):
            with self.subTest(size=len(invalid)), self.assertRaises(ValueError):
                self.run_check(invalid, is_html=True)
            self.assertEqual(state.read_bytes(), before)
        with self.assertRaises(ValueError):
            self.run_check("更新于周四", ignore_prefixes=["更新于"])
        with self.assertRaises(ValueError):
            self.run_check("x", ignore_prefixes=["  "])

    def test_corrupt_state_is_not_overwritten(self):
        self.run_check("昨天")
        state = next((self.root / "state").glob("*.json"))
        state.write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.run_check("今天")
        self.assertEqual(json.loads(state.read_text(encoding="utf-8")), {})

    def test_atomic_replace_failure_preserves_old_baseline(self):
        self.run_check("昨天")
        state = next((self.root / "state").glob("*.json"))
        before = state.read_bytes()
        replace = monitor.os.replace

        def fail_state_write(src, dst):
            if dst == state:
                raise OSError("simulated error")
            replace(src, dst)

        with mock.patch.object(monitor.os, "replace", fail_state_write), self.assertRaises(OSError):
            self.run_check("今天")
        self.assertEqual(state.read_bytes(), before)
        self.assertEqual(list(state.parent.iterdir()), [state])
        self.assertIn("昨天", self.run_check("今天"))

    def test_output_is_short_and_indents_untrusted_text(self):
        self.run_check("原条目")
        rows = ["<b>文本</b>"] + ["项" + str(i) + "x" * 500 for i in range(10)]
        result = self.run_check("\n".join(rows))
        self.assertIn("    <b>文本</b>", result)
        self.assertIn("另有 6 条未展开", result)
        self.assertNotIn("x" * 121, result)

    def test_cli_uses_persistent_files_across_invocations(self):
        source = self.root / "sample.txt"
        cmd = [sys.executable, str(Path(monitor.__file__).resolve()), "check", str(source)]
        for text, expected in [("摘要: A", "首次建立"), ("摘要: B", "摘要: A → 摘要: B")]:
            source.write_text(text, encoding="utf-8")
            result = subprocess.run(cmd, cwd=self.root, capture_output=True, timeout=10, check=True)
            self.assertIn(expected, result.stdout.decode("utf-8"))
        report = next((self.root / ".monitor/reports").glob("*.md"))
        self.assertEqual(result.stdout.decode("utf-8").splitlines(), report.read_text(encoding="utf-8").splitlines())
        source.write_bytes(b"\xff")
        result = subprocess.run(cmd, cwd=self.root, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)


if __name__ == "__main__":
    unittest.main()
