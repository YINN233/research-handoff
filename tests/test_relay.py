"""Run with python -X utf8 tests/test_relay.py -v. Synthetic projects only."""
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
CLI = HERE.parent / "scripts" / "relay.py"
THREAD = "10101010-2020-4030-8040-505050505050"
SCORE = "数据 样本.csv"
TRACE = "08_TRACE.json"
INTENT = "01_USER_INTENT.md"
JUDGMENT = "05_PREVIOUS_JUDGMENTS.md"
AUDIT = "07_HANDOFF_AUDIT.md"
AUDIT_TEXT = """[INPUT] 只给审阅者原始要求和合成样本。
[CHECK] 独立读取种子 11 的原始命中数。
[ACTION] 确认原始计数，保留分母未知的说明。
[LIMIT] 单个种子无法验证跨种子表现。
"""


class RelayCase(unittest.TestCase):
    """Shared CLI harness. The synthetic home lives outside the project under test."""

    def setUp(self):
        sandbox = TemporaryDirectory(dir=HERE, prefix="relay-test-")
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name) / "模拟 project"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items()
                    if not k.upper().startswith(("GIT_", "CODEX_"))}
        home = self.root.parent / "模拟 Codex"
        self.session = home / "sessions" / "2026" / f"rollout-sample-{THREAD}.jsonl"
        self.session.parent.mkdir(parents=True)
        self.append("session_meta", id=THREAD)
        self.append("event_msg", type="user_message", message="核实种子 11 的命中数。")
        self.env.update(CODEX_HOME=str(home), CODEX_THREAD_ID=THREAD,
                        GIT_CEILING_DIRECTORIES=str(self.root.parent),
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_TERMINAL_PROMPT="0")
        self.result = self.root / SCORE
        self.result.write_bytes(b"seed,hits\n11,10\n")

    def append(self, kind, **payload):
        with self.session.open("a", encoding="utf-8") as f:
            f.write(json.dumps(dict(type=kind, payload=payload), ensure_ascii=False) + "\n")

    def cli(self, *args, ok=True):
        r = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(CLI),
                            *map(str, args)], cwd=self.root, env=self.env,
                           timeout=25, capture_output=True, encoding="utf-8")
        msg = r.stdout + r.stderr
        self.assertNotIn("Traceback", msg)
        self.assertEqual(r.returncode == 0, ok, f"{args!r} exit={r.returncode} {msg}")
        return msg.strip()

    def new(self, *args, fill=True, pin=True):
        folder = Path(self.cli("new", *args).splitlines()[-1])
        if "--base" in args:
            self.assertTrue(folder.resolve().is_relative_to(self.root))
        else:
            store=Path(self.env["CODEX_HOME"])/"research-handoff-packets"
            self.assertTrue(folder.resolve().is_relative_to(store))
            self.assertFalse(folder.resolve().is_relative_to(self.root))
        self.assertTrue((folder / "packet.json").is_file())
        if fill:
            bodies = {
                INTENT: "U1 核实种子 11 的命中数。",
                "02_PROJECT_STATE.md": f"只读核对 {SCORE}，本次没有新运行。",
                "03_EXPERIMENT_EVIDENCE.md": f"U1 对应 {SCORE} 第 2 行，种子 11，命中 10 次。",
                "04_RESEARCH_HISTORY.md": "仅核对计数，未讨论扩大样本。",
                JUDGMENT: "C1 对应 U1，原始计数为 10，缺失分母。",
                "06_OPEN_QUESTIONS.md": "若需计算比例，应先查明总查询数。",
                AUDIT: AUDIT_TEXT,
            }
            for p in folder.glob("*.md"):
                text = p.read_text(encoding="utf-8")
                if "【待填写】" in text:
                    body = bodies.get(p.name, f"合成样本记录，证据为 {SCORE}。")
                    p.write_text(f"# {p.stem}\n\n{body}\n",
                                 encoding="utf-8")
            card = folder / "09_CONTINUITY.json"
            if card.exists():
                data=json.loads(card.read_text(encoding="utf-8"))
                data.update(last_verified="种子 11 的计数已核对",next_step="仅核对分母",limits="只核实，不启动作业")
                card.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
            if (folder / TRACE).exists():
                lines = self.read(folder)["history"]["users"]
                goal = dict(id="U1", lines=lines[:1], state="active",
                            source="模拟用户发言第 2 行，核实种子 11 的命中数")
                if not lines:
                    goal["external"] = "合成测试的已授权要求说明"
                claim = dict(id="C1", goals=["U1"], state="supported",
                             files=[SCORE], basis="种子 11 的命中数取自第 2 行 hits 列")
                self.write_trace(folder, dict(goals=[goal], excluded=[], claims=[claim],
                                              review="复读原始计数列", limits="分母与其他种子缺失"))
                if pin:
                    self.cli("pin", folder, "--evidence", SCORE)
        return folder

    @staticmethod
    def trace(folder):
        return json.loads((folder / TRACE).read_text(encoding="utf-8"))

    @staticmethod
    def write_trace(folder, data):
        (folder / TRACE).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def read(folder):
        return json.loads((folder / "packet.json").read_text(encoding="utf-8-sig"))

    @staticmethod
    def replace(folder, data):
        (folder / "packet.json").write_text(json.dumps(data), encoding="utf-8")

    def seal(self, folder, *evidence, ok=True):
        return self.cli("seal", folder, "--audit", "self-only",
                        "--evidence", *(evidence or [SCORE]), ok=ok)


