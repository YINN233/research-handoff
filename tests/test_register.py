import unittest, json, subprocess, sys, os, shutil, uuid, tempfile
from pathlib import Path
class RegisterTest(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(t.cleanup)
        self.root=Path(t.name).resolve()
        self.home=self.root/"模拟 用户"
        self.sdir=self.home/"skills"/"research-handoff"/"scripts"
        shutil.copytree(Path(__file__).resolve().parent.parent / "scripts",self.sdir)
        self.env=dict(os.environ,CODEX_HOME=str(self.home),CODEX_THREAD_ID=str(uuid.uuid4()))
        self.target=self.home/"hooks.json"
    def execute(self,script,act,ok=True):
        r=subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",str(self.sdir/script),act],
                         cwd=self.root,env=self.env,capture_output=True,encoding="utf-8",timeout=12)
        self.assertEqual(r.returncode==0,ok,r.stdout+r.stderr)
        return r.stdout
    def reg(self,act,ok=True):return self.execute("register.py",act,ok)
    def test_preserve(self):
        base={"description":"原本配置","hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo test"}]}]}}
        seed=json.dumps(base,ensure_ascii=False).encode()
        self.target.write_bytes(seed)
        self.reg("install")
        self.assertTrue(any(p.read_bytes()==seed for p in self.home.glob("*.bak")))
        before=self.target.read_bytes()
        self.reg("install")
        self.assertEqual(self.target.read_bytes(),before)
        self.assertIn("4/4",self.reg("status"))
        self.reg("remove")
        self.assertEqual(json.loads(self.target.read_bytes()),base)
        self.assertIn("0/4",self.reg("status"))
    def test_reject_invalid(self):
        self.target.write_bytes(b'{"hooks":3}')
        self.reg("install",False)
        self.assertEqual(self.target.read_bytes(),b'{"hooks":3}')
    def test_review_mismatch(self):
        self.reg("install")
        raw=self.target.read_text(encoding='utf8').replace('"timeout": 6','"timeout": 8')
        self.target.write_text(raw,encoding='utf8')
        self.reg("install",False)
        self.reg("remove",False)
        self.assertEqual(self.target.read_text(encoding='utf8'),raw)
    def test_command(self):
        self.reg("install")
        event=json.loads(self.target.read_bytes())["hooks"]
        self.assertEqual(set(event),{"PreCompact","PostCompact","Stop","UserPromptSubmit"})
        commands={g[0]["hooks"][0]["command"] for g in event.values()}
        self.assertEqual(len(commands),1)
        command=commands.pop()
        self.execute("watch.py","on")
        args=([shutil.which("pwsh") or "powershell.exe","-NoLogo","-NonInteractive","-NoProfile","-Command",command]
                if os.name=="nt" else ["/bin/sh","-c",command])
        data={"session_id":self.env["CODEX_THREAD_ID"],"hook_event_name":"UserPromptSubmit","cwd":str(self.root),"prompt":"请保留计算预算"}
        x=subprocess.run(args,env=self.env,cwd=self.root,input=json.dumps(data,ensure_ascii=False).encode(),
                         capture_output=True,timeout=8)
        self.assertEqual(x.returncode,0,x.stderr)
        self.assertEqual(x.stdout.strip(),b"{}")
        self.assertIn("请保留计算预算",self.execute("watch.py","show"))
if __name__=="__main__":unittest.main()
