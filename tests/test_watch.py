"""Offline tests only. The HTTP reader and all waiting are replaced with mocks."""

from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPException
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import call, patch

import monitor
import watch


class WatchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = self.root / "store"
        self.file = self.root / "sample.txt"
        self.file.write_text("秘密样例：甲", encoding="utf-8")
        self.file_args = ["--file", str(self.file)]
        self.url_args = ["--url", "https://example.invalid/no-requests"]
        for attr, name in [("fetch", "watch.fetch_page.fetch"), ("sleep", "watch.time.sleep")]:
            mocker = patch(name, side_effect=AssertionError("unexpected network or delay"))
            self.addCleanup(mocker.stop)
            setattr(self, attr, mocker.start())

    def invoke(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = watch.main([*argv, "--store", str(self.store)])
        return code, out.getvalue(), err.getvalue()

    def test_first_and_unchanged_silent_then_one_private_alert(self):
        args = [*self.file_args, "--source-id", "fixture-name", "--ignore-prefix", "更新于"]
        self.assertEqual(self.invoke(*args), (0, "", ""))
        self.assertFalse((self.store / "alerts").exists())
        self.file.write_text("更新于 周一\n秘密样例：甲", encoding="utf-8")
        self.assertEqual(self.invoke(*args, "--once"), (0, "", ""))
        self.file.write_text("秘密样例：乙\n隐藏行", encoding="utf-8")
        code, out, err = self.invoke(*args, "--once")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("新增 1 条，变更 1 条，撤销 0 条", out)
        alert, = (self.store / "alerts").glob("*.md")
        saved = alert.read_text(encoding="utf-8")
        self.assertIn(out, saved)
        for private in ("秘密样例", "隐藏行", "fixture-name", str(self.file)):
            self.assertNotIn(private, out + saved)
        diff = self.store / "reports" / alert.name
        self.assertIn("秘密样例：乙", diff.read_text(encoding="utf-8"))
        self.assertEqual(self.invoke(*args), (0, "", ""))
        self.assertEqual(saved, alert.read_text(encoding="utf-8"))
        self.assertIn("秘密样例：乙", diff.read_text(encoding="utf-8"))
        self.file.write_text("秘密样例：乙", encoding="utf-8")
        self.assertIn("撤销 1 条", self.invoke(*args)[1])
        self.assertEqual(len(list((self.store / "alerts").iterdir())), 1)
        self.fetch.assert_not_called()
        self.sleep.assert_not_called()

    def test_source_and_filter_isolation(self):
        another = self.root / "second.txt"
        another.write_text("other", encoding="utf-8")
        self.fetch.side_effect = [("web", False)]
        for params in [self.file_args, ["--file", str(another)],
                       [*self.file_args, "--ignore-prefix", "公告"],
                       [*self.file_args, "--source-id", "A"], [*self.url_args, "--source-id", "A"]]:
            self.assertEqual(self.invoke(*params), (0, "", ""))
        self.assertEqual(len(list((self.store / "state").iterdir())), 5)

    def test_local_html_snapshots_share_an_explicit_id(self):
        options = ["--source-id", "demo", "--ignore-prefix", "更新于"]
        self.assertEqual(self.invoke("--file", str(monitor.EXAMPLES / "before.html"), *options), (0, "", ""))
        result = self.invoke("--file", str(monitor.EXAMPLES / "after.html"), *options)
        self.assertIn("新增 1 条，变更 1 条，撤销 1 条", result[1])

    def test_network_and_empty_input_failures_preserve_last_good_state(self):
        self.fetch.side_effect = [("<p>秘密样例：甲</p>", True), HTTPException("private"), ("", True),
                                  ("<p>秘密样例：乙</p>", True)]
        self.assertEqual(self.invoke(*self.url_args), (0, "", ""))
        state, = (self.store / "state").glob("*.json")
        original = state.read_bytes()
        for _ in range(2):
            code, out, err = self.invoke(*self.url_args)
            self.assertEqual((code, out), (1, ""))
            for value in ("private", "秘密样例", "example.invalid"):
                self.assertNotIn(value, err)
            self.assertEqual(state.read_bytes(), original)
        self.assertIn("变更 1 条", self.invoke(*self.url_args)[1])
        self.assertEqual(self.fetch.call_args_list, [call(self.url_args[1])] * 4)

    def test_failed_alert_write_never_advances_state(self):
        self.invoke(*self.file_args)
        self.file.write_text("秘密样例：乙", encoding="utf-8")
        blocked = self.store / "alerts"
        blocked.write_text("blocked", encoding="utf-8")
        code, out, err = self.invoke(*self.file_args)
        self.assertEqual((code, out), (1, ""))
        self.assertNotIn(str(self.store), err)
        blocked.rename(self.root / "moved")
        self.assertIn("变更 1 条", self.invoke(*self.file_args)[1])

    def test_mocked_intervals_stop_after_three_consecutive_failures(self):
        self.sleep.side_effect = None
        self.fetch.side_effect = [OSError(), ("ok", False), OSError(), OSError(), OSError()]
        code, out, err = self.invoke(*self.url_args, "--interval", "300")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("连续失败 3 次", err)
        self.assertEqual(self.sleep.call_args_list, [call(300)] * 4)
        self.assertEqual(self.fetch.call_count, 5)

    def test_interrupt_ends_foreground_run(self):
        self.sleep.side_effect = KeyboardInterrupt
        self.assertEqual(self.invoke(*self.file_args, "--interval", "60"), (130, "", ""))
        self.sleep.assert_called_once_with(60)

    def test_invalid_options_fail_before_reading(self):
        for args in [[], ["--url", ""], self.file_args + self.url_args,
                     self.file_args + ["--once", "--interval", "60"],
                     self.file_args + ["--interval", "59"],
                     self.file_args + ["--interval", "86401"]]:
            with self.subTest(args=args), self.assertRaises(SystemExit) as stop:
                self.invoke(*args)
            self.assertEqual(stop.exception.code, 2)
        self.fetch.assert_not_called()
        self.sleep.assert_not_called()
        self.assertFalse(self.store.exists())


if __name__ == "__main__":
    unittest.main()
