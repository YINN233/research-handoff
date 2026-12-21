"""Local, synthetic storage tests. No real Codex home or Git commands."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import storage


ID = "20261221-215827-deep-a81c0c"
OLD = "20260101-110221-standard-a1bbd8"
STAMP = "2026-12-21T21:58:27+00:00"


class StorageTests(unittest.TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory(dir=HERE)
        self.addCleanup(sandbox.cleanup)
        self.tmp = Path(sandbox.name)
        self.root = self.tmp / "同名 项目"
        self.other = self.tmp / "另一个" / self.root.name
        self.root.mkdir()
        self.other.mkdir(parents=True)
        self.home = self.tmp / "模拟 Codex"
        self.legacy = self.root / "handoff"
        env = patch.dict(os.environ, CODEX_HOME=str(self.home),
                         GIT_CEILING_DIRECTORIES=str(self.tmp))
        env.start()
        self.addCleanup(env.stop)
        self.base = storage.base_for(self.root)

    def packet(self, parent, name=ID, **changes):
        directory = parent / name
        directory.mkdir(parents=True)
        payload = dict(schema="research-handoff/2", mode=name.split("-")[2], kind="research",
                       created=STAMP, sealed=None, previous="禁止披露", thread="禁止披露",
                       history={"gap": "禁止披露"}, evidence={str(self.tmp): "禁止披露"})
        payload.update(changes)
        (directory / "packet.json").write_text(json.dumps(payload), encoding="utf-8-sig")
        return directory

    def test_project_identity_and_empty_read_are_stable(self):
        key = storage.project_id(self.root)
        self.assertRegex(key, "^[0-9a-f]{24}$")
        self.assertEqual(key, storage.project_id(self.other / ".." / ".." / self.root.name))
        self.assertNotEqual(key, storage.project_id(self.other))
        self.assertEqual(self.base, self.home / "research-handoff-packets" / key)
        self.assertEqual(storage.list_packets(self.root), [])
        self.assertFalse(self.home.exists())
        self.assertEqual(list(self.root.iterdir()), [])
        with patch.object(Path, "home", return_value=self.tmp), patch.dict(os.environ, CODEX_HOME=""):
            self.assertEqual(storage.base_for(self.root), self.tmp / ".codex" / self.base.parent.name / key)

    def test_reject_relative_home_and_repo_sibling(self):
        for path in ("local", str(self.root / ".codex")):
            with patch.dict(os.environ, CODEX_HOME=path), self.assertRaises(ValueError):
                storage.base_for(self.root)
        repo = self.other.parent
        (repo / ".git").write_text("mock gitfile", encoding="utf-8")
        with patch.dict(os.environ, CODEX_HOME=str(repo / "兄弟 目录")):
            with self.assertRaisesRegex(ValueError, "仓库"):
                storage.base_for(self.other)
            self.assertEqual(storage.base_for(self.other, "handoff"), self.other / "handoff")
        self.assertFalse(self.home.exists())

    def test_explicit_legacy_and_custom_paths(self):
        custom = storage.base_for(self.root, "../自定义 路径")
        self.assertEqual(custom, self.tmp / "自定义 路径")
        self.assertFalse(custom.exists())
        packet = self.packet(custom)
        old = self.packet(self.legacy, OLD, schema="research-handoff/1")
        self.assertEqual(storage.resolve_packet(self.root, str(packet)), packet)
        self.assertEqual(storage.resolve_packet(self.root, "../自定义 路径/" + ID), packet)
        self.assertEqual(storage.resolve_packet(self.root, "handoff/" + OLD), old)
        self.assertEqual([item["ref"] for item in storage.list_packets(self.root)], ["handoff/" + OLD])
        with self.assertRaises(ValueError):
            storage.resolve_packet(self.root, ID)

    def test_listing_is_neutral_and_non_recursive(self):
        current = self.packet(self.base, schema="research-handoff/3",
                              project_id=storage.project_id(self.root), sealed=STAMP)
        old = self.packet(self.legacy, OLD, schema="research-handoff/1", kind="study")
        self.packet(storage.base_for(self.other))
        self.packet(self.base / "禁止披露")
        (current / "05_PREVIOUS_JUDGMENTS.md").write_text("禁止披露", encoding="utf-8")
        seen = []
        original = Path.iterdir
        def record(directory):
            seen.append(directory)
            return original(directory)
        with patch.object(Path, "iterdir", record):
            rows = storage.list_packets(self.root)
        self.assertEqual(set(seen), {self.base, self.legacy})
        self.assertEqual(rows, [
            dict(id=ID, kind="research", mode="deep", sealed=True, ref=ID, created=STAMP),
            dict(id=OLD, kind="study", mode="standard", sealed=False, ref="handoff/" + OLD,
                 created=STAMP)])
        self.assertEqual([storage.resolve_packet(self.root, row["ref"]) for row in rows], [current, old])

    def test_v3_wrong_or_missing_identity_is_hidden(self):
        for directory in (self.legacy, self.base):
            self.packet(directory, schema="research-handoff/3", project_id=storage.project_id(self.other))
            self.packet(directory, OLD, schema="research-handoff/3")
        self.assertEqual(storage.list_packets(self.root), [])

    def test_conflicting_ids_require_explicit_choice(self):
        external = self.packet(self.base)
        legacy = self.packet(self.legacy)
        with self.assertRaisesRegex(ValueError, "歧义"):
            storage.resolve_packet(self.root, ID)
        rows = storage.list_packets(self.root)
        self.assertEqual({r["ref"] for r in rows}, {"external/" + ID, "handoff/" + ID})
        self.assertEqual({storage.resolve_packet(self.root, r["ref"]) for r in rows}, {external, legacy})

    def test_malformed_files_and_arbitrary_labels_stay_private(self):
        for i, key in enumerate(("schema", "mode", "kind", "created", "sealed")):
            self.packet(self.base, ID[:-1] + str(i), **{key: "禁止披露"})
        bad = self.packet(self.legacy)
        (bad / "packet.json").write_bytes(b'{"kind":"research","kind":"dev"}')
        self.assertEqual(storage.list_packets(self.root), [])

    def test_link_metadata_is_rejected_even_on_restricted_hosts(self):
        directory = self.packet(self.base)
        original = Path.lstat
        for target, attributes in (
                (directory / "packet.json", dict(st_nlink=2)),
                (directory / "packet.json", dict(st_file_attributes=0x400)),
                (directory, dict(st_file_attributes=0x400))):
            def fake_stat(path, *args, **kwargs):
                info = original(path, *args, **kwargs)
                if path != target:
                    return info
                return SimpleNamespace(st_mode=info.st_mode, **attributes)
            with patch.object(Path, "lstat", fake_stat):
                self.assertEqual(storage.list_packets(self.root), [])
                if target == directory:
                    with self.assertRaisesRegex(ValueError, "链接"):
                        storage.base_for(self.root, str(target / "sub"))
                    with self.assertRaisesRegex(ValueError, "链接"):
                        storage.resolve_packet(self.root, ID)

    def test_permission_error_never_falls_back_to_project(self):
        original = Path.lstat
        def deny_home(path, *args, **kwargs):
            if path == self.home:
                raise PermissionError
            return original(path, *args, **kwargs)
        with patch.object(Path, "lstat", deny_home):
            with self.assertRaises(PermissionError):
                storage.base_for(self.root)
            with self.assertRaisesRegex(ValueError, "权限"):
                storage.list_packets(self.root)
        with patch.dict(os.environ, CODEX_HOME=str(self.root)), self.assertRaisesRegex(ValueError, "项目"):
            storage.list_packets(self.root)
        self.assertFalse(self.legacy.exists())
        self.assertFalse(self.home.exists())

    def test_links_are_not_followed(self):
        foreign = self.packet(storage.base_for(self.other))
        try:
            self.legacy.symlink_to(foreign.parent, target_is_directory=True)
        except (NotImplementedError, OSError):
            # Windows can create local directory junctions without symlink privileges.
            if os.name != "nt":
                self.skipTest("Creating symlinks is not supported here")
            try:
                import _winapi
                _winapi.CreateJunction(str(foreign.parent), str(self.legacy))
                self.base.mkdir()
                _winapi.CreateJunction(str(foreign), str(self.base / ID))
            except (ImportError, AttributeError, OSError):
                self.skipTest("Creating directory junctions is not supported here")
        else:
            self.base.mkdir()
            (self.base / ID).symlink_to(foreign, target_is_directory=True)
            (self.base / OLD).mkdir()
            (self.base / OLD / "packet.json").symlink_to(foreign / "packet.json")
        self.assertEqual(storage.list_packets(self.root), [])
        for ref in (ID, "handoff/" + ID):
            with self.assertRaisesRegex(ValueError, "链接"):
                storage.resolve_packet(self.root, ref)
        for path in ("handoff", "handoff/../sub", str(self.base / ID / "sub")):
            with self.assertRaisesRegex(ValueError, "链接"):
                storage.base_for(self.root, path)
        with patch.dict(os.environ, CODEX_HOME=str(self.base / ID)), self.assertRaises(ValueError):
            storage.base_for(self.root)


if __name__ == "__main__":
    unittest.main()
