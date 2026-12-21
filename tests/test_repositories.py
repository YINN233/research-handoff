"""Offline nested-repository checks using disposable Git projects."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import repositories as repos
import tree_state as tree


class RepositoryTests(unittest.TestCase):
    name = "work/中文 code"

    def setUp(self):
        tmp = TemporaryDirectory(prefix="nested-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "project"
        self.repo = self.root / self.name
        self.repo.mkdir(parents=True)
        self.exclude = self.repo / "custom packets"
        self.exe = tree._git_executable()
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CEILING_DIRECTORIES=str(self.root.parent))
        clean = patch.dict(os.environ, env, clear=True)
        clean.start()
        self.addCleanup(clean.stop)

    def git(self, *args):
        if not self.exe:
            self.skipTest("Git unavailable")
        return subprocess.check_output(
            [self.exe, "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", *args],
            cwd=self.repo, timeout=10).strip()

    def init(self):
        self.git("init", "-q", "-b", "main")
        (self.repo / "file.txt").write_bytes(b"initial")
        self.git("add", "file.txt")
        self.git("commit", "-qm", "first")

    def snapshot(self, paths=None, live=None):
        return repos.capture(self.root, [self.name] if paths is None else paths,
                             self.exclude, live or {})

    def test_explicit_only_and_read_only(self):
        with patch.object(tree, "_git", side_effect=AssertionError):
            self.assertEqual(self.snapshot([]), {})
        self.init()
        self.git("config", "core.fsmonitor", "echo unexpected > monitor-ran")
        self.git("config", "filter.fixture.clean", "echo unexpected > filter-ran")
        (self.repo / ".gitattributes").write_bytes(b"*.txt filter=fixture\n")
        index = self.repo / ".git/index"
        original = index.read_bytes(), index.stat().st_mtime_ns
        before = self.snapshot([r".\work\中文 code"])
        self.assertEqual(before[self.name]["head"], self.git("rev-parse", "HEAD").decode())
        self.assertEqual(before[self.name]["branch"], "main")
        self.assertEqual(list(before), [self.name])
        self.exclude.mkdir()
        (self.exclude / "draft.md").write_bytes(b"partial draft")
        (self.root / "sibling.txt").write_bytes(b"outside")
        self.assertEqual(before, self.snapshot())
        self.assertEqual(original, (index.read_bytes(), index.stat().st_mtime_ns))
        self.assertFalse((self.repo / "filter-ran").exists())
        self.assertFalse((self.repo / "monitor-ran").exists())

    def test_draft_reads_only_identity_until_live_outputs_are_registered(self):
        self.init()
        (self.repo / "progress.log").write_bytes(b"never read")
        with patch.object(tree, "capture", side_effect=AssertionError):
            draft = repos.identities(self.root, [self.name])
            repos.validate_identities(json.loads(json.dumps(draft)))
            self.assertEqual(draft, {self.name: {"head": self.git("rev-parse", "HEAD").decode(),
                                                "branch": "main"}})
            with self.assertRaises(ValueError):
                repos.validate(draft)
            with self.assertRaises(ValueError):
                repos.validate_identities({self.name: dict(draft[self.name], workspace={})})
            with self.assertRaises(ValueError):
                repos.validate_identities({"../outside": draft[self.name]})
            with self.assertRaises(ValueError):
                repos.validate_identities({self.name: {"head": "not a commit", "branch": None}})

    def test_head_branch_and_worktree_are_independent(self):
        self.init()
        before = self.snapshot()
        self.git("checkout", "-qb", "other")
        switched = self.snapshot()
        self.assertEqual(before[self.name]["head"], switched[self.name]["head"])
        self.assertIn("分支", str(repos.compare(before, switched)))
        self.git("checkout", "-q", "--detach")
        detached = self.snapshot()
        self.assertIsNone(detached[self.name]["branch"])
        self.assertTrue(repos.compare(switched, detached))
        self.git("commit", "--allow-empty", "-qm", "second")
        committed = self.snapshot()
        self.assertIn("HEAD", str(repos.compare(detached, committed)))
        (self.repo / "file.txt").write_bytes(b"new content")
        modified = self.snapshot()
        self.assertIn("已跟踪", str(repos.compare(committed, modified)))
        (self.repo / "addition").write_bytes(b"extra")
        latest = self.snapshot()
        self.assertIn("未跟踪", str(repos.compare(modified, latest)))
        changes = repos.compare(before, latest, blind=True)
        self.assertTrue(changes)
        self.assertNotIn(self.name, str(changes))
        self.assertNotIn("main", str(changes))
        self.assertTrue(repos.compare({}, latest))
        self.assertTrue(repos.compare(latest, {}))

    def test_project_live_prefix_exempts_only_worktree_contents(self):
        self.init()
        log = self.repo / "progress.log"
        log.write_bytes(b"start")
        live = {self.name + "/progress.log": None, "outside.log": None}
        before = self.snapshot(live=live)
        log.write_bytes(b"new output")
        with patch.object(tree, "_read", wraps=tree._read) as reader:
            self.assertEqual(before, self.snapshot(live=live))
            self.assertEqual([call.args[0] for call in reader.call_args_list], [self.repo / "file.txt"])
        self.git("add", "progress.log")
        after = self.snapshot(live=live)
        self.assertIn("暂存", str(repos.compare(before, after)))
        log.write_bytes(b"more output")
        self.assertEqual(after, self.snapshot(live=live))

    def test_path_restrictions_and_untrusted_baseline(self):
        self.init()
        good = self.snapshot()
        repos.validate(json.loads(json.dumps(good)))
        invalid = [None, [], {"../folder": {}}, {"./repo": {}}, {"repo": {}},
                   {self.name: dict(good[self.name], head="bad")},
                   {self.name: dict(good[self.name], branch="bad\nbranch")},
                   {self.name: dict(good[self.name], branch="../fake")},
                   {self.name: dict(good[self.name], extra=0)}]
        broken = deepcopy(good)
        broken[self.name]["workspace"]["index"] = "bad"
        with patch.object(Path, "lstat", side_effect=AssertionError):
            for item in [*invalid, broken]:
                with self.subTest(item=item), self.assertRaises(ValueError):
                    repos.validate(item)
            for paths in (self.name, [""], ["."], ["../repo"], [".git"], ["src/../repo"],
                          ["/repo"], ["C:repo"], [self.name, "./" + self.name], ["*"]):
                with self.subTest(paths=paths), self.assertRaises(ValueError):
                    self.snapshot(paths)

    def test_reject_inherited_repo_gitfile_and_redirected_paths(self):
        self.init()
        child = self.repo / "child"
        child.mkdir()
        with self.assertRaises(ValueError):
            self.snapshot([self.name + "/child"])
        (child / ".git").write_text("gitdir: ../../other\n", encoding="utf-8")
        with patch.object(tree, "_git", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                self.snapshot([self.name + "/child"])
            original = tree._link
            for path in (self.repo.parent, self.repo, self.repo / ".git", self.repo / ".git/HEAD",
                         self.repo / ".git/refs/heads"):
                info = path.lstat()
                with patch.object(tree, "_link", side_effect=lambda x: os.path.samestat(x, info) or original(x)):
                    with self.subTest(path=path), self.assertRaises(ValueError):
                        self.snapshot()
            (self.repo / ".git/commondir").write_bytes(b"../../other\n")
            with self.assertRaises(ValueError):
                self.snapshot()

    def test_malformed_git_directory_never_falls_back_to_parent(self):
        self.init()
        target = self.repo / "nested" / ".git"
        for folder in ("objects", "refs"):
            (target / folder).mkdir(parents=True)
        (target / "HEAD").write_bytes(b"ref: refs/heads/../other\n")
        (target / "config").write_bytes(b"")
        with patch.object(tree, "_git", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                self.snapshot([self.name + "/nested"])

    def test_reject_retargeted_worktree_and_unavailable_capture(self):
        self.init()
        with patch.object(tree, "capture", return_value={"status": "unavailable"}):
            with self.assertRaises(ValueError):
                self.snapshot()
        self.git("config", "core.worktree", self.root.as_posix())
        with patch.object(tree, "capture", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                self.snapshot()


if __name__ == "__main__":
    unittest.main()
