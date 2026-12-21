"""Manage only this installed skill's hooks. Never grant trust or change unrelated settings."""
from pathlib import Path
import sys
import os
import json
import argparse
import shutil
import uuid
import shlex
import re

def refuse(s):
    raise SystemExit(s)

def cmd(script):
    exe=str(Path(sys.executable).resolve())
    if os.name=="nt":
        # Absolute paths. The direct form also works in cmd.exe on simple paths.
        if re.search(r"[$&|<>^!()%\"'"+chr(96)+r"\r\n]",str(script)+exe):
            refuse("安装路径包含需特殊处理的 shell 字符，请手动审查")
        if " " in exe: exe="& '"+exe+"'"
        target='"'+str(script)+'"'
    else:
        exe=shlex.quote(exe);target=shlex.quote(str(script))
    return f"{exe} -I -B -S -X utf8 {target} hook"

def agy_main(action):
    """Antigravity: one named hook in ~/.gemini/config/hooks.json (PreInvocation + Stop)."""
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    config=Path(os.environ.get("AGY_CONFIG_DIR") or Path.home()/".gemini"/"config").resolve()
    target=config/"hooks.json"
    if target.is_symlink() or target.resolve()!=target:refuse("hooks.json 是链接，未修改")
    s=config/"skills"/"research-handoff"/"scripts"/"watch.py"
    if not s.is_file() or s.resolve()!=s or s.parent!=Path(__file__).resolve().parent:
        refuse("请先安装到 ~/.gemini/config/skills/research-handoff，随后运行已安装的 register.py")
    exe=str(Path(sys.executable).resolve())
    # Hooks run with the directory of hooks.json as working directory, via cmd /c on Windows.
    # A leading quote would be stripped by cmd /c, so neither part may need quoting.
    if re.search(r"[\s$&|<>^!()%\"'"+chr(96)+r"]",exe):
        refuse("Python 路径包含空格或特殊字符，请手动登记")
    command=f"{exe} -I -B -S -X utf8 skills/research-handoff/scripts/watch.py hook"
    entry={"type":"command","command":command,"timeout":6}
    spec={"PreInvocation":[entry],"Stop":[entry]}
    before=target.read_bytes() if target.exists() else None
    obj=json.loads(before.decode("utf-8-sig")) if before is not None else {}
    if not isinstance(obj,dict):refuse("hooks.json 格式异常，未修改")
    present=obj.get("research-handoff")
    if present is not None and present!=spec:refuse("发现自定义或不同版本的 research-handoff Hook，未改动配置")
    changed=False
    if action=="install" and present is None:obj["research-handoff"]=spec;changed=True
    if action=="remove" and present is not None:obj.pop("research-handoff");changed=True
    if changed:
        out=(json.dumps(obj,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
        if before is not None:
            backup=target.with_name("hooks.json.before-handoff-"+uuid.uuid4().hex[:10]+".bak")
            shutil.copy2(target,backup)
            print("原配置备份",backup)
        if before!=(target.read_bytes() if target.exists() else None):refuse("配置已变更，停止覆盖。")
        tmp=target.with_name(".hooks-"+uuid.uuid4().hex+".tmp")
        with tmp.open("xb") as f:f.write(out)
        os.replace(tmp,target)
        print("已登记 PreInvocation 与 Stop 两条规则，新开对话后生效。" if action=="install" else "已解除本工具的事件登记，保留既有记录。")
    else:print(f"已登记 {2 if present is not None else 0}/2，未修改配置。该数字不代表已经触发。")
    print(target)
    print(command)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=["install","remove","status"])
    a=ap.parse_args()
    if os.environ.get("AGY_CONVERSATION_ID"):
        return agy_main(a.action)
    home=Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").resolve()
    target=home/"hooks.json"
    if target.is_symlink() or target.resolve()!=target:refuse("hooks.json 是链接，未修改")
    s=home/"skills"/"research-handoff"/"scripts"/"watch.py"
    if not s.is_file() or s.resolve()!=s or s.parent!=Path(__file__).resolve().parent:
        refuse("请先安装到 CODEX_HOME/skills/research-handoff，随后运行已安装的 register.py")
    command=cmd(s)
    entry={"type":"command","command":command,"timeout":6}
    before=target.read_bytes() if target.exists() else None
    obj=json.loads(before.decode("utf-8-sig")) if before is not None else {}
    events=obj.setdefault("hooks",{})
    changed=False
    present=[]
    for name in ("UserPromptSubmit","PreCompact","PostCompact","Stop"):
        groups=events.get(name,[])
        match=[]
        for i,g in enumerate(groups):
            for h in g["hooks"]:
                if str(s) in h.get("command","") or str(s) in h.get("commandWindows",""):
                    if g!={"hooks":[entry]}:refuse("发现自定义或不同版本的同名 Hook，未改动配置")
                    match.append(i)
        if len(match)>1:refuse("发现重复定义，请先审查")
        if match:present.append(name)
        if a.action=="install" and not match:
            events.setdefault(name,[]).append({"hooks":[entry]});changed=True
        if a.action=="remove" and match:
            groups.pop(match[0])
            if not groups:events.pop(name)
            changed=True
    if changed:
        out=(json.dumps(obj,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
        if before is not None:
            backup=target.with_name("hooks.json.before-handoff-"+uuid.uuid4().hex[:10]+".bak")
            shutil.copy2(target,backup)
            print("原配置备份",backup)
        if before!=(target.read_bytes() if target.exists() else None):refuse("配置已变更，停止覆盖。")
        tmp=target.with_name(".hooks-"+uuid.uuid4().hex+".tmp")
        with tmp.open("xb") as f:f.write(out)
        os.replace(tmp,target)
        print("已登记 4 条规则，仍需用户在 Codex 里审查信任。" if a.action=="install" else "已解除本工具的事件登记，保留既有记录。")
    else:print(f"已登记 {len(present)}/4，未修改配置。该数字不代表已经信任。")
    print(target)
    print(command)

if __name__=="__main__":
    try:main()
    except (ValueError,AttributeError,OSError,KeyError,TypeError) as e:refuse(f"配置未完成，请检查配置或权限: {e}")
