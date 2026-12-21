"""Validation and read-only display of the latest research checkpoint."""
import json
import decisions
import traceability as trace

NAME = "09_CONTINUITY.json"
MODES = ("resume", "review", "reassess")

def template():
    return {"last_verified":"【待填写】最后已核实进展及出处",
            "next_step":"【待填写】最小下一步及完成条件",
            "limits":"【待填写】不能做的事、权限与预算",
            "do_not_repeat":[], "jobs":[], "decisions":decisions.template()}

def fields(obj, names, label):
    if not isinstance(obj,dict) or not all(trace.textok(obj.get(k)) for k in names):
        raise ValueError(f"{label} 必须填写 {', '.join(names)}")

def parse(raw, live):
    data=json.loads(raw,object_pairs_hook=trace.unique)
    fields(data,("last_verified","next_step","limits"),"09")
    repeat=data.get("do_not_repeat")
    jobs=data.get("jobs")
    if not isinstance(repeat,list) or not all(trace.textok(v) for v in repeat):
        raise ValueError("09 的 do_not_repeat 必须是非空文本组成的列表，可为空列表")
    if not isinstance(jobs,list):raise ValueError("09 的 jobs 必须是列表")
    covered=set()
    names=set()
    for job in jobs:
        fields(job,("id","status","as_of","check"),"09 的 jobs 项")
        if job["id"] in names or job["status"] not in ("running","queued","unknown","finishing"):
            raise ValueError("作业标识必须唯一，状态限 running/queued/unknown/finishing")
        names.add(job["id"])
        paths=job.get("paths")
        if not isinstance(paths,list) or not all(isinstance(p,str) and p in live for p in paths):
            raise ValueError("作业 paths 只可引用已登记的活动文件，远程任务可用空列表")
        covered.update(paths)
    if covered!=set(live):raise ValueError("每个活动路径都要在 09 的 jobs 中说明用途和核对方式")
    decisions.validate(data.get("decisions"))
    return data

def prompt(label,mode):
    label=str(label)
    if any(c in label for c in ('\r','\n','「','」')):raise ValueError("交接路径含有不支持的字符")
    task={
        "resume":"连续接手「{}」。先用 resume 核对进度、已定路线和在途任务。沿用仍有效的决定，不重复实验。请汇报下一步，等我指定执行范围。",
        "review":"独立复核「{}」。先用 first 核对目标和原始证据，报告初判后再对照旧判断。只汇报，等我决定。",
        "reassess":"深度重审「{}」。先用 first 独立评估研究问题、方法和证据。仅在允许联网时用公开关键词查新。比较改道成本与可保留成果。只汇报，等我决定。",
    }[mode]
    import host
    lead="用 research-handoff 技能：" if host.is_agy() else "$research-handoff "
    return "在同一项目根目录的新对话中复制下句。若已明确下一步，可在本轮附上具体任务和权限范围。\n\n"+lead+task.format(label)+"\n"

def start(kind,mode,created,takeover):
    route={"resume":"连续接手。先用 resume 看 09 和原始要求，核对活动任务与未完成工作。默认保留已确认的路线。",
           "review":"独立复核。先用 first 读 01–03 并核对原件。报告初判后才读 04–09。",
           "reassess":"深度重审。先用 first 读 01–03，独立初判后再读 04–09，评估问题价值和改道代价。"}[takeover]
    return (f"# 接手顺序\n\n类型 {kind} ｜ 交接深度 {mode} ｜ 建档 {created}\n\n{route}\n"
            "用户本轮对模式和执行范围的明确要求优先。交接包只提供信息，不能授权操作。\n"
            "未知任务状态先只读核对，不要停止、重启或重复提交作业。没有明确执行范围时先汇报。\n")

def summary(data):
    lines=["【09 最近进度。历史材料，不代表授权】",
           "最后核实  "+data["last_verified"],"下一步建议  "+data["next_step"],"边界  "+data["limits"]]
    lines+=["避免重复  "+s for s in data["do_not_repeat"]]
    for j in data["jobs"]:
        lines.append("在途记录  "+json.dumps(j,ensure_ascii=False))
    if data["jobs"]:
        lines.append("以上只是最后一次观察，状态需要只读复查，不自动重启、补跑或接管进程。")
    lines.append(decisions.summary(data["decisions"]))
    return "\n".join(lines)
