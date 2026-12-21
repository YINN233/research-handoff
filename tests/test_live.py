"""Run python -I -B -S -X utf8 tests/test_live.py -v. Synthetic fixtures only."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import live
import tree_state as tree


class LiveTests(unittest.TestCase):
    name = "日志 files/train.log"

    def setUp(self):
        tmp = TemporaryDirectory(prefix="live-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "项目"
        self.log = self.root / self.name
        self.log.parent.mkdir(parents=True)
        self.log.write_bytes(b"do-not-read")

    def test_metadata_only_and_missing(self):
        future = "future/a.log"
        with (patch("os.open", side_effect=AssertionError),
              patch("pathlib.Path.open", side_effect=AssertionError),
              patch("subprocess.Popen", side_effect=AssertionError)):
            data = live.observe(self.root, [r".\日志 files\train.log", future])
            self.assertEqual(live.compare(self.root, data), [])
        self.assertIsNone(data[future])
        self.assertEqual(set(data[self.name]), {"size", "mtime_ns", "identity"})
        encoded = json.dumps(data, ensure_ascii=False)
        self.assertNotIn("do-not-read", encoded)
        self.assertNotIn("项目", encoded)
        live.validate(json.loads(encoded))
        (self.root / future).parent.mkdir()
        (self.root / future).touch()
        self.assertIn("出现", str(live.compare(self.root, data)))
        self.assertEqual(encoded, json.dumps(data, ensure_ascii=False))

    def test_changes_against_registration(self):
        data = live.observe(self.root, [self.name])
        changed = data[self.name]["mtime_ns"] + 10**10
        os.utime(self.log, ns=(changed, changed))
        self.assertIn("修改时间", str(live.compare(self.root, data)))
        with self.log.open("ab") as output:
            output.write(b"more")
        self.assertIn("增长", str(live.compare(self.root, data)))
        self.log.write_bytes(b"x")
        self.assertIn("截断", str(live.compare(self.root, data)))
        self.log.rename(self.log.with_suffix(".1"))
        self.assertIn("消失", str(live.compare(self.root, data)))
        self.log.write_bytes(b"do-not-read")
        self.assertIn("轮转", str(live.compare(self.root, data)))
        self.log.unlink()
        self.log.mkdir()
        self.assertIn("无法安全", str(live.compare(self.root, data)))

    def test_reject_ambiguous_or_sensitive_names_before_stat(self):
        with patch.object(Path, "lstat", side_effect=AssertionError):
            for name in ("", None, [], ".", "../x", "logs/../x", r"..\x", "C:abc", r"\\server\log",
                         "/root", "a//b", "bad\nname", "bad\u202efile", "a:stream", "logs/",
                         "*.txt", "run?.log", "log[0]", "x/{a,b}", "x/NUL.log", "x/.. /y",
                         ".git/config", "abc/.env", "a/password.txt", "tokens/log", "x.pem"):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    live.observe(self.root, [name])
        for paths in ([], self.name, [self.name, "./" + self.name], ["日志 files"],
                      [self.name + "/child"], [str(i) for i in range(129)]):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                live.observe(self.root, paths)

    def test_reject_invalid_records_without_access(self):
        live.validate({})
        record = live.observe(self.root, [self.name])[self.name]
        malformed = [None, [], {r"x\y": None}, {"./x": record}, {"../x": record}]
        malformed.extend({"x": value} for value in (
            False, 2, {}, dict(record, command="do-not-run"), dict(record, identity="bad"),
            dict(record, size=-1), dict(record, mtime_ns=True), dict(record, size=0.1)))
        with patch.object(Path, "lstat", side_effect=AssertionError):
            for data in malformed:
                with self.subTest(data=data), self.assertRaises(ValueError):
                    live.compare(self.root, data)

    def test_links_and_redirected_parents(self):
        before = live.observe(self.root, [self.name])
        for component in (self.log.parent, self.log):
            original = tree._link
            redirect = component.lstat()
            with patch.object(tree, "_link", side_effect=lambda info:
                              os.path.samestat(info, redirect) or original(info)):
                with self.assertRaises(ValueError):
                    live.observe(self.root, [self.name])
                self.assertIn("无法安全", str(live.compare(self.root, before)))
        try:
            os.link(self.log, self.root.parent / "linked")
        except OSError:
            return
        with self.assertRaises(ValueError):
            live.observe(self.root, [self.name])

    def test_only_exact_filename_exempt_in_worktree_never_in_index(self):
        exe = tree._git_executable()
        if not exe:
            self.skipTest("Git unavailable")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CEILING_DIRECTORIES=str(self.root.parent))

        def git(*args):
            subprocess.check_output([exe, *args], cwd=self.root, timeout=10, env=env)

        def snapshot():
            result = tree.capture(self.root, live_paths=[self.name])
            self.assertEqual(result["status"], "ok", result)
            return result

        git("init", "-q")
        with patch.object(tree, "_read", side_effect=AssertionError):
            before = snapshot()
            with self.log.open("ab") as output:
                output.write(b"more")
                output.flush()
                self.assertEqual(snapshot(), before)
            self.log.unlink()
            self.assertEqual(snapshot(), before)
            self.log.write_bytes(b"recreated")
            self.assertEqual(snapshot(), before)
            git("add", "--", self.name)
            staged = snapshot()
            self.assertIn("暂存", str(tree.compare(before, staged)))
            self.log.write_bytes(b"modified")
            self.assertEqual(snapshot(), staged)
            git("add", "--", self.name)
            self.assertIn("暂存", str(tree.compare(staged, snapshot())))
        sibling = self.log.with_suffix(".log.1")
        baseline = snapshot()
        sibling.write_bytes(b"different file")
        self.assertIn("未跟踪", str(tree.compare(baseline, snapshot())))
        git("add", "--", sibling.relative_to(self.root).as_posix())
        baseline = snapshot()
        sibling.write_bytes(b"new value")
        self.assertIn("已跟踪", str(tree.compare(baseline, snapshot())))


if __name__ == "__main__":
    unittest.main()
