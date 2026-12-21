"""Black-box hook checks. Every invocation uses a fresh synthetic identity and home."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import uuid


SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "watch.py"
NEVER = "PRIVATE_SYNTHETIC_CANARY_482792"


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def record(kind, **payload):
    return encode({"type": kind, "payload": payload}) + b"\n"


def message(text, phase="commentary", role="assistant"):
    return record("response_item", type="message", role=role, phase=phase,
                  content=[{"type": "output_text" if role == "assistant" else "input_text", "text": text}])


class Journal(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "测试 home #1"
        self.cwd = self.root / "项目 A"
        self.other = self.root / "项目 B"
        self.sid = str(uuid.uuid4())
        self.alt = str(uuid.uuid4())
        self.turn = str(uuid.uuid4())
        self.log = self.home / "sessions" / "2026" / "12" / f"rollout-time-{self.sid}.jsonl"
        for folder in (self.log.parent, self.cwd, self.other):
            folder.mkdir(parents=True)
        self.meta = record("session_meta", id=self.sid)
        self.log.write_bytes(self.meta)
        self.base = self.home / "research-handoff-state"
        self.db = self.base / self.sid / "events.sqlite3"

    def run_cli(self, *args, data=b"", sid="default", cwd=None, ok=True):
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SystemDrive") if k in os.environ}
        env.update(CODEX_HOME=str(self.home), HOME=str(self.root), USERPROFILE=str(self.root),
                   APPDATA=str(self.root), LOCALAPPDATA=str(self.root), TMP=str(self.root),
                   TEMP=str(self.root), TMPDIR=str(self.root))
        if sid is not None:
            env["CODEX_THREAD_ID"] = self.sid if sid == "default" else sid
        p = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(SCRIPT), *args],
                           cwd=cwd or self.cwd, env=env, input=data, capture_output=True, timeout=12)
        stdout = p.stdout.decode("utf-8")
        stderr = p.stderr.decode("utf-8")
        self.assertNotIn(NEVER, stdout + stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertEqual(p.returncode == 0, ok, stdout + stderr)
        if ok:
            self.assertEqual(stderr, "")
        if args == ("hook",):
            self.assertEqual(stdout.strip(), "{}")
        return stdout

    def data(self, kind="UserPromptSubmit", **fields):
        return dict({"session_id": self.sid, "turn_id": self.turn, "cwd": str(self.cwd),
                     "transcript_path": str(self.log), "hook_event_name": kind}, **fields)

    def hook(self, kind="UserPromptSubmit", **fields):
        self.run_cli("hook", data=encode(self.data(kind, **fields)))

    def show(self, *args, sid="default", limit=10, cwd=None):
        out = self.run_cli("show", "--limit", str(limit), *args, sid=sid, cwd=cwd)
        return [json.loads(line) for line in out.splitlines() if line.startswith("{")]

    def test_inactive_off_reenable(self):
        for command in ("status", "off", "show"):
            self.assertIn("未开启", self.run_cli(command))
        self.hook(prompt=NEVER)
        self.assertFalse(self.base.exists())
        self.assertIn("已开启", self.run_cli("on"))
        self.assertTrue(self.db.is_file())
        self.assertIn("0/240", self.run_cli("status"))
        self.hook(prompt="先保留")
        self.assertIn("已关闭", self.run_cli("off"))
        self.hook("Stop", last_assistant_message=NEVER)
        self.assertEqual([r["excerpt"] for r in self.show()], ["先保留"])
        self.run_cli("on")
        self.hook(prompt="再追加")
        self.assertEqual([r["excerpt"] for r in self.show()], ["再追加", "先保留"])

    def test_four_events_and_offsets(self):
        self.run_cli("on")
        self.hook(prompt="请核实")
        body = (self.meta + message("请核实", role="user") + message("已完成实验一")
                + message(NEVER, phase="analysis") + message(NEVER, role="system")
                + record("response_item", type="function_call_output", output=NEVER)
                + record("response_item", type="reasoning", text=NEVER)
                + record("compacted", message=NEVER))
        self.log.write_bytes(body)
        self.hook("PreCompact", trigger="auto", compact_summary=NEVER)
        body += message("当前进展", phase="final_answer") + b'{"unfinished":'
        self.log.write_bytes(body)
        self.hook("PostCompact", trigger="manual", summary=NEVER)
        self.hook("Stop", last_assistant_message="收尾完成", trigger=NEVER)
        rows = self.show()
        self.assertEqual([r["event"] for r in rows], ["Stop", "PostCompact", "PreCompact", "UserPromptSubmit"])
        self.assertEqual([r["trigger"] for r in rows], ["", "manual", "auto", ""])
        self.assertEqual([r["turn"] for r in rows], [self.turn] * 4)
        self.assertEqual([r["id"] for r in rows], [4, 3, 2, 1])
        self.assertEqual(rows[0]["excerpt"], "收尾完成")
        self.assertIn("当前进展", rows[1]["excerpt"])
        self.assertIn("已完成实验一", rows[2]["excerpt"])
        self.assertEqual(rows[3]["excerpt"], "请核实")
        self.assertEqual(rows[3]["byte_offset"], len(self.meta))
        self.assertEqual(rows[1]["byte_offset"], len(body))
        self.assertLess(rows[2]["byte_offset"], len(body))
        self.assertNotIn(NEVER.encode(), self.db.read_bytes())

    def test_ignores_wrong_thread_directory_and_agents(self):
        self.run_cli("on")
        for attrs in [dict(session_id=self.alt), dict(session_id="../../invalid"), dict(session_id=None),
                      dict(cwd=str(self.other)), dict(cwd=None), dict(agent_id="subagent"),
                      dict(agent_type="helper"), dict(hook_event_name="AfterToolUse")]:
            self.hook(prompt=NEVER, **attrs)
        self.assertEqual([], self.show())
        self.assertFalse((self.base / self.alt).exists())
        self.run_cli("on", sid=self.alt, cwd=self.other)
        self.run_cli("hook", sid=self.alt, cwd=self.other, data=encode(self.data(
            session_id=self.alt, cwd=str(self.other), prompt="另一个会话", transcript_path=None)))
        self.hook(prompt="本会话")
        self.assertEqual([r["excerpt"] for r in self.show(sid=self.alt, cwd=self.other)], ["另一个会话"])
        self.assertEqual([r["excerpt"] for r in self.show()], ["本会话"])
        self.assertNotIn("另一个会话".encode(), self.db.read_bytes())

    def test_reject_conflicting_host_session(self):
        self.run_cli("on")
        self.run_cli("on", sid=self.alt)
        self.run_cli("hook", sid=self.alt, data=encode(self.data(prompt=NEVER)))
        self.run_cli("hook", data=encode(self.data(session_id=self.alt, prompt=NEVER)))
        self.assertEqual([], self.show())
        self.assertEqual([], self.show(sid=self.alt))
        self.assertNotIn(NEVER.encode(), self.db.read_bytes())
        # Hook hosts may supply session_id only on stdin.
        self.run_cli("hook", sid=None, data=encode(self.data(prompt="未提供环境变量")))
        self.assertEqual("未提供环境变量", self.show()[0]["excerpt"])

    def test_discard_invalid_turn_id(self):
        self.run_cli("on")
        for turn in ("token=" + NEVER, self.turn + NEVER, {"token": NEVER}, None, 123):
            self.hook(prompt="普通事件", turn_id=turn)
        self.hook(prompt="保留有效编号")
        self.assertEqual([self.turn] + [""] * 5, [r["turn"] for r in self.show()])
        self.assertNotIn(NEVER.encode(), self.db.read_bytes())

    def test_no_cross_directory_read_or_rebind(self):
        self.run_cli("on")
        self.hook(prompt="只在项目A")
        for action in ("show", "status", "on"):
            out = self.run_cli(action, cwd=self.other, ok=False)
            self.assertNotIn("只在项目A", out)
        self.hook(prompt="仍在原项目")
        self.assertIn("已关闭", self.run_cli("off", cwd=self.other))
        self.run_cli("on", cwd=self.other, ok=False)
        self.hook(prompt=NEVER)
        self.run_cli("on")
        self.assertEqual(["仍在原项目", "只在项目A"], [r["excerpt"] for r in self.show()])

    def test_no_transcript_invalid_paths_wrong_header(self):
        self.run_cli("on")
        bad = self.root / self.log.name
        bad.write_bytes(self.meta + message(NEVER))
        other = self.log.with_name(f"rollout-other-{self.alt}.jsonl")
        other.write_bytes(self.meta + message(NEVER))
        for name in [None, "", self.log.name, str(bad), str(other),
                     str(self.log.parent / "unavailable" / self.log.name)]:
            self.hook("PreCompact", transcript_path=name)
        for prefix in [record("session_meta", id=self.alt), record("session_meta", id=self.sid, session_id=self.alt),
                       b"{\n", record("event_msg", id=self.sid)]:
            self.log.write_bytes(prefix + message(NEVER))
            self.hook("PostCompact")
        rows = self.show()
        self.assertEqual(len(rows), 10)
        self.assertTrue(all(r["byte_offset"] is None and r["excerpt"] == "" for r in rows))
        self.assertNotIn(NEVER.encode(), self.db.read_bytes())

    def test_tail_boundaries(self):
        self.run_cli("on")
        self.log.write_bytes(self.meta + message(NEVER) + message("下一个请求", role="user"))
        self.hook("PreCompact")
        self.log.write_bytes(self.meta + message(NEVER) + record("event_msg", text="x" * 530000))
        self.hook("PostCompact")
        self.assertEqual([r["excerpt"] for r in self.show()], ["", ""])

    def test_stdin_limits_and_bad_inputs(self):
        for sid in ("../../wrong", "", None):
            self.run_cli("on", sid=sid, ok=False)
        self.assertFalse(self.base.exists())
        self.run_cli("on")
        for body in [b"", b"\xff", b"{", b"null", b"[]", b'"x"', b"{}",
                     encode(self.data(prompt=NEVER)) + b" " * 4194304]:
            self.run_cli("hook", data=body)
        self.assertEqual(self.show(), [])
        self.run_cli("hook", data=b"\xef\xbb\xbf" + encode(self.data(prompt="可正常继续")))
        self.hook()
        self.hook("Stop")
        self.hook(prompt="<environment_context>" + NEVER + "</environment_context>")
        rows = self.show()
        self.assertIn("输入未记录", rows[0]["excerpt"])
        self.assertIn("无可用最终回复", rows[1]["excerpt"])
        self.assertIn("输入未记录", rows[2]["excerpt"])
        self.assertEqual("可正常继续", rows[3]["excerpt"])

    def test_no_raw_secrets_clip_and_answers(self):
        self.run_cli("on")
        self.hook(prompt="开头\nOPENAI_API_KEY=" + NEVER + "\n" + "甲" * 4000 + "\n末尾")
        self.hook("Stop", last_assistant_message="Bearer " + NEVER + "\npassword=" + NEVER)
        self.log.write_bytes(self.meta + message("sk-proj-" + NEVER + "\n" + "乙" * 2000))
        self.hook("PostCompact")
        self.hook(prompt="丙" * 100001 + NEVER)
        question = [{"question": "要哪个", "answer": "第一个", "questionItemId": NEVER}]
        self.hook(prompt="<send_user_message_question_reply>" + json.dumps(question)
                  + "</send_user_message_question_reply>")
        rows = self.show()
        self.assertIn("第一个", rows[0]["excerpt"])
        self.assertIn("要哪个", rows[0]["excerpt"])
        self.assertIn("过长", rows[1]["excerpt"])
        for r in rows[2:]:
            self.assertIn("遮盖", r["excerpt"])
        self.assertLess(len(rows[2]["excerpt"]), 1050)
        self.assertLess(len(rows[4]["excerpt"]), 2020)
        self.assertTrue(rows[4]["excerpt"].startswith("开头"))
        self.assertTrue(rows[4]["excerpt"].endswith("末尾"))
        self.assertNotIn(NEVER.encode(), self.db.read_bytes())

    def test_rollover_and_cursor(self):
        self.run_cli("on")
        self.hook(prompt="第1条")
        # Seed interior rows to keep this test quick. Cross the limit with real subprocesses.
        db = sqlite3.connect(self.db)
        try:
            with db:
                db.executemany("INSERT INTO events (stamp,kind,turn,trigger_type,pos,note) "
                               "VALUES ('2000-01-01','UserPromptSubmit','','',0,?)",
                               [(f"第{i}条",) for i in range(2, 240)])
        finally:
            db.close()
        for i in range(240, 245):
            self.hook(prompt=f"第{i}条")
        self.assertIn("240/240", self.run_cli("status"))
        latest = self.show(limit=3)
        self.assertEqual([r["id"] for r in latest], [244, 243, 242])
        older = self.show("--before", "242", limit=3)
        self.assertEqual([r["id"] for r in older], [241, 240, 239])
        self.assertEqual([r["id"] for r in self.show("--before", "7")], [6, 5])
        self.assertEqual([], self.show("--before", "5"))
        self.run_cli("show", "--limit", "11", ok=False)

    def test_corrupt_db_fails_quietly(self):
        self.db.parent.mkdir(parents=True)
        self.db.write_bytes(b"this is not SQLite" * 30)
        self.hook(prompt=NEVER)
        self.run_cli("status", ok=False)
        self.assertNotIn(NEVER.encode(), self.db.read_bytes())


if __name__ == "__main__":
    unittest.main()
