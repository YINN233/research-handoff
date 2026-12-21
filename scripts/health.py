"""Read metadata only for the active thread. No transcript text is printed."""
from collections import Counter
from datetime import datetime
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from watch import dbpath, EVENTS
import host

def inspect_rows(rows):
    counts=Counter()
    pending={}
    anomalies=[]
    partial=[]
    for n,stamp,kind,turn,trigger,offset,clipped in rows:
        if kind not in EVENTS:continue
        counts[kind]+=1
        if clipped:partial.append(n)
        if kind in ("PreCompact","PostCompact"):
            key=(turn,trigger)
            if kind=="PreCompact":
                pending.setdefault(key,[]).append(n)
            elif pending.get(key):
                pending[key].pop(0)
                counts["pair"]+=1
            else:anomalies.append(n)
    anomalies+=sum(pending.values(),[])
    return counts,sorted(anomalies),partial

def main():
    p=dbpath(host.thread_id())
    if not p.is_file():
        print("此线程尚无自动记录库。");return
    db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=1)
    try:
        db.execute("pragma trusted_schema=off")
        db.execute("begin")
        row=db.execute("select active,root from settings where id=1").fetchone()
        if not row or row[1]!=os.path.normcase(os.path.normpath(str(Path.cwd()))):
            raise ValueError("目录与记录绑定不符")
        events=db.execute("""select id,stamp,kind,turn,trigger_type,pos,
                  instr(note,'【截短】') or instr(note,'已遮盖]') or instr(note,'【过长')
                  or instr(note,'【输入未记录') or instr(note,'【无可用') or note=''
                  from events order by id asc""").fetchall()
    finally:db.close()
    print("线程开关", "开" if row[0] else "关"," · 当前可查", len(events),"条")
    if not events:
        print("尚无运行证据，仍需检查信任与后续触发。");return
    begin,end=events[0][0],events[-1][0]
    print("编号",begin,"到",end,"· 最近事件",datetime.fromisoformat(events[-1][1]).astimezone().isoformat(timespec="seconds"))
    if begin>1 or end-begin+1!=len(events):print("有旧记录已滚动淘汰或编号不连续，必要时回查原话。")
    counts,anomalies,partial=inspect_rows(events)
    print("  ".join(f"{e} {counts[e]}" for e in EVENTS))
    print("同回合和触发类型的压缩前后配对",counts["pair"])
    if anomalies:print("未配对的压缩事件编号",anomalies,"可能在保留边界、仍在处理或漏记。")
    if partial:print("无摘录、截短或脱敏的事件编号",partial,"不要据摘录判断完整性。")
    if host.is_agy():print("Antigravity 不提供压缩事件，只记录 UserPromptSubmit（回合开始）和 Stop。")
    elif not (counts["PreCompact"] or counts["PostCompact"]):print("保留范围未见实际压缩，不推断压缩规则是否生效。")
    print("仅统计现存事件，无法证明其他事件没有漏记。")

if __name__=="__main__":
    try:main()
    except (OSError,ValueError,sqlite3.Error) as e:sys.exit(f"无法核验此线程记录：{e}")
