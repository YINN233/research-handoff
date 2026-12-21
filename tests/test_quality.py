"""End-to-end synthetic handoff regressions. No real sessions or projects are used."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import runpy
import sys
import unittest

if __package__:
    from . import test_relay as fixture
else:
    # Also allow python -I -B -S -X utf8 tests/test_quality.py.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_relay as fixture


SCORE = fixture.SCORE
TRACE = fixture.TRACE
INTENT = fixture.INTENT
AUDIT = fixture.AUDIT
JUDGMENT = fixture.JUDGMENT
SECRET = "OLD_VERDICT_DO_NOT_SHOW"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def add_goal(folder, trace, uid, line, text, replaces=None):
    if replaces:
        prior = next(g for g in trace["goals"] if g["id"] == replaces)
        prior.update(state="replaced", by=uid)
    trace["goals"].append(dict(id=uid, state="active", lines=[line],
                               source=f"原话第 {line} 行，{text}"))
    with (folder / INTENT).open("a", encoding="utf-8") as f:
        f.write(f"\n{uid} 用户第 {line} 行，{text}\n")


class HandoffQuality(fixture.RelayCase):
    def test_coverage_exposes_trace_gaps_without_reprinting_history_or_biasing_first(self):
        self.append("event_msg", type="user_message", message="补充核对，预算待定。")
        self.append("event_msg", type="user_message", message="术语解释。")
        p = self.new()
        data = self.trace(p)
        self.assertEqual(self.read(p)["history"]["users"], [2, 3, 4])
        data["goals"].extend([
            dict(id="U2", source="第 3 行", state="open", lines=[3]),
            dict(id="U3", source="第 2 行", state="replaced", by="U1", lines=[2]),
            dict(id="U4", source="第 3 行", state="rejected", lines=[3])])
        data["excluded"].append(dict(lines=[4], why="没有变更任务"))
        data["claims"].extend([
            dict(id="C2", state="unknown", goals=["U2"], files=[], basis=SECRET),
            dict(id="C3", state="conflict", goals=["U1"], files=[SCORE], basis=SECRET)])
        data["limits"] = "尚无第二组观测"
        self.write_trace(p, data)
        with (p / INTENT).open("a", encoding="utf-8") as f:
            f.write("U2 预算待定，U3 已修订，U4 决定排除")
        with (p / JUDGMENT).open("a", encoding="utf-8") as f:
            f.write("C2 C3 " + SECRET)
        self.seal(p)
        summary = self.cli("resume", p)
        report = self.cli("resume", p, "--coverage")
        first = self.cli("first", p)
        for value in ("可见 3", "关联 2", "排除 1", "待确认 1", "冲突 1", "未知 1"):
            self.assertIn(value, summary)
            self.assertIn(value, report)
        for value in ("U3 → U1", "C2", "C3", "尚无第二组观测", "无文件", "第 4 行"):
            self.assertIn(value, report)
            self.assertNotIn(value, first)
        for output in (summary, report, first):
            self.assertNotIn(SECRET, output)
            self.assertNotIn("术语解释", output)
        (p / TRACE).write_bytes(b"{}")
        self.assertNotIn("尚无第二组观测", self.cli("resume", p, "--coverage", ok=False))

    def test_coverage_distinguishes_missing_sources_and_non_deep_packets(self):
        p = self.new("--sources-only", "仅合成文件")
        self.seal(p)
        report = self.cli("resume", p, "--coverage")
        self.assertIn("仅合成文件", report)
        self.assertNotIn("可见 0", report)
        standard = self.new("--mode", "standard")
        self.seal(standard)
        self.assertIn("深度", self.cli("resume", standard, "--coverage", ok=False))
        self.assertNotIn("可见 0", self.cli("resume", standard))

    def test_v1_sealed_deep_is_readable_without_v2_files(self):
        # Reconstruct a sealed legacy packet independently of the v2 writer.
        p = self.root / "legacy"
        p.mkdir()
        names = ["START_HERE.md", INTENT, "02_PROJECT_STATE.md", "03_EXPERIMENT_EVIDENCE.md",
                 "04_RESEARCH_HISTORY.md", JUDGMENT, "06_OPEN_QUESTIONS.md", AUDIT,
                 "NEXT_SESSION_PROMPT.md"]
        for i, name in enumerate(names):
            text = SECRET if i >= 4 else f"旧版材料 {i}"
            (p / name).write_text(text, encoding="utf-8")
        manifest = dict(schema="research-handoff/1", kind="research", mode="deep",
                        thread=fixture.THREAD, previous=None, head=None, head_at_seal=None,
                        created="2026-01-02T10:00:00+00:00", sealed="2026-01-02T10:10:00+00:00",
                        audit="self-only", unavailable=None, documents={n: digest(p / n) for n in names},
                        evidence={SCORE: dict(bytes=self.result.stat().st_size, sha256=digest(self.result))})
        self.replace(p, manifest)
        self.assertIn("v1", self.cli("check", p))
        first = self.cli("first", p)
        self.assertIn("旧版材料 3", first)
        self.assertNotIn(SECRET, first)
        self.assertEqual(self.read(p), manifest)
        self.assertFalse((p / TRACE).exists())
        self.result.write_bytes(b"seed,hits\n11,99\n")
        self.assertIn(SCORE, self.cli("check", p, ok=False))

    def test_user_correction_requires_refresh_then_mapping(self):
        self.append("response_item", type="message", role="user",
                    content=[dict(type="input_text", text="核实种子 11 的命中数。")])
        self.append("response_item", type="message", role="assistant", phase="final_answer",
                    content=[dict(type="output_text", text=SECRET)])
        p = self.new()
        baseline = self.read(p)
        self.assertEqual(baseline["history"]["users"], [2])  # mirror at line 3
        self.assertEqual(baseline["history"]["through"], 4)
        self.assertNotIn(SECRET, self.cli("scope", p))
        self.assertNotIn(SECRET, json.dumps(baseline))
        amendment = "更正，改核实种子 23，仍只读。"
        self.append("response_item", type="message", role="user",
                    content=[dict(type="input_text", text=amendment)])
        self.assertIn("refresh", self.seal(p, ok=False))
        self.assertEqual(self.read(p), baseline)
        self.env["CODEX_THREAD_ID"] = "11111111-2222-4333-8444-555555555555"
        self.cli("refresh", p, ok=False)
        self.assertEqual(self.read(p), baseline)
        self.env["CODEX_THREAD_ID"] = fixture.THREAD
        self.assertIn("[5]", self.cli("refresh", p))
        self.assertEqual(self.read(p)["history"]["users"], [2, 5])
        self.assertIn("未核对", self.seal(p, ok=False))
        t = self.trace(p)
        add_goal(p, t, "U2", 5, amendment, replaces="U1")
        t["claims"][0].update(goals=["U2"], state="unknown", basis="种子 23 还没有原始记录")
        (p / JUDGMENT).write_text("C1 依据 U2，种子 23 的结果未知。", encoding="utf-8")
        self.write_trace(p, t)
        self.append("response_item", type="message", role="assistant", phase="commentary",
                    content=[dict(type="output_text", text="已读到最新修订。")])
        self.seal(p)
        self.assertIn(amendment, self.cli("first", p))
        self.cli("refresh", p, ok=False)

    def test_same_line_same_size_user_rewrite_invalidates_review(self):
        p = self.new()
        draft = self.read(p)
        self.assertRegex(draft["history"]["users_digest"], r"^[a-f0-9]{64}$")
        original = self.session.read_bytes()
        rewritten = original.replace(b" 11 ", b" 23 ")
        self.assertNotEqual(original, rewritten)
        self.assertEqual(len(original), len(rewritten))
        self.session.write_bytes(rewritten)
        self.assertIn("改写", self.seal(p, ok=False))
        self.assertIn("改写", self.cli("refresh", p, ok=False))
        self.append("event_msg", type="user_message", message="仍然只读。")
        self.assertIn("改写", self.cli("refresh", p, ok=False))
        self.assertEqual(self.read(p), draft)
        self.session.write_bytes(original)
        self.seal(p)
        self.cli("check", p)

    def test_limited_sources_cannot_support_claim_without_evidence(self):
        p = self.new("--sources-only", "用户只指定合成说明，未提供原始输出。", pin=False)
        draft = self.read(p)
        self.assertEqual(draft["history"]["users"], [])
        self.assertIn("合成说明", draft["history"]["gap"])
        args = ("seal", p, "--audit", "self-only", "--no-evidence", "未提供输出")
        self.cli(*args, ok=False)
        trace = self.trace(p)
        trace["claims"][0].update(files=[])
        self.cli("first", p, ok=False)
        self.write_trace(p, trace)
        self.cli(*args, ok=False)
        trace["claims"][0].update(state="unknown", basis="缺原始结果，无法复算")
        self.write_trace(p, trace)
        (p / JUDGMENT).write_text("C1 对应 U1，结果尚未证实。", encoding="utf-8")
        (p / "03_EXPERIMENT_EVIDENCE.md").write_text("U1 缺原始结果。", encoding="utf-8")
        self.cli(*args)
        report = self.cli("check", p)
        self.assertIn("未登记", report)
        self.assertIn("替代来源", report)
        self.assertIn("缺原始结果", self.cli("first", p))

    def test_pin_recheck_and_immutable_fingerprints(self):
        p = self.new()
        draft = self.read(p)
        self.assertEqual(draft["pinned"][SCORE]["sha256"], digest(self.result))
        self.result.write_bytes(b"seed,hits\n11,19\n")  # same byte count
        self.assertIn("rechecked", self.seal(p, ok=False))
        self.cli("pin", p, "--evidence", SCORE, "--rechecked", "   ", ok=False)
        self.assertEqual(self.read(p), draft)
        note = "重读原始行，命中数从十次修订为十九次。"
        for name in ("03_EXPERIMENT_EVIDENCE.md", JUDGMENT):
            f = p / name
            f.write_text(f.read_text(encoding="utf-8").replace("10", "19"), encoding="utf-8")
        self.cli("pin", p, "--evidence", SCORE, "--rechecked", note)
        cfg = self.root / "method.txt"
        cfg.write_bytes(b"limit=32")
        self.seal(p, SCORE, cfg.name, ok=False)
        self.cli("pin", p, "--evidence", cfg.name)
        self.seal(p, SCORE, ok=False)
        self.cli("seal", p, "--audit", "self-only", "--no-evidence", "跳过证据", ok=False)
        self.cli("seal", p, "--audit", "self-only")
        m = self.read(p)
        self.assertEqual(m["rechecks"][-1]["changed"], [SCORE])
        self.assertEqual(m["rechecks"][-1]["note"], note)
        self.assertEqual(m["evidence"], m["pinned"])
        self.assertEqual(m["evidence"][SCORE]["sha256"], digest(self.result))
        self.assertEqual(m["evidence"][cfg.name]["sha256"], digest(cfg))
        self.assertIn("异常 0", self.cli("check", p))
        self.cli("pin", p, "--evidence", cfg.name, ok=False)
        self.assertEqual(m, self.read(p))
        broken = deepcopy(m)
        del broken["evidence"][cfg.name]
        self.replace(p, broken)
        self.cli("check", p, ok=False)

    def test_first_excludes_verdict_even_on_change_and_paginates(self):
        p = self.new("--previous", SECRET)
        for name in ("04_RESEARCH_HISTORY.md", JUDGMENT, "06_OPEN_QUESTIONS.md",
                     AUDIT, "NEXT_SESSION_PROMPT.md"):
            with (p / name).open("a", encoding="utf-8") as f:
                f.write(f"\n{SECRET}\n")
        t = self.trace(p)
        t["review"] = SECRET
        self.write_trace(p, t)
        with (p / "03_EXPERIMENT_EVIDENCE.md").open("a", encoding="utf-8") as f:
            f.write("Ω" * 6100 + "尾部观测")
        extra = self.root / (SECRET + ".csv")
        extra.write_bytes(b"v1")
        self.cli("pin", p, "--evidence", extra.name)
        self.cli("seal", p, "--audit", "self-only")
        first = self.cli("first", p)
        second = self.cli("first", p, "--page", 2)
        self.assertIn(INTENT, first)
        self.assertIn("02_PROJECT_STATE.md", first)
        self.assertIn("03_EXPERIMENT_EVIDENCE.md", first)
        self.assertNotIn("尾部观测", first)
        self.assertIn("尾部观测", second)
        self.assertEqual((first + second).count("Ω"), 6100)
        self.assertNotIn(SECRET, first + second)
        self.cli("first", p, "--page", 0, ok=False)
        self.cli("first", p, "--page", 3, ok=False)
        extra.write_bytes(b"v2")
        failed = self.cli("first", p, ok=False)
        self.assertNotIn(SECRET, failed)
        self.assertNotIn(INTENT, failed)
        self.assertIn(extra.name, self.cli("check", p, ok=False))

    def test_independent_audit_requires_four_substantive_records(self):
        p = self.new()
        lines = fixture.AUDIT_TEXT.splitlines()
        for i, replacement in enumerate(("", "[CHECK]      ", "[ACTION] 四个字符", "[LIMIT]\n另起一行也不行")):
            with self.subTest(line=i):
                invalid = lines[:i] + [replacement] + lines[i + 1:]
                (p / AUDIT).write_text("\n".join(invalid), encoding="utf-8")
                self.cli("seal", p, "--audit", "independent", ok=False)
                self.assertIsNone(self.read(p)["sealed"])
        (p / AUDIT).write_text(" ".join(lines), encoding="utf-8")
        self.cli("seal", p, "--audit", "independent", ok=False)
        (p / AUDIT).write_text(fixture.AUDIT_TEXT, encoding="utf-8")
        self.cli("seal", p, "--audit", "independent")
        self.assertEqual(self.read(p)["audit"], "independent")
        (p / AUDIT).write_text("仅剩标签 [INPUT] [CHECK] [ACTION] [LIMIT]", encoding="utf-8")
        self.assertIn(AUDIT, self.cli("check", p, ok=False))

    def test_trace_invalid_references_coverage_and_cycles(self):
        self.append("event_msg", type="user_message", message="只核实原始计数。")
        self.append("event_msg", type="user_message", message="谢谢。")
        p = self.new()
        valid = self.trace(p)
        add_goal(p, valid, "U2", 3, "只核实原始计数。")
        valid["claims"][0]["goals"].append("U2")
        valid["excluded"].append(dict(lines=[4], why="仅致谢"))
        docs = {f.name: f.read_text(encoding="utf-8") for f in p.glob("*.md")}
        m = self.read(p)
        validate = runpy.run_path(str(fixture.CLI.with_name("traceability.py")))["validate"]
        args = (docs, m["history"], m["pinned"])
        self.assertEqual(validate(valid, *args), (2, 1, 1))
        for case, mutation in (
            ("循环", lambda t: [g.update(state="replaced", by=other)
                             for g, other in zip(t["goals"], ("U2", "U1"))]),
            ("取代目标不存在", lambda t: t["goals"][0].update(state="replaced", by="U88")),
            ("未覆盖的发言", lambda t: t.update(excluded=[])),
            ("同一轮既纳入又排除", lambda t: t["excluded"][0].update(lines=[2, 4])),
            ("缺失排除原因", lambda t: t["excluded"][0].pop("why")),
            ("外部材料缺来源", lambda t: t["goals"][0].update(lines=[])),
            ("编造行号", lambda t: t["goals"][1].update(lines=[3, 999])),
            ("重复目标编号", lambda t: t["goals"].append(t["goals"][0])),
            ("重复主张编号", lambda t: t["claims"].append(t["claims"][0])),
            ("主张没有证据", lambda t: t["claims"][0].update(files=[])),
            ("证据未登记", lambda t: t["claims"][0].update(files=["summary.csv"])),
            ("主张指向未知目标", lambda t: t["claims"][0].update(goals=["U2", "U9"])),
            ("现行目标遗漏", lambda t: t["claims"][0].update(goals=["U1"])),
            ("用废弃目标支持判断", lambda t: t["goals"][0].update(state="replaced", by="U2")),
        ):
            with self.subTest(case=case):
                bad = deepcopy(valid)
                mutation(bad)
                with self.assertRaises(ValueError):
                    validate(bad, *args)
        for name, code in ((INTENT, "U1"), (JUDGMENT, "C1")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate(valid, dict(docs, **{name: docs[name].replace(code, code + "0")}), *args[1:])
        self.write_trace(p, valid)
        self.assertIn("说明排除 1", self.seal(p))
        self.cli("check", p)

    def test_diff_tracks_three_handoffs_without_following_old_paths(self):
        one = self.new()
        self.seal(one)
        first_manifest = self.read(one)
        self.append("event_msg", type="user_message", message="改查种子 23。")
        self.result.write_bytes(b"seed,hits\n23,10\n")
        cfg = self.root / "method.md"
        cfg.write_bytes(b"budget 32")
        two = self.new("--previous", one.name)
        self.cli("pin", two, "--evidence", cfg.name)
        t = self.trace(two)
        add_goal(two, t, "U2", 3, "改查种子 23。", replaces="U1")
        t["claims"][0].update(goals=["U2"], basis="种子 23 第 2 行，命中 10 次")
        self.write_trace(two, t)
        self.cli("seal", two, "--audit", "self-only")
        before = self.cli("diff", one, two)
        self.assertRegex(before, r'证据 变化 .*数据 样本\.csv')
        self.assertRegex(before, r'证据 新增 .*method\.md')
        self.assertRegex(before, r'要求 变化 .*"U1"')
        self.assertRegex(before, r'要求 新增 .*"U2"')
        self.assertIn("目标文档发生变化", before)
        self.append("event_msg", type="user_message", message="再核对数据分母。")
        three = self.new("--previous", two.name)
        self.cli("diff", two, three, ok=False)
        t["goals"] = [t["goals"][-1]]
        add_goal(three, t, "U3", 4, "再核对数据分母。")
        (three / INTENT).write_text("U2 保留种子 23 要求。\nU3 查分母。", encoding="utf-8")
        t["excluded"].append(dict(lines=[2], why="已被第 3 行取代，见前一版"))
        t["claims"][0].update(state="limited", goals=["U2", "U3"], basis="分母缺失")
        self.write_trace(three, t)
        self.seal(three)
        after = self.cli("diff", two, three)
        self.assertRegex(after, r'证据 未再列出 .*method\.md')
        self.assertRegex(after, r'要求 未再列出 .*"U1"')
        self.assertRegex(after, r'要求 新增 .*"U3"')
        self.assertEqual(first_manifest, self.read(one))
        self.assertEqual(self.read(three)["previous"], two.name)
        (two / TRACE).write_text("{}", encoding="utf-8")
        self.cli("diff", two, three, ok=False)
        self.cli("diff", one, three)  # Compares just the two named packets.


if __name__ == "__main__":
    unittest.main()
