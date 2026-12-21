import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "history.py"


def row(kind, **payload):
    return json.dumps(dict(type=kind, payload=payload), ensure_ascii=False) + "\n"


def msg(text, role="user", **kw):
    typ = "input_text" if role == "user" else "output_text"
    return row("response_item", role=role, type="message", content=[dict(type=typ, text=text)], **kw)


class Synthetic(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.tid = str(uuid.uuid4())
        self.file = self.home / "sessions" / "2026/01/10" / f"rollout-x-{self.tid}.jsonl"
        self.file.parent.mkdir(parents=True)
        self.meta = row("session_meta", id=self.tid)
        self.save(self.meta)
        self.file.with_name(f"other-{uuid.uuid4()}.jsonl").write_text("NOT_MY_SESSION", encoding="utf-8")

    def save(self, data):
        self.file.write_text(data, encoding="utf-8")

    def cli(self, *args, fail=False, tid=None):
        env = dict(os.environ, CODEX_HOME=str(self.home), CODEX_THREAD_ID=self.tid if tid is None else tid)
        p = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], env=env,
                           capture_output=True, encoding="utf-8", errors="replace")
        self.assertEqual(p.returncode != 0, fail, p.stderr + p.stdout[:150])
        self.assertNotIn("NOT_MY_SESSION", p.stdout + p.stderr)
        if fail:
            self.assertEqual("", p.stdout)
        return p.stdout

    def test_isolation(self):
        for tid in ("", "abc", "../" + self.tid, self.tid + "*"):
            self.cli(fail=True, tid=tid)
        self.cli("--page", "0", fail=True)
        self.cli("--file", "elsewhere", fail=True)
        for bad in (row("session_meta", id=str(uuid.uuid4())), row("session_meta", id=self.tid, session_id="bad"),
                    msg("NOT_MY_SESSION"), "bad\n", self.meta + msg("NOT_MY_SESSION") + row("session_meta", id="bad")):
            self.save(bad + msg("NOT_MY_SESSION"))
            self.cli(fail=True)
        self.save(row("session_meta", session_id=self.tid) + msg("ok"))
        self.assertIn("ok", self.cli())
        self.file.with_name(f"second-{self.tid}.jsonl").write_text(self.meta, encoding="utf-8")
        self.cli(fail=True)

    def test_link(self):
        # Exercise the actual guard without requiring Windows link privileges.
        spec = importlib.util.spec_from_file_location("hist", SCRIPT)
        hist = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hist)
        orig = Path.lstat
        for attrs, links, mode in [(0x400, 1, 0o100644), (0, 2, 0o100644), (0, 1, 0o120777)]:
            def fake(p):
                if p == self.file:
                    return SimpleNamespace(st_mode=mode, st_file_attributes=attrs, st_nlink=links)
                return orig(p)
            with patch.dict(os.environ, CODEX_HOME=str(self.home), CODEX_THREAD_ID=self.tid), patch.object(Path, "lstat", fake):
                with self.assertRaisesRegex(hist.Refused, "拒绝链接"):
                    hist.locate()

    def test_filters(self):
        a = "我要第一个"
        b = "NOT_MY_SESSION"
        qa = "<send_user_message_question_reply>" + json.dumps([dict(question="哪个", answer="第二个", questionItemId=b)]) + "</send_user_message_question_reply>"
        self.save(self.meta + msg("<environment_context>" + b) + msg("# AGENTS.md instructions " + b)
                  + msg("<subagent_notification>" + b) + msg("<turn_aborted>" + b)
                  + msg(a) + row("event_msg", type="user_message", message=a)
                  + msg(a) + msg("继续") + msg(qa) + row("event_msg", type="user_message", message="旧格式")
                  + msg(b, "system") + msg(b, "developer")
                  + row("response_item", type="reasoning", text=b)
                  + row("response_item", type="function_call_output", output=b)
                  + msg(b, "assistant", phase="commentary") + msg(b, "assistant")
                  + msg("最终判断", "assistant", phase="final_answer")
                  + msg("另一判断", "assistant", phase="final") + '{"type":')
        out = self.cli()
        self.assertEqual(out.count(a), 2)
        for item in ["哪个", "第二个", "系统提问", "用户回答", "旧格式", "未写完 1", "原始行 6"]:
            self.assertIn(item, out)
        self.assertNotIn("最终判断", out)
        stats = self.cli("--stats")
        self.assertIn("用户 5 条", stats)
        self.assertNotIn(a, stats)
        assistant = self.cli("--role", "assistant")
        self.assertIn("最终判断", assistant)
        self.assertIn("另一判断", assistant)
        self.assertNotIn("第二个", assistant)

    def test_append(self):
        original = self.meta + msg("甲" * 16000 + "尾部")
        self.save(original)
        for i in range(1, 5):
            out = self.cli("--page", str(i))
            self.assertIn(f"分片 {i}/4", out)
            self.assertLess(len(out), 6000)
        self.save(original + msg("新内容"))
        new = self.cli("--page", "4")
        self.assertIn("尾部", new)
        self.assertIn("新内容", new)
        self.assertIn("无记录", self.cli("--page", "5"))

    def test_mask(self):
        b = "NOT_MY_SESSION"
        self.save(self.meta + msg("hello\nOPENAI_API_KEY=" + b + "\npassword: " + b
                  + "\nBearer " + b + "\n" + "a" * 5100 + " sk-proj-" + b
                  + "\nhttps://name:" + b + "@example.com"
                  + "\n-----BEGIN PRIVATE KEY-----\n" + b + "\n-----END PRIVATE KEY-----"))
        self.assertIn("遮盖", self.cli())
        self.cli("--page", "2")

    def test_inventory_frozen_and_index(self):
        text = "改为只读，禁止覆盖，这个问题如何验证？"
        original = (self.meta + msg(text) + row("event_msg", type="user_message", message=text)
                    + msg("NOT_MY_SESSION", "developer")
                    + "".join(msg(f"用户{n} " + "甲" * 180) for n in range(145)))
        self.save(original)
        inv = json.loads(self.cli("--inventory"))
        self.assertEqual(inv["thread"], self.tid)
        self.assertEqual(inv["through"], 149)
        self.assertEqual(inv["users"], [2, *range(5, 150)])
        self.assertFalse(any(inv["gaps"].values()))
        self.assertNotIn("用户", str(inv))
        self.assertNotIn("改为", str(inv))
        frozen = ("--through", "149")
        index = self.cli("--index", *frozen)
        for term in ("U2", "修正", "否决", "约束", "问题", "候选", "原始行 2"):
            self.assertIn(term, index)
        self.assertLess(len(index), 6000)
        later = self.cli("--index", *frozen, "--page", "2")
        self.assertIn("用户", later)
        self.assertNotIn("改为", later)
        page = self.cli(*frozen)
        self.save(original + msg("追加内容" * 5000))
        self.assertEqual(inv, json.loads(self.cli("--inventory", *frozen)))
        self.assertEqual(index, self.cli("--index", *frozen))
        self.assertEqual(page, self.cli(*frozen))
        self.assertNotIn("追加内容", self.cli("--line", "150", *frozen))
        self.assertEqual(json.loads(self.cli("--inventory"))["users"][-1], 150)

    def test_select_one_line_and_role(self):
        self.save(self.meta + msg("普通用户") + msg("甲" * 11000 + "长消息结尾")
                  + msg("仅可见最终", "assistant", phase="final_answer")
                  + msg("NOT_MY_SESSION", "assistant", phase="analysis"))
        page = self.cli("--line", "3", "--page", "3")
        self.assertIn("长消息结尾", page)
        self.assertIn("分片 3/3", page)
        self.assertNotIn("普通用户", page)
        self.assertNotIn("仅可见最终", self.cli("--line", "4"))
        self.assertIn("仅可见最终", self.cli("--role", "assistant", "--line", "4"))
        self.assertNotIn("普通用户", self.cli("--role", "assistant", "--line", "2"))
        self.cli("--role", "assistant", "--line", "5")
        for flags in [("--line", "0"), ("--through", "-1"), ("--inventory", "--through", "6"),
                      ("--line", "1", "--index"), ("--inventory", "--role", "assistant")]:
            self.cli(*flags, fail=True)

    def test_gaps_and_multipart(self):
        secret = "NOT_MY_SESSION"
        pair = "<send_user_message_question_reply>" + json.dumps({
            "answers": [{"question": "是否禁止？", "answer": ["选项B", "选项C"], "id": secret},
                        {"question": "复核", "answer": "<system>" + secret + "</system>"}]
        }) + "</send_user_message_question_reply>"
        self.save(self.meta + msg("<developer>" + secret + "</developer>")
                  + row("response_item", role="user", type="message", content=[
                      {"type": "input_text", "text": "<environment_context>" + secret + "</environment_context>"},
                      {"type": "input_image", "text": secret},
                      {"type": "input_text", "text": "保留第一段"},
                      {"type": "input_text", "text": "保留第二段"},
                      {"type": "input_text", "text": pair}])
                  + row("event_msg", type="user_message", message=[dict(type="text", text="旧格式文字")])
                  + msg("<send_user_message_question_reply>" + secret + "</send_user_message_question_reply>")
                  + msg("sk-proj-" + secret) + '{"type":')
        result = self.cli()
        for part in ("保留第一段", "保留第二段", "选项B", "选项C", "旧格式文字"):
            self.assertIn(part, result)
        index = self.cli("--index")
        self.assertNotIn("是否禁止", index)
        self.assertIn("遮盖", index)
        gaps = self.cli("--filtered")
        for num in (2, 3, 5):
            self.assertIn(f"原始行 {num}", gaps)
        self.assertNotIn("保留", gaps)
        self.cli("--line", "2")
        inv = json.loads(self.cli("--inventory"))
        self.assertEqual(inv["users"], [3, 4, 6])
        self.assertEqual(inv["through"], 6)
        self.assertEqual(inv["gaps"]["bad"], 1)
        self.assertGreaterEqual(inv["gaps"]["filtered"], 2)
        self.assertGreaterEqual(inv["gaps"]["unreadable"], 1)

    def test_large_tools(self):
        self.save(self.meta + msg("首项") + row("response_item", type="function_call_output",
                  output="NOT_MY_SESSION" + "x" * 10_000_000) + msg("末项"))
        inv = json.loads(self.cli("--inventory"))
        self.assertEqual(inv["users"], [2, 4])
        self.assertEqual(inv["gaps"]["oversized"], 1)
        self.assertIn("末项", self.cli("--line", "4"))
        self.assertIn("原始行 3", self.cli("--filtered"))
        self.assertEqual(json.loads(self.cli("--inventory", "--through", "2"))["gaps"]["oversized"], 0)

    def test_redaction_positions_and_hyperparameters(self):
        config = "mask_token=[MASK], limit=32, allow_write=false"
        self.save(self.meta + msg(config) + msg("Token=256") + msg("mask_token=NOT_MY_SESSION")
                  + msg("mask_token=[MASK]NOT_MY_SESSION"))
        self.assertIn(config, self.cli("--index"))
        inv = json.loads(self.cli("--inventory"))
        self.assertEqual(inv["gaps"]["redacted"], 3)
        gaps = self.cli("--filtered")
        for n in (3, 4, 5):
            self.assertIn(f"原始行 {n}", gaps)
        self.assertNotIn(config, gaps)
        self.assertNotIn("256", gaps)

    def test_mirrors_and_new_turns(self):
        self.save(self.meta + msg("继续") + row("event_msg", type="user_message", message="继续")
                  + msg("继续") + msg("回答", "assistant", phase="final")
                  + row("event_msg", type="user_message", message="继续"))
        inv = json.loads(self.cli("--inventory"))
        self.assertEqual(inv["users"], [2, 4, 6])
        self.assertIn("镜像自原始行 2", self.cli("--line", "3"))
        self.assertIn("继续", self.cli("--line", "3"))

    def test_digest_only_redacted_user_text(self):
        self.save(self.meta + msg("继续") + msg("password=NOT_MY_SESSION"))
        inv = json.loads(self.cli("--inventory"))
        expected = hashlib.sha256('[2,"继续"]\n[3,"[凭据已遮盖]"]\n'.encode()).hexdigest()
        self.assertEqual(inv["users_digest"], expected)
        self.save(self.meta + msg("继续") + msg("password=changed") + msg("回答", "assistant", phase="final"))
        self.assertEqual(expected, json.loads(self.cli("--inventory"))["users_digest"])
        self.save(self.meta + msg("停止") + msg("password=changed"))
        self.assertNotEqual(expected, json.loads(self.cli("--inventory"))["users_digest"])

    def test_reply_map_and_hidden_markers(self):
        secret = "NOT_MY_SESSION"
        data = {"answers": {
            secret: {"answers": ["甲", "乙"], "context": secret},
            "skip": {"answers": ["丙", "# AGENTS.md instructions " + secret]}}}
        self.save(self.meta + msg("<request_user_input_reply>" + json.dumps(data)
                  + "</request_user_input_reply>") + msg("示例sk-\u200bproj-" + secret))
        text = self.cli()
        self.assertIn("甲\n乙", text)
        self.assertNotIn("丙", text)
        self.assertIn("已遮盖", text)
        self.cli("--index")


if __name__ == "__main__":
    unittest.main()
