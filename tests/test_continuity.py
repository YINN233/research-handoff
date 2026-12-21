"""End-to-end v3 CLI tests with isolated synthetic projects, packets and jobs."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

if __package__:
    from . import test_relay as fixture
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_relay as fixture


CARD = "09_CONTINUITY.json"
LOG = "合成运行状态.log"
JOB = "synthetic-job-17"
PLAN = "保留逐种子计数"
PROGRESS = "第 2 行 hits 已复核"
NEXT = "只读核对分母来源"
LIMIT = "不允许启动新作业"
DONE = "不重复生成基线"


def save_card(folder, data):
    (folder / CARD).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def card(folder, choice="A", paths=None):
    data = json.loads((folder / CARD).read_text(encoding="utf-8"))
    data.update(last_verified=PROGRESS, next_step=NEXT, limits=LIMIT, do_not_repeat=[DONE])
    if paths is not None:
        data["jobs"] = [dict(id=JOB, status="running", as_of="2026-01-02T10:00:00Z",
                             check="只读确认合成队列状态", paths=paths)]
    data["decisions"]["items"] = [dict(
        id="metric", question="如何呈现计数", confirmed=dict(choice=PLAN, source="合成记录 U1"),
        proposal=dict(choice=choice, basis="样表第 2 行缺分母", workload="约半小时",
                      compute="无需训练", loss="无法直接比较旧表", reuse="保留全部原始计数",
                      benefit="单列缺失项"))]
    save_card(folder, data)
    return data


def snapshot(root):
    return {p.relative_to(root): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


class ContinuityTest(fixture.RelayCase):
    def test_seventh_decision_detail_is_verified_and_blind_review_stays_independent(self):
        p = self.new()
        data = card(p)
        rows = data["decisions"]["items"]
        rows.extend(dict(id=f"key{i}", question=f"问题{i}", confirmed=dict(
            choice=f"保留{i}", source="合成原话 U1"), proposal=None) for i in range(2, 7))
        rows.append(dict(id="budget", question="算力", confirmed=dict(
            choice="原预算", source="原话 U1"), proposal=None, rationale="不增加费用",
            alternatives=[dict(choice="改跑三轮", status="user_rejected",
                               reason="超出现有配额", source="原话 U1", reopen="用户追加额度")]))
        save_card(p, data)
        self.seal(p)
        before = snapshot(self.root.parent)
        preview = self.cli("resume", p)
        self.assertIn("budget", preview)
        self.assertNotIn("超出现有配额", preview)
        details = self.cli("resume", p, "--decision", "BUDGET")
        blind = self.cli("first", p)
        for item in ("不增加费用", "改跑三轮", "超出现有配额", "用户追加额度", "原话 U1"):
            self.assertIn(item, details)
            self.assertNotIn(item, blind)
        self.assertNotIn(PLAN, details)
        self.cli("resume", p, "--decision", "missing", ok=False)
        self.cli("resume", p, "--coverage", "--decision", "budget", ok=False)
        self.assertEqual(snapshot(self.root.parent), before)
        self.result.write_bytes(b"changed")
        for options in (("--decision", "budget"), ("--coverage",)):
            refused = self.cli("resume", p, *options, ok=False)
            self.assertNotIn("超出现有配额", refused)
            self.assertNotIn(PROGRESS, refused)

    def test_five_linked_packets_preserve_a_warning_after_a_missing_decision(self):
        parent = None
        for stage in range(5):
            p = self.new("--mode", "quick", *(("--previous", parent) if parent else ()))
            data = card(p, ["A", "A", "B", "B", "A"][stage])
            if stage == 0:
                data["decisions"]["items"].append(dict(
                    id="budget", question="追加费用", confirmed=None, proposal=None,
                    alternatives=[dict(choice="追加算力", status="user_rejected",
                                       reason="费用重复", source="首版 U1")]))
                save_card(p, data)
            if stage == 1:
                data["decisions"]["items"].clear()
                save_card(p, data)
            self.seal(p)
            parent = p.name
        out = self.cli("resume", parent)
        self.assertIn("5 版", out)
        self.assertIn("遗漏用户确认", out)
        self.assertIn('"A" → "B" → "A"', out)
        focused = self.cli("resume", parent, "--decision", "metric")
        self.assertIn('"A" → "B" → "A"', focused)
        self.assertNotIn("追加算力", focused)
        old = self.cli("resume", parent, "--decision", "budget")
        self.assertIn("费用重复", old)
        self.assertIn("本版未列出", old)
        self.assertNotIn(PLAN, old)
        self.assertNotIn("反复", self.cli("first", p))

    @unittest.skipUnless(shutil.which("git"), "Git unavailable")
    def test_registered_repository_is_checked_separately_and_hides_its_name_in_first(self):
        repo = self.root / "work" / "独立源码"
        repo.mkdir(parents=True)
        def git(*args):
            return subprocess.check_output(["git", "--no-optional-locks", "-c", "user.name=Test",
                                            "-c", "user.email=test@example.invalid", *args],
                                           cwd=repo, env=self.env, timeout=15)
        git("init", "-q")
        git("commit", "--allow-empty", "-qm", "base")
        sha = git("rev-parse", "HEAD").decode("ascii").strip()
        rel = repo.relative_to(self.root).as_posix()
        self.cli("new", "--repo", "../outside", ok=False)
        p = self.new("--mode", "standard", "--repo", rel)
        self.assertIn(p.name, self.cli("list"))
        active = rel + "/updates.log"
        self.cli("live", p, "--paths", active)
        card(p, paths=[active])
        self.seal(p)
        manifest = self.read(p)
        self.assertEqual(manifest["repositories"][rel]["head"], sha)
        (repo / "updates.log").write_text("event", encoding="utf-8")
        out = self.cli("resume", p)
        self.assertIn(rel, out)
        self.assertIn(sha[:8], out)
        self.assertNotIn(rel, self.cli("first", p))
        (repo / "new.txt").write_text("edit", encoding="utf-8")
        self.assertNotIn(PROGRESS, self.cli("resume", p, ok=False))
        self.assertNotIn(rel, self.cli("first", p, ok=False))
        changed = self.new("--repo", rel)
        git("commit", "--allow-empty", "-qm", "next")
        self.assertIn("HEAD", self.seal(changed, ok=False))
        self.assertFalse(self.read(changed)["sealed"])
        self.assertIn("HEAD", self.cli("check", p, ok=False))
        del manifest["repositories"]
        self.replace(p, manifest)
        self.cli("resume", p, ok=False)

    @unittest.skipUnless(shutil.which("git"), "Git unavailable")
    def test_git_job_keeps_writing_without_index_or_project_edits(self):
        def git(*args):
            return subprocess.check_output(["git","--no-optional-locks",*args],
                                           cwd=self.root,env=self.env,timeout=15)
        git("init","-q")
        git("add","--",fixture.SCORE)
        (self.root/"draft.md").write_text("uncommitted",encoding="utf-8")
        log=self.root/LOG
        log.write_bytes(b"1\n")
        before=git("status","--porcelain")
        index=(self.root/".git"/"index").read_bytes()
        files={p.name:p.read_bytes() for p in self.root.iterdir() if p.is_file()}
        p=self.new()
        self.cli("live",p.name,"--paths",LOG)
        card(p,paths=[LOG])
        with log.open("ab") as writer:
            writer.write(b"2\n")
            writer.flush()
            self.seal(p)
            writer.write(b"3\n")
            writer.flush()
            self.assertIn("增长",self.cli("resume",p.name))
            self.cli("first",p.name)
        self.assertEqual(index,(self.root/".git"/"index").read_bytes())
        self.assertEqual(before,git("status","--porcelain"))
        files[LOG]+=b"2\n3\n"
        self.assertEqual(files,{f.name:f.read_bytes() for f in self.root.iterdir() if f.is_file()})
        self.assertFalse((self.root/"handoff").exists())
        (self.root/"draft.md").write_text("different",encoding="utf-8")
        self.assertNotIn(PROGRESS,self.cli("resume",p.name,ok=False))

    def test_v2_packet_without_card_still_opens_for_review(self):
        p=self.new("--base","handoff")
        self.seal(p)
        manifest=self.read(p)
        manifest["schema"]="research-handoff/2"
        for key in ("live","project_id","takeover","parent"):
            manifest.pop(key)
        (p/CARD).unlink()
        manifest["documents"].pop(CARD)
        self.replace(p,manifest)
        legacy="handoff/"+p.name
        self.assertIn(legacy,self.cli("list"))
        self.assertIn(fixture.INTENT,self.cli("first",legacy))
        self.assertIn("first",self.cli("resume",legacy,ok=False))

    def version(self, choice, previous=None):
        args = ("--previous", previous) if previous is not None else ()
        p = self.new("--mode", "quick", *args)
        card(p, choice)
        self.seal(p)
        return p

    def test_takeover_is_independent_of_depth(self):
        for value, label, command in ((None, "连续接手", "resume"), ("resume", "连续接手", "resume"),
                                      ("review", "独立复核", "first"), ("reassess", "深度重审", "first")):
            with self.subTest(takeover=value):
                args = ("--takeover", value) if value else ()
                p = self.new("--mode", "standard", *args)
                m = self.read(p)
                self.assertEqual((m["takeover"], m["mode"]), (value or "resume", "standard"))
                prompt = (p / "NEXT_SESSION_PROMPT.md").read_text(encoding="utf-8")
                self.assertIn(p.name, prompt)
                for text in (prompt, (p / "START_HERE.md").read_text(encoding="utf-8")):
                    self.assertIn(label, text)
                    self.assertIn(command, text)
        self.cli("new", "--takeover", "unexpected", ok=False)

    def test_resume_reports_progress_and_growing_log_without_mutating_or_leaking(self):
        log = self.root / LOG
        log.write_bytes(b"synthetic phase 1\n")
        p = self.new()
        self.cli("live", p.name, "--paths", LOG)
        card(p, paths=[LOG])
        self.seal(p)
        m = self.read(p)
        self.assertNotIn(LOG, m["evidence"])
        self.assertIn(LOG, m["live"])
        self.assertIn(CARD, m["documents"])
        with log.open("ab") as stream:
            stream.write(b"UNTRUSTED_LOG_BODY\n")
        before = snapshot(self.root.parent)
        output = self.cli("resume", p.name)
        for text in (PROGRESS, NEXT, LIMIT, DONE, PLAN, JOB, "running", LOG, "增长", "授权"):
            self.assertIn(text, output)
        self.assertNotIn("UNTRUSTED_LOG_BODY", output)
        blind = self.cli("first", p.name)
        self.assertIn(fixture.INTENT, blind)
        for text in (CARD, PROGRESS, NEXT, LIMIT, DONE, PLAN, JOB, LOG, "UNTRUSTED_LOG_BODY"):
            self.assertNotIn(text, blind)
        self.assertEqual(before, snapshot(self.root.parent))

    def test_resume_rejects_draft_and_snapshot(self):
        draft = self.new("--mode", "quick")
        card(draft)
        refused = self.cli("resume", draft.name, ok=False)
        self.assertIn("封存", refused)
        self.assertNotIn(PROGRESS, refused)
        self.cli("new", "--previous", draft.name, ok=False)
        point = self.new("--mode", "snapshot")
        self.seal(point)
        self.assertIn("快照", self.cli("resume", point.name, ok=False))

    def test_changed_stable_evidence_or_card_blocks_display(self):
        p = self.version("A")
        original = self.result.read_bytes()
        self.result.write_bytes(original.replace(b",10", b",11"))
        refused = self.cli("resume", p.name, ok=False)
        self.assertIn(fixture.SCORE, refused)
        self.assertNotIn(PROGRESS, refused)
        self.result.write_bytes(original)
        card(p, "B")
        for action in ("resume", "first"):
            refused = self.cli(action, p.name, ok=False)
            self.assertIn(CARD, refused)
            self.assertNotIn(PROGRESS, refused)

    def test_live_and_pinned_evidence_are_mutually_exclusive(self):
        p = self.new()  # SCORE is already pinned.
        (self.root / LOG).write_bytes(b"progress")
        before = self.read(p)
        self.assertIn("同时", self.cli("live", p, "--paths", LOG, fixture.SCORE, ok=False))
        self.assertEqual(self.read(p), before)
        self.cli("live", p, "--paths", LOG)
        card(p, paths=[LOG])
        before = self.read(p)
        self.assertIn("同时", self.cli("pin", p, "--evidence", "./" + LOG, ok=False))
        self.assertIn("同时", self.seal(p, fixture.SCORE, LOG, ok=False))
        self.assertEqual(self.read(p), before)
        self.seal(p)
        self.cli("live", p, "--paths", LOG, ok=False)

    def test_seal_requires_complete_card_and_job_coverage(self):
        p = self.new("--mode", "quick")
        self.cli("live", p, "--paths", LOG)
        data = card(p, paths=[LOG])
        for label, change in (
                ("missing limit", lambda d: d.pop("limits")),
                ("missing job", lambda d: d.update(jobs=[])),
                ("unregistered path", lambda d: d["jobs"][0]["paths"].append("other.log")),
                ("duplicate job", lambda d: d["jobs"].append(d["jobs"][0])),
                ("unknown state", lambda d: d["jobs"][0].update(status="completed")),
                ("missing cost", lambda d: d["decisions"]["items"][0]["proposal"].pop("compute"))):
            with self.subTest(case=label):
                broken = deepcopy(data)
                change(broken)
                save_card(p, broken)
                self.seal(p, ok=False)
                self.assertIsNone(self.read(p)["sealed"])
        save_card(p, data)
        self.seal(p)

    def test_timeline_compares_only_named_distinct_verified_versions(self):
        a, b, c = [self.version(choice) for choice in "ABA"]
        self.assertNotIn("反复", self.cli("resume", c.name))
        report = self.cli("timeline", a.name, b.name, c.name)
        self.assertIn("反复", report)
        self.assertIn('"A" → "B" → "A"', report)
        self.assertNotIn("反复", self.cli("timeline", a.name, c.name))
        self.cli("timeline", a.name, a, ok=False)
        self.cli("timeline", a.name, ok=False)
        card(b, "C")
        self.cli("timeline", a.name, b.name, c.name, ok=False)

    def test_resume_follows_bound_parent_ids_and_rejects_changed_manifest(self):
        a = self.version("A")
        b = self.version("B", a.name)
        c = self.version("A", b.name)
        for prior, current in ((a, b), (b, c)):
            digest = hashlib.sha256((prior / "packet.json").read_bytes()).hexdigest()
            self.assertEqual(self.read(current)["parent"], dict(id=prior.name, sha256=digest))
        report = self.cli("resume", c.name)
        self.assertIn("反复", report)
        self.assertIn('"A" → "B" → "A"', report)
        self.assertNotIn("反复", self.cli("first", c.name))
        with (a / "packet.json").open("ab") as stream:
            stream.write(b" ")
        refused = self.cli("resume", c.name, ok=False)
        self.assertIn("清单", refused)
        self.assertNotIn(PROGRESS, refused)

    def test_previous_path_is_a_note_not_authority_to_open_a_packet(self):
        a = self.version("A")
        b = self.version("B", a.name)
        c = self.version("A", str(b))
        self.assertIsNone(self.read(c)["parent"])
        self.assertNotIn("反复", self.cli("resume", c.name))
        manifest = self.read(c)
        manifest["parent"] = dict(id=str(b), sha256=hashlib.sha256((b / "packet.json").read_bytes()).hexdigest())
        self.replace(c, manifest)
        self.assertNotIn(PROGRESS, self.cli("resume", c.name, ok=False))

    def test_explicit_path_cannot_bypass_project_identity(self):
        p = self.version("A")
        other = self.root.parent / "另一合成项目"
        other.mkdir()
        (other / fixture.SCORE).write_bytes(self.result.read_bytes())
        with patch.object(self, "root", other):
            for action in ("resume", "first", "check"):
                rejected = self.cli(action, p, ok=False)
                self.assertIn("项目", rejected)
                self.assertNotIn(PROGRESS, rejected)


if __name__ == "__main__":
    unittest.main()
