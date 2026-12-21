"""Structural review checks for deep handoffs. No text is fetched from another thread."""
from pathlib import Path
import json
import os
import re
import subprocess
import sys

NAME = "08_TRACE.json"

def inventory(through=None):
    """Ask the current-thread reader for identifiers only. Never import chat text."""
    if not os.environ.get("CODEX_THREAD_ID"):
        return {"users":[],"gap":"当前环境没有可核对的线程 ID"}
    try:
        r=subprocess.run([sys.executable,"-I","-B","-S","-X","utf8",
                          str(Path(__file__).resolve().with_name("history.py")),"--inventory",
                          *([] if through is None else ["--through",str(through)])],
                         timeout=90,capture_output=True,check=True)
        data=json.loads(r.stdout)
        if (data["thread"].lower()!=os.environ["CODEX_THREAD_ID"].lower()
            or not all(type(v) is int and 0<v<=data["through"] for v in data["users"])):
            raise ValueError
        counts={k:v for k,v in data["gaps"].items() if type(v) is int and v>0}
        result={"users":data["users"],"through":data["through"],"gaps":counts,"users_digest":data.get("users_digest")}
        if not data["users"]:result["gap"]="未识别到可核对的用户消息"
        return result
    except (KeyError,ValueError,OSError,TypeError,AttributeError,subprocess.SubprocessError):
        return {"users":[],"gap":"本地历史读取失败，请用当前线程的分页接口或可靠原始材料补查"}

def template():
    return {"goals":[{"id":"U1","lines":[],"source":"【待填写】","state":"active"}],
            "excluded":[],
            "claims":[{"id":"C1","goals":["U1"],"state":"unknown","files":[],"basis":"【待填写】"}],
            "review":"【待填写】","limits":"【待填写】"}

def unique(pairs):
    obj={}
    for k,v in pairs:
        if k in obj:raise ValueError("JSON 有重复键，拒绝静默覆盖")
        obj[k]=v
    return obj

def textok(t):
    return isinstance(t,str) and t.strip().lower() not in ("","-","n/a","todo","tbd","待填写","无") and "【待填写】" not in t

def need(value,message):
    if not value:raise ValueError(message)

def has_id(content,code):
    return bool(re.search(r"(?<![a-zA-Z0-9_])"+re.escape(code)+r"(?![a-zA-Z0-9_])",content))

def validate(trace,docs,history,files):
    """Validate cross-links, NOT truth, independence or semantic completeness."""
    need(isinstance(trace,dict),"08 必须是一个 JSON 对象")
    goals=trace.get("goals");claims=trace.get("claims")
    need(isinstance(goals,list) and goals,"08 缺少目标与约束 goals")
    need(isinstance(claims,list) and claims,"08 缺少待核主张 claims，可记录 unknown")
    need(isinstance(trace.get("excluded"),list),"08 的 excluded 应为列表")
    need(textok(trace.get("review")) and textok(trace.get("limits")),"请说明复核发现和局限")
    expected=set(history["users"])
    seen=set();excluded=set();ids={};findings=set()
    for g in goals:
        need(isinstance(g,dict),"goals 每项应为对象")
        code=g.get("id","")
        need(isinstance(code,str) and re.fullmatch(r"U[1-9][0-9]*",code) and code not in ids,"目标 ID 应唯一，如 U1")
        ids[code]=g
        need(has_id(docs["01_USER_INTENT.md"],code),f"01 未列出 {code}")
        state=g.get("state")
        need(state in ("active","replaced","open","rejected"),f"{code} 的 state 不正确")
        need((state=="replaced")==("by" in g),f"{code} 仅被取代时填写 by")
        need(textok(g.get("source")),f"{code} 缺少可追溯原话位置")
        lines=g.get("lines")
        need(isinstance(lines,list) and all(type(x) is int and x in expected for x in lines),f"{code} 引用了无效的原始行号")
        if expected and not lines:
            need(textok(g.get("external")),f"{code} 若来自前一版或其他授权材料，请填 external 说明")
        seen.update(lines)
    for code,g in ids.items():
        chain={code}
        while g["state"]=="replaced":
            new=g["by"]
            need(isinstance(new,str) and new in ids and new not in chain,f"{code} 的取代链丢失或循环")
            chain.add(new);g=ids[new]
    current={k for k,v in ids.items() if v["state"] in ("active","open")}
    need(current,"未列出现行目标或仍待确认的目标")
    for e in trace["excluded"]:
        need(isinstance(e,dict) and textok(e.get("why")),"未纳入的原话必须说明原因")
        rows=e.get("lines")
        need(isinstance(rows,list) and rows and all(type(x) is int and x in expected for x in rows),"排除项必须使用本次可见行号")
        need(not (set(rows)&(seen|excluded)),"一条消息不能同时纳入和排除或重复排除")
        excluded.update(rows)
    missing=sorted(expected-seen-excluded)
    need(not missing,f"仍有 {len(missing)} 条用户消息未核对，例如原始行 {missing[:12]}")
    need(not expected or seen,"不能把整段可用历史都标为无关")
    mapped=set()
    for c in claims:
        need(isinstance(c,dict),"claims 每项应为对象")
        code=c.get("id","")
        need(isinstance(code,str) and re.fullmatch(r"C[1-9][0-9]*",code) and code not in findings,"主张 ID 应唯一，如 C1")
        findings.add(code)
        need(has_id(docs["05_PREVIOUS_JUDGMENTS.md"],code),f"05 未解释 {code}")
        state=c.get("state")
        need(state in ("supported","limited","conflict","unknown"),f"{code} 主张状态无效")
        links=c.get("goals")
        need(isinstance(links,list) and links and all(isinstance(x,str) and x in ids for x in links),f"{code} 引用了未知目标")
        if state=="supported":
            need(all(ids[x]["state"]=="active" for x in links),f"{code} 不能用失效、否决或待定的约束支持现行结论")
        mapped.update(links)
        paths=c.get("files")
        need(isinstance(paths,list) and all(isinstance(p,str) and p in files for p in paths),f"{code} 引用的证据未登记或路径不匹配")
        need(state=="unknown" or paths,f"{code} 无文件依据，只能标为 unknown")
        need(textok(c.get("basis")),f"{code} 缺少复算口径、反证或不确定原因")
    need(current<=mapped,f"当前约束还未关联到判断或证据缺口 {sorted(current-mapped)}")
    return len(seen),len(excluded),len(findings)

def unchanged(m):
    snap=m["history"]
    if not snap.get("through"):return
    need(m.get("thread")==os.environ.get("CODEX_THREAD_ID"),"封存线程与建档不一致，不能核对最后的用户修订")
    fresh=inventory()
    need(fresh.get("through",0)>=snap["through"],"原始记录已缩短或暂时无法复查，请重新核对")
    need(fresh["users"]==snap["users"],"建档后有新增或变动的用户发言。请执行 refresh 后核对新增要求、更新复核结论")
    if snap.get("users_digest"):
        need(fresh.get("users_digest")==snap["users_digest"],"同一位置的用户发言发生改写，请重新建档并核查。")
