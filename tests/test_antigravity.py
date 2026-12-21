"""Antigravity host adaptation: transcript reader, storage, checkpoints, hooks, prompt."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
NEVER = "NOT_FOR_OUTPUT"


def step(i, kind, source="MODEL", **kw):
    return json.dumps(dict(step_index=i, source=source, type=kind, status="DONE",
                           created_at="2026-12-21T17:15:41Z", **kw), ensure_ascii=False) + "\n"


def user(i, text):
    return step(i, "USER_INPUT", "USER_EXPLICIT",
                content=f"<USER_REQUEST>\n{text}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\n{NEVER} time\n</ADDITIONAL_METADATA>")


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()
        self.app = self.root / "app"
        self.tid = str(uuid.uuid4())
        self.logs = self.app / "brain" / self.tid / ".system_generated" / "logs"
        self.logs.mkdir(parents=True)
        self.transcript = self.logs / "transcript_full.jsonl"
        self.project = self.root / "项目"
        self.project.mkdir()
        other = self.app / "brain" / str(uuid.uuid4()) / ".system_generated" / "logs"
        other.mkdir(parents=True)
        (other / "transcript_full.jsonl").write_text(user(0, NEVER), encoding="utf-8")

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CODEX_", "AGY_", "RH_"))}
        env.update(AGY_CONVERSATION_ID=self.tid, AGY_APP_DIR=str(self.app),
                   GIT_CEILING_DIRECTORIES=str(self.root))
        env.update(extra)
        return env

    def run_py(self, script, *args, ok=True, data=None, cwd=None, env=None):
        p = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(SCRIPTS / script), *args],
                           cwd=cwd or self.project, env=env or self.env(), input=data,
                           capture_output=True, encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        self.assertNotIn(NEVER, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        return p.stdout


class History(Base):
    def write(self):
        self.transcript.write_text(
            user(0, "目标：只用公开数据集")
            + step(1, "SYSTEM_MESSAGE", "SYSTEM_SDK", content=NEVER)
            + step(2, "PLANNER_RESPONSE", thinking=NEVER, tool_calls=[{"name": "x", "args": NEVER}])
            + step(3, "GENERIC", content=NEVER)
            + step(4, "PLANNER_RESPONSE", content="我先看看" , tool_calls=[{"name": "y"}])
            + step(5, "PLANNER_RESPONSE", content="最终结论：用方案 B")
            + user(6, "不要改评测集")
            + step(7, "USER_INPUT", "USER_EXPLICIT", content=NEVER),
            encoding="utf-8")

    def test_user_and_assistant(self):
        self.write()
        out = self.run_py("history.py", "--page", "1")
        self.assertIn("只用公开数据集", out)
        self.assertIn("不要改评测集", out)
        self.assertIn("原始行 1", out)
        self.assertIn("原始行 7", out)
        out = self.run_py("history.py", "--role", "assistant")
        self.assertIn("用方案 B", out)
        self.assertNotIn("我先看看", out)
        inv = json.loads(self.run_py("history.py", "--inventory"))
        self.assertEqual(inv["users"], [1, 7])
        self.assertEqual(inv["thread"], self.tid)
        self.assertEqual(inv["through"], 8)
        self.assertIn("候选", self.run_py("history.py", "--index"))

    def test_refuse(self):
        self.write()
        for tid in ("", "abc", "../" + self.tid):
            self.run_py("history.py", ok=False, env=self.env(AGY_CONVERSATION_ID=tid or "x"))
        self.run_py("history.py", ok=False, env=self.env(AGY_CONVERSATION_ID=str(uuid.uuid4())))

    def test_fallback_compact_transcript(self):
        self.write()
        self.transcript.rename(self.logs / "transcript.jsonl")
        self.assertIn("只用公开数据集", self.run_py("history.py"))


class Packets(Base):
    def test_new_uses_brain_store_and_thread(self):
        self.transcript.write_text(user(0, "开始"), encoding="utf-8")
        out = self.run_py("relay.py", "new", "--kind", "research")
        folder = Path(out.strip().splitlines()[-1])
        store = self.app / "brain" / "research-handoff" / "research-handoff-packets"
        self.assertTrue(folder.resolve().is_relative_to(store.resolve()), folder)
        manifest = json.loads((folder / "packet.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["thread"], self.tid)
        self.assertEqual(manifest["history"]["users"], [1])
        prompt = (folder / "NEXT_SESSION_PROMPT.md").read_text(encoding="utf-8")
        self.assertIn("用 research-handoff 技能", prompt)
        self.assertNotIn("$research-handoff", prompt)
        self.assertIn(folder.name, self.run_py("relay.py", "list"))

    def test_rh_home_override(self):
        home = self.root / "自定义"
        out = self.run_py("relay.py", "new", "--mode", "snapshot", env=self.env(RH_HOME=str(home)))
        self.assertTrue(Path(out.strip().splitlines()[-1]).resolve().is_relative_to(home.resolve()))


class Checkpoints(Base):
    def payload(self, name, **kw):
        return json.dumps(dict(conversationId=self.tid, workspacePaths=[str(self.project)],
                               transcriptPath=str(self.transcript), cwd=str(self.root),
                               hookEventName=name, **kw), ensure_ascii=False)

    def hook(self, name, **kw):
        env = self.env()
        env.pop("AGY_CONVERSATION_ID")  # hook processes do not inherit agent variables
        self.assertEqual(self.run_py("watch.py", "hook", data=self.payload(name, **kw), env=env).strip(), "{}")

    def show(self):
        out = self.run_py("watch.py", "show", "--limit", "10")
        return [json.loads(l) for l in out.splitlines() if l.startswith("{")]

    def test_hook_cycle(self):
        self.transcript.write_text(user(0, "问题") + step(1, "PLANNER_RESPONSE", content="回答完毕"), encoding="utf-8")
        self.hook("PreInvocation", invocationNum=0, lastUserInput="跳过")
        self.assertFalse((self.app / "brain" / "research-handoff" / "research-handoff-state").exists())
        self.assertIn("已开启", self.run_py("watch.py", "on"))
        self.hook("PreInvocation", invocationNum=0, lastUserInput="<USER_REQUEST>\n继续实验\n</USER_REQUEST>")
        self.hook("PreInvocation", invocationNum=3, lastUserInput=NEVER)
        self.hook("Stop", terminationReason="NO_TOOL_CALL", continuationActive=False)
        self.hook("Stop", continuationActive=True)
        self.hook("PostToolUse", toolCall={"name": NEVER})
        rows = self.show()
        self.assertEqual([r["event"] for r in rows], ["Stop", "UserPromptSubmit"])
        self.assertEqual(rows[1]["excerpt"], "继续实验")
        self.assertIn("回答完毕", rows[0]["excerpt"])
        out = self.run_py("health.py")
        self.assertIn("Antigravity", out)

    def test_other_conversation_ignored(self):
        self.run_py("watch.py", "on")
        env = self.env()
        env.pop("AGY_CONVERSATION_ID")
        data = self.payload("PreInvocation", invocationNum=0, lastUserInput=NEVER).replace(self.tid, str(uuid.uuid4()))
        self.run_py("watch.py", "hook", data=data, env=env)
        self.assertEqual(self.show(), [])


class Register(Base):
    def test_install_status_remove(self):
        config = self.root / "config"
        sdir = config / "skills" / "research-handoff" / "scripts"
        shutil.copytree(SCRIPTS, sdir, ignore=shutil.ignore_patterns("__pycache__"))
        target = config / "hooks.json"
        seed = {"other": {"Stop": [{"command": "echo hi"}]}}
        target.write_text(json.dumps(seed), encoding="utf-8")
        env = self.env(AGY_CONFIG_DIR=str(config))

        def reg(action, ok=True):
            p = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(sdir / "register.py"), action],
                               cwd=self.root, env=env, capture_output=True, encoding="utf-8", timeout=30)
            self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
            return p.stdout

        if any(c in sys.executable for c in " ()&%!^"):
            self.skipTest("python path needs quoting")
        reg("install")
        obj = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(obj["other"], seed["other"])
        spec = obj["research-handoff"]
        self.assertEqual(set(spec), {"PreInvocation", "Stop"})
        self.assertIn("skills/research-handoff/scripts/watch.py hook", spec["Stop"][0]["command"])
        self.assertIn("2/2", reg("status"))
        self.assertTrue(list(config.glob("hooks.json.before-handoff-*.bak")))
        reg("remove")
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), seed)


if __name__ == "__main__":
    unittest.main()
