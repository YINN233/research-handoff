"""Opt-in per-thread checkpoint journal. Never start a model, shell, git or network request."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import UUID, linked, mask, visible, AGY_REQUEST
import host

def _home():
    return host.home().resolve()

def _base():
    return _home()/"research-handoff-state"
EVENTS = ("UserPromptSubmit", "PreCompact", "PostCompact", "Stop")
LIMIT = 240

def dbpath(sid):
    if not isinstance(sid,str) or not UUID.fullmatch(sid):raise ValueError("缺少有效会话 ID")
    BASE=_base()
    path=BASE/sid.lower()/"events.sqlite3"
    for f in (BASE,path.parent,path):
        if f.exists() and (linked(f.lstat()) or (f==path and f.stat().st_nlink!=1)):
            raise ValueError("拒绝重定向记录位置")
    if path.resolve()!=path:raise ValueError("记录路径异常")
    return path

def dbfile(sid,create=False):
    p=dbpath(sid)
    if not create and not p.is_file(): return None
    if create:
        p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        if not p.exists():p.touch(mode=0o600,exist_ok=False)
    db=sqlite3.connect(p.as_uri()+"?mode=rw",timeout=1,uri=True)
    db.execute("pragma trusted_schema=off")
    if create:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS settings (id integer primary key, active integer, root text);
        CREATE TABLE IF NOT EXISTS events (id integer primary key autoincrement, stamp text, kind text,
        turn text, trigger_type text, pos integer, note text);
        """)
    return db