class RelayTests(RelayCase):
    def test_long_packet_path_supports_atomic_manifest_updates(self):
        # A realistic Windows path where all public filenames fit under MAX_PATH.
        parent = self.root / ("p" * max(1, 192 - len(str(self.root))))
        p = self.new("--mode", "standard", "--base", str(parent))
        self.seal(p)
        self.cli("resume", p)
        self.assertEqual({f.name for f in p.iterdir()}, set(self.read(p)["documents"]) | {"packet.json"})

    def test_default_non_git_roundtrip(self):
        folder = self.new()
        draft = self.read(folder)
        self.assertEqual((draft["kind"], draft["mode"]), ("research", "deep"))
        self.assertIsNone(draft["head"])
        self.assertEqual(draft["thread"], THREAD)
        self.assertEqual(draft["schema"], "research-handoff/3")
        self.assertEqual(draft["history"]["users"], [2])
        self.assertEqual(draft["history"]["through"], 2)
        self.assertIsNone(draft["sealed"])
        self.assertIn(folder.name, (folder / "NEXT_SESSION_PROMPT.md").read_text("utf-8"))
        self.seal(folder)
        m = self.read(folder)
        self.assertTrue(m["sealed"])
        self.assertEqual(m["audit"], "self-only")
        self.assertEqual(len(m["documents"]), 11)
        self.assertIn("09_CONTINUITY.json",m["documents"])
        self.assertIn(TRACE, m["documents"])
        self.assertEqual(draft["pinned"], m["evidence"])
        for name, digest in m["documents"].items():
            self.assertEqual(digest, hashlib.sha256((folder / name).read_bytes()).hexdigest())
        raw = self.result.read_bytes()
        self.assertEqual(m["evidence"][SCORE]["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(m["evidence"][SCORE]["bytes"], len(raw))
        self.cli("check", folder)
        self.assertEqual(self.read(folder), m)

    def test_duplicate_new_versions_and_immutable_seal(self):
        folder = self.new("--kind", "dev")
        self.seal(folder)
        before = {f.name: f.read_bytes() for f in folder.iterdir()}
        self.seal(folder, ok=False)
        newer = self.new("--kind", "dev", "--previous", folder.name)
        self.assertNotEqual(folder, newer)
        self.assertEqual(self.read(newer)["previous"], folder.name)
        self.assertEqual(self.read(newer)["mode"], "standard")
        self.assertEqual(before, {f.name: f.read_bytes() for f in folder.iterdir()})

    def test_snapshot_and_missing_evidence_reason(self):
        p = self.new("--mode", "snapshot", "--base", "阶段 记录")
        self.assertEqual({f.name for f in p.iterdir()}, {"packet.json", "SNAPSHOT.md"})
        self.cli("seal", p, "--no-evidence", "实验尚未开始")
        m = self.read(p)
        self.assertEqual(m["unavailable"], "实验尚未开始")
        self.assertEqual(set(m["documents"]), {"SNAPSHOT.md"})
        self.assertIn("未登记", self.cli("check", p))

    def test_draft_empty_placeholder_and_secret_rejected(self):
        p = self.new("--mode", "snapshot", fill=False)
        m = self.read(p)
        self.cli("check", p, ok=False)
        self.seal(p, ok=False)
        for body in (" ", "# 只有标题\n", "Authorization: Bearer " + "Z" * 20):
            (p / "SNAPSHOT.md").write_text(body, encoding="utf-8")
            self.seal(p, ok=False)
            self.assertEqual(m, self.read(p))

    def test_mode_audit_and_evidence_requirements(self):
        self.env["CODEX_THREAD_ID"] = "malformed"
        p = self.new(pin=False)
        self.assertIsNone(self.read(p)["thread"])
        self.cli("seal", p, "--evidence", SCORE, ok=False)
        self.cli("seal", p, "--audit", "independent", ok=False)
        self.cli("seal", p, "--audit", "independent",
                 "--evidence", SCORE, "--no-evidence", "无", ok=False)
        self.assertIsNone(self.read(p)["sealed"])
        self.assertIn("pin", self.cli("seal", p, "--audit", "independent",
                                      "--evidence", SCORE, ok=False))
        self.cli("pin", p, "--evidence", SCORE)
        self.cli("seal", p, "--evidence", SCORE, ok=False)
        self.cli("seal", p, "--audit", "independent", "--evidence", SCORE)
        self.assertEqual(self.read(p)["audit"], "independent")

    def test_whitespace_is_not_a_reason(self):
        p = self.new("--mode", "snapshot")
        self.cli("seal", p, "--no-evidence", "  ", ok=False)

    def test_git_not_installed_and_equivalent_repeated_paths(self):
        self.env["PATH"] = str(self.root)
        p = self.new("--kind", "study")
        self.seal(p, SCORE, "./" + SCORE)
        m = self.read(p)
        self.assertIsNone(m["head_at_seal"])
        self.assertEqual(list(m["evidence"]), [SCORE])
        self.cli("check", p)

    def test_quick_evidence_content_and_document_changes(self):
        p = self.new("--kind", "study", "--mode", "quick")
        other = self.root / "other.log"
        other.write_bytes(b"test")
        self.seal(p, SCORE, other.name)
        self.cli("check", p)
        self.result.write_bytes(self.result.read_bytes().replace(b",10", b",99"))
        other.unlink()
        (p / "01_USER_INTENT.md").unlink()
        (p / "START_HERE.md").write_bytes(b"different")
        msg = self.cli("check", p, ok=False)
        for name in (SCORE, other.name, "01_USER_INTENT.md", "START_HERE.md"):
            self.assertIn(name, msg)

    def test_evidence_boundaries_and_no_partial_seal(self):
        p = self.new("--mode", "snapshot", "--base", "handoff")
        m = self.read(p)
        (self.root.parent / "outside.csv").write_bytes(b"unrelated")
        (self.root / ".env").write_bytes(b"synthetic")
        for rel in ("../outside.csv", str(self.result), ".env", "missing.csv",
                    ".", str((p / "SNAPSHOT.md").relative_to(self.root))):
            with self.subTest(rel=rel):
                self.seal(p, SCORE, rel, ok=False)
                self.assertEqual(self.read(p), m)
        self.seal(p)
        self.cli("check", p)

    def test_check_rejects_escaped_evidence_even_with_matching_hash(self):
        p = self.new("--mode", "snapshot")
        self.seal(p)
        m = self.read(p)
        (self.root.parent / "outside.csv").write_bytes(self.result.read_bytes())
        m["evidence"]["../outside.csv"] = m["evidence"].pop(SCORE)
        self.replace(p, m)
        self.cli("check", p, ok=False)

    def test_symlink_boundary_if_supported(self):
        p = self.new("--mode", "snapshot")
        for target in (self.root.parent / "outside.csv", self.root / ".env"):
            target.write_bytes(b"synthetic")
            alias = self.root / (target.stem + "-alias.txt")
            try:
                alias.symlink_to(target)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlink unavailable: {exc.strerror if isinstance(exc, OSError) else exc}")
            self.seal(p, alias.name, ok=False)

    def test_resolved_aliases_with_simulated_symlink(self):
        with patch.object(sys, "path", list(sys.path)):
            safe_file = runpy.run_path(str(CLI))["safe_file"]
        for target in (self.root.parent / "outside.csv", self.root / ".env"):
            target.write_bytes(b"synthetic")
            (self.root / "alias.csv").write_bytes(b"synthetic")
            with patch.object(Path, "resolve", return_value=target):
                with self.assertRaises(ValueError):
                    safe_file(self.root, "alias.csv")

    def test_simulated_hardlink_and_reparse_point(self):
        # Keep both guards covered even on machines that cannot create links.
        with patch.object(sys, "path", list(sys.path)):
            safe_file = runpy.run_path(str(CLI))["safe_file"]
        original_stat = Path.stat
        for nlink, attrs in ((2, 0), (1, 0x400)):
            def fake_stat(path, *args, **kw):
                real = original_stat(path, *args, **kw)
                if path == self.result:
                    return SimpleNamespace(st_mode=real.st_mode, st_nlink=nlink,
                                           st_file_attributes=attrs)
                return real
            with self.subTest(nlink=nlink, attrs=attrs), patch.object(Path, "stat", fake_stat):
                with self.assertRaises(ValueError):
                    safe_file(self.root, SCORE)

    def test_hardlink_boundary(self):
        p = self.new("--mode", "snapshot")
        target = self.root.parent / "outside.csv"
        target.write_bytes(b"synthetic")
        alias = self.root / "alias.csv"
        try:
            alias.hardlink_to(target)
        except (PermissionError, NotImplementedError) as exc:
            self.skipTest(f"hardlink unavailable: {exc.strerror if isinstance(exc, OSError) else exc}")
        self.seal(p, alias.name, ok=False)
        self.assertIsNone(self.read(p)["sealed"])

    def test_malformed_manifests(self):
        p = self.new("--mode", "snapshot")
        self.seal(p)
        m = self.read(p)
        (p / "packet.json").write_bytes(b"{")
        self.cli("check", p, ok=False)
        for bad in ([], {}, dict(m, schema="unknown"), dict(m, mode="unknown"),
                    dict(m, evidence=[]), dict(m, documents={}),
                    dict(m, evidence={SCORE: {}})):
            with self.subTest(fields=str(bad)[:60]):
                self.replace(p, bad)
                self.cli("check", p, ok=False)

    @unittest.skipUnless(shutil.which("git"), "git unavailable")
    def test_git_change_before_and_after_seal(self):
        def git(*args):
            return subprocess.run(
                ["git", "-c", "user.name=Synthetic", "-c", "user.email=test@example.invalid",
                 *args], cwd=self.root, env=self.env, check=True,
                timeout=25, capture_output=True).stdout.decode("ascii").strip()
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "initial")
        first = git("rev-parse", "HEAD")
        pending = self.new()
        sealed = self.new()
        self.assertEqual(self.read(pending)["head"], first)
        self.seal(sealed)
        self.cli("check", sealed)
        git("commit", "-q", "--allow-empty", "-m", "next")
        self.assertIn("HEAD", self.seal(pending, ok=False))
        self.assertIsNone(self.read(pending)["sealed"])
        self.assertIn("HEAD", self.cli("check", sealed, ok=False))


if __name__ == "__main__":
    unittest.main()
