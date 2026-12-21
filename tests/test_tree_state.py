"""Run python -I -B -S -X utf8 tests/test_tree_state.py -v. Synthetic fixtures only."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import tree_state as tree


class TreeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="tree-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "中文 project"
        self.root.mkdir()
        self.file = self.root / "模型 v1.txt"
        self.file.write_bytes(b"first")
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CEILING_DIRECTORIES=tmp.name)
        clean = patch.dict(os.environ, env, clear=True)
        clean.start()
        self.addCleanup(clean.stop)

    def git(self, *args):
        return subprocess.check_output([tree._git_executable(), *args],
                                       cwd=self.root, timeout=10)

    def repo(self):
        if not tree._git_executable():
            self.skipTest("Git unavailable")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "seed")

    def test_no_repo_missing_git_invalid_git(self):
        if tree._git_executable():
            initial = tree.capture(self.root)
            self.assertEqual(initial["status"], "non-git")
            self.assertEqual(tree.compare(initial, tree.capture(self.root)), [])
            (self.root / ".git").mkdir()
            self.assertEqual(tree.capture(self.root)["status"], "unavailable")
        with patch.dict(os.environ, {"PATH": ""}):
            self.assertEqual(tree.capture(self.root)["status"], "unavailable")

    def test_same_head_and_index_preserved(self):
        self.repo()
        head = self.git("rev-parse", "HEAD")
        index = self.root / ".git" / "index"
        orig = index.read_bytes(), index.stat().st_mtime_ns
        before = tree.capture(self.root)
        self.assertEqual(before["status"], "ok", before)
        self.assertEqual(before["counts"]["hashed"], 1)
        self.assertEqual(tree.compare(before, tree.capture(self.root)), [])
        mtime = self.file.stat().st_mtime_ns
        self.file.write_bytes(b"later")
        os.utime(self.file, ns=(mtime, mtime))
        after = tree.capture(self.root)
        self.assertIn("已跟踪", "".join(tree.compare(before, after)))
        self.assertEqual(orig, (index.read_bytes(), index.stat().st_mtime_ns))
        self.git("add", "--renormalize", ".")
        staged = tree.capture(self.root)
        self.assertIn("暂存", "".join(tree.compare(after, staged)))
        self.file.unlink()
        deleted = tree.capture(self.root)
        self.assertIn("已跟踪", "".join(tree.compare(staged, deleted)))
        self.assertEqual(deleted["counts"]["deleted"], 1)
        self.git("add", "-u")
        self.assertIn("暂存", "".join(tree.compare(deleted, tree.capture(self.root))))
        self.assertEqual(self.git("rev-parse", "HEAD"), head)

    def test_untracked_chinese_subdir_privacy(self):
        self.repo()
        child = self.root / "内部 space"
        child.mkdir()
        a = tree.capture(child)
        self.assertIn("子目录", "".join(a["notes"]))
        self.file.write_bytes(b"outside")
        self.assertEqual(a, tree.capture(child))
        f = child / "敏感研究名.txt"
        f.write_bytes(b"unpublished-data")
        b = tree.capture(child)
        self.assertIn("未跟踪", "".join(tree.compare(a, b)))
        for value in (str(child), f.name, "unpublished-data"):
            self.assertNotIn(value, json.dumps(b, ensure_ascii=False))
        self.git("add", ".")
        c = tree.capture(child)
        self.assertEqual(c["counts"]["hashed"], 1)
        self.assertIn("暂存", "".join(tree.compare(b, c)))

    def test_private_and_ignored_never_opened(self):
        self.repo()
        (self.root / ".gitignore").write_bytes(b"ignored.txt\n")
        for name in ("ignored.txt", ".env.local", "my_credentials.json", "id_rsa",
                     "secrets.txt", "private.pem", "auth.json", "token.json"):
            (self.root / name).write_bytes(b"private")
        for name in ("自定目录", "handoff", "20260101-123456-deep-abcdef"):
            folder = self.root / name
            folder.mkdir()
            (folder / "file.md").write_bytes(b"excluded")
        with patch.object(tree, "_read", wraps=tree._read) as reader:
            state = tree.capture(self.root, self.root / "自定目录")
            self.assertEqual([c.args[0] for c in reader.call_args_list], [self.file])
        self.assertEqual(state["status"], "partial")
        self.assertEqual(tree.capture(self.root, self.root)["counts"]["hashed"], 2)
        self.assertEqual(tree.capture(self.root, self.root.parent)["counts"]["hashed"], 2)

    def test_hardlinks_and_budget(self):
        self.repo()
        external = self.root.parent / "never-read"
        external.write_bytes(b"sensitive")
        linked = self.root / "linked"
        try:
            os.link(external, linked)
        except PermissionError:
            linked.write_bytes(b"sensitive")
            original = Path.lstat
            def fake_lstat(path):
                info = original(path)
                if path != linked:
                    return info
                fields = list(info)
                fields[3] = 2  # st_nlink
                return os.stat_result(fields)
            fake = patch.object(Path, "lstat", fake_lstat)
            fake.start()
            self.addCleanup(fake.stop)
        try:
            (self.root / "symlink").symlink_to(external)
        except OSError:
            pass
        with patch.object(tree, "_FILE", 1):
            state = tree.capture(self.root)
            self.assertEqual(state["status"], "partial")
            self.assertEqual(state["counts"]["hashed"], 0)
            self.assertEqual(state["counts"]["metadata"], 1)
            self.assertGreaterEqual(state["counts"]["skipped"], 1)
        for limit in ("_COUNT", "_LIST", "_SECONDS"):
            with patch.object(tree, limit, 0):
                self.assertEqual(tree.capture(self.root)["status"], "unavailable")

    def test_repo_filter_and_monitor_do_not_run(self):
        self.repo()
        (self.root / ".gitattributes").write_bytes(b"*.txt filter=example\n")
        self.git("config", "filter.example.clean", "echo unexpected > filter-ran")
        self.git("config", "core.fsmonitor", "echo unexpected > monitor-ran")
        self.file.write_bytes(b"other")
        self.assertEqual(tree.capture(self.root)["counts"]["hashed"], 1)
        for marker in ("filter-ran", "monitor-ran"):
            self.assertFalse((self.root / marker).exists())

    def test_malformed_manifest(self):
        current = dict(version=1, status="ok", index="a"*64, tracked="a"*64, untracked="a"*64)
        for old in (None, {}, ["injected"], dict(current, index=["injected"]),
                    dict(current, status=["injected"]), dict(current, index="injected")):
            changes = tree.compare(old, current)
            self.assertTrue(changes)
            self.assertNotIn("injected", str(changes))


if __name__ == "__main__":
    unittest.main()