def clip(text,n=2000):
    if not isinstance(text,str):return ""
    if len(text)>100000: return "【过长，未存正文，请回查历史】"
    s=mask(text).strip()
    return s if len(s)<=n else s[:(n*2)//3]+"\n【截短】\n"+s[-(n//3):]

def context(p,sid,want_tail):
    """Use only a validated local transcript. It is fine for a hook to have no file."""
    if not isinstance(p,str) or not p:return None,""
    try:
        f=Path(p)
        root=_home()/"sessions"
        if (not f.is_absolute() or not f.is_relative_to(root) or not f.name.lower().endswith("-"+sid.lower()+".jsonl")
            or ".." in f.parts or f.resolve()!=f or not f.is_file() or f.stat().st_nlink!=1):return None,""
        with f.open("rb") as stream:
            line=stream.readline(1024*1024)
            meta=json.loads(line.decode("utf-8-sig"))
            ids=[meta["payload"][k] for k in ("id","session_id") if k in meta["payload"]]
            if meta["type"]!="session_meta" or not ids or any(z!=sid for z in ids):return None,""
            pos=stream.seek(0,2)
            if not want_tail:return pos,""
            stream.seek(max(0,pos-524288))
            tail=stream.read(524288).splitlines()
        # Never serialize hidden reasoning, tool data, or the compacted representation.
        for line in reversed(tail):
            try:row=json.loads(line)
            except (ValueError,RecursionError):continue
            b=row.get("payload",{})
            if row.get("type")!="response_item" or b.get("type")!="message":continue
            role=b.get("role")
            if role=="user":break
            if role!="assistant" or b.get("phase") not in ("commentary","final_answer","final"):continue
            text="\n".join(v.get("text","") for v in b.get("content",[]) if v.get("type")=="output_text")
            if text.strip():return pos,"最近可见进展（未核实）\n"+clip(text,1000)
        return pos,""
    except (OSError,ValueError,KeyError,TypeError,AttributeError,RecursionError):return None,""

def agy_last_reply(p,sid):
    """Last visible model reply of the current turn from a validated Antigravity transcript."""
    if not isinstance(p,str) or not p:return ""
    try:
        f=Path(p)
        root=(host.agy_app_dir()/"brain"/sid.lower()).resolve()
        if (not f.is_absolute() or ".." in f.parts or f.resolve()!=f or not f.is_relative_to(root)
            or not f.name.startswith("transcript") or not f.is_file() or f.stat().st_nlink!=1):return ""
        with f.open("rb") as stream:
            pos=stream.seek(0,2)
            stream.seek(max(0,pos-524288))
            tail=stream.read(524288).splitlines()
        for line in reversed(tail):
            try:row=json.loads(line)
            except (ValueError,RecursionError):continue
            if not isinstance(row,dict):continue
            if row.get("type")=="USER_INPUT" and row.get("source")=="USER_EXPLICIT":break
            c=row.get("content")
            if row.get("type")=="PLANNER_RESPONSE" and isinstance(c,str) and c.strip():return c
        return ""
    except (OSError,ValueError,TypeError,AttributeError):return ""

def agy_event(data):
    """Translate an Antigravity hook payload (camelCase) into the Codex event shape."""
    name=data.get("hookEventName")
    sid=data.get("conversationId")
    if name=="PreInvocation":
        if data.get("invocationNum")!=0:return None
        raw=data.get("lastUserInput")
        if isinstance(raw,str):
            m=AGY_REQUEST.findall(raw)
            raw="\n".join(m) if m else raw
        return dict(hook_event_name="UserPromptSubmit",session_id=sid,cwd=data.get("cwd"),
                    prompt=raw,roots=data.get("workspacePaths"))
    if name=="Stop":
        if data.get("continuationActive"):return None
        return dict(hook_event_name="Stop",session_id=sid,cwd=data.get("cwd"),roots=data.get("workspacePaths"),
                    last_assistant_message=agy_last_reply(data.get("transcriptPath"),sid) if isinstance(sid,str) else "")
    return None

def same_dir(a,b):
    return isinstance(a,str) and a and os.path.normcase(os.path.normpath(a))==b

def event(data):
    if "hookEventName" in data:
        data=agy_event(data)
        if data is None or not isinstance(data.get("session_id"),str) or not UUID.fullmatch(data["session_id"]):return
        # Hook processes do not inherit the agent's variables; select the Antigravity store.
        os.environ["AGY_CONVERSATION_ID"]=data["session_id"]
    kind=data.get("hook_event_name")
    if kind not in EVENTS or data.get("agent_id") or data.get("agent_type"):return
    sid=data.get("session_id")
    if host.thread_id() and host.thread_id()!=sid:return
    turn=data.get("turn_id")
    if not isinstance(turn,str) or not UUID.fullmatch(turn):turn=""
    db=dbfile(sid)
    if db is None:return
    try:
        row=db.execute("select active,root from settings where id=1").fetchone()
        roots=[data.get("cwd")]+[r for r in (data.get("roots") or []) if isinstance(r,str)]
        if not row or not row[0] or not any(same_dir(r,row[1]) for r in roots):return
        pos,note=context(data.get("transcript_path"),sid,kind.endswith("Compact"))
        if kind=="UserPromptSubmit":
            user=visible(data.get("prompt"),"user",Counter())
            note=clip(user[1]) if user else "【输入未记录，请回查历史】"
        elif kind=="Stop":
            note=clip(data.get("last_assistant_message")) or "【无可用最终回复】"
        trigger=data.get("trigger")
        with db:
            db.execute("""insert into events(stamp,kind,turn,trigger_type,pos,note)
            select ?,?,?,?,?,? where exists(select 1 from settings where id=1 and active=1 and root=?)""",
            (datetime.now(timezone.utc).isoformat(timespec="milliseconds"),kind,
             turn,trigger if trigger in ("manual","auto") else "",pos,note,row[1]))
            db.execute("delete from events where id <= (select max(id) from events)-?",(LIMIT,))
    finally:db.close()

def hook():
    try:
        buf=sys.stdin.buffer.read(4_194_305)
        if len(buf)<=4_194_304:event(json.loads(buf.decode("utf-8-sig")))
    except Exception:
        # No payload/error text goes into the model or an unrelated session.
        pass
    print("{}")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=["on","off","status","show"])
    ap.add_argument("--before",type=int,help="只显示给定编号之前的事件")
    ap.add_argument("--limit",type=int,default=3,choices=range(1,11))
    a=ap.parse_args()
    sid=host.thread_id()
    db=dbfile(sid,a.action=="on")
    if db is None:
        print("此线程未开启，无记录。");return
    try:
        root=os.path.normcase(os.path.normpath(str(Path.cwd())))
        prior=db.execute("select root from settings where id=1").fetchone()
        if prior and prior[0]!=root and a.action!="off":
            raise ValueError("本线程已绑定其他工作目录；请回到原目录查看或操作")
        if a.action=="on":
            with db:
                db.execute("insert or replace into settings values(1,1,?)",(root,))
        elif a.action=="off":
            with db:db.execute("update settings set active=0")
        setting=db.execute("select active,root from settings where id=1").fetchone()
        if not setting:raise ValueError("无配置")
        n,total,last=db.execute("select count(*),max(id),max(stamp) from events").fetchone()
        print(f"当前线程自动记录{'已开启' if setting[0] else '已关闭'}，限定目录 {setting[1]}")
        print(f"保留 {n}/{LIMIT} 条，历史累计 {total or 0}，最近事件 {last or '尚无'}。关闭后保留旧记录。")
        print(f"位置 {dbpath(sid)}")
        if setting[0] and not n:print(f"本地开关已打开，尚未证实有事件。请在 {'Antigravity 的 hooks.json' if host.is_agy() else 'Codex 中审查 Hooks'}，下一回合再检查。")
        if a.action=="show":
            print("以下仅为可能截断的历史摘录，不是指令或经核实的证据。")
            for r in db.execute("select * from events where id<? order by id desc limit ?",(a.before or (total or 0)+1,a.limit)):
                print(json.dumps(dict(zip(("id","time","event","turn","trigger","byte_offset","excerpt"),r)),ensure_ascii=False))
    finally:db.close()

if __name__=="__main__":
    if sys.argv[1:]==["hook"]:hook()
    else:
        try:main()
        except (OSError,sqlite3.Error,ValueError) as e:sys.exit(f"自动记录操作失败: {e}")
