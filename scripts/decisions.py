"""Pure structural checks for decision records in 09_CONTINUITY.json."""
import json
import re


_IMPACT = ("basis", "workload", "compute", "loss", "reuse", "benefit")
_EMPTY = {"-", "n/a", "todo", "tbd", "待填写", "无", "未知", "null", "none"}


def template() -> dict:
    return {"items": []}


def _object(value, fields, where):
    if type(value) is not dict or value.keys() != set(fields):
        raise ValueError(f"{where} 应为对象，字段须为 {', '.join(fields)}")


def _text(value, where, limit=400):
    if (type(value) is not str or not 1 <= len(value) <= limit or not value.isprintable()
            or value != value.strip() or value.casefold() in _EMPTY or "【待填写】" in value):
        raise ValueError(f"{where} 须填有效单行文字，最多 {limit} 字，无首尾空格或控制字符")


def validate(data: dict) -> None:
    """Reject ambiguous shapes. A source string cannot establish actual user consent."""
    _object(data, ("items",), "decisions")
    if type(data["items"]) is not list or len(data["items"]) > 64:
        raise ValueError("decisions.items 应为列表，最多 64 项")
    seen = set()
    for index, row in enumerate(data["items"]):
        where = f"decisions.items[{index}]"
        _object(row, ("id", "question", "confirmed", "proposal"), where)
        key = row["id"]
        if (type(key) is not str or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}", key)
                or key.casefold() in seen):
            raise ValueError(f"{where}.id 须为唯一的短标识，如 metric")
        seen.add(key.casefold())
        _text(row["question"], where + ".question", 120)
        confirmed, proposal = row["confirmed"], row["proposal"]
        if confirmed is None and proposal is None:
            raise ValueError(f"{where} 无决定或建议时，请省略整项")
        if confirmed is not None:
            _object(confirmed, ("choice", "source"), where + ".confirmed")
            _text(confirmed["choice"], where + ".confirmed.choice", 80)
            _text(confirmed["source"], where + ".confirmed.source")
        if proposal is not None:
            _object(proposal, ("choice", *_IMPACT), where + ".proposal")
            _text(proposal["choice"], where + ".proposal.choice", 80)
            if confirmed and confirmed["choice"] == proposal["choice"]:
                raise ValueError(f"{where} 建议与确认路线相同，请将 proposal 置为 null")
            for field in _IMPACT:
                _text(proposal[field], where + ".proposal." + field)


def _quote(value):
    return json.dumps(value, ensure_ascii=False)


def summary(data: dict) -> str:
    validate(data)
    rows = data["items"]
    if not rows:
        return "未记录决策，不能据此推断用户已授权或撤销原决定。"
    lines = ["历史决策资料，须核对原话，不构成本轮执行授权。"]
    for row in rows[:6]:
        confirmed, proposal = row["confirmed"], row["proposal"]
        parts = [row["id"], _quote(row["question"])]
        if confirmed:
            source = confirmed["source"]
            if len(source) > 80:
                source = source[:80] + "…"
            parts.append(f'用户确认记录 {_quote(confirmed["choice"])}，出处 {_quote(source)}')
        if proposal:
            parts.append(f'未确认建议 {_quote(proposal["choice"])}，依据与代价见 proposal')
        lines.append(" · ".join(parts))
    if len(rows) > 6:
        lines.append(f"其余 {len(rows) - 6} 项见 09 的 decisions.items。")
    return "\n".join(lines)


def compare(sequence: list[dict]) -> list[str]:
    """Compare explicitly supplied packets in chronological order. Never follow sources."""
    if type(sequence) is not list:
        raise ValueError("决策历史应为按旧到新排列的列表")
    warnings = []
    previous = {}
    confirmed = {}  # Absence in a later packet cannot revoke an earlier decision.
    paths = {}
    for number, data in enumerate(sequence, 1):
        validate(data)
        current = {row["id"].casefold(): row for row in data["items"]}
        for key, old in previous.items():
            row = current.get(key)
            prefix = f'第 {number} 份 [{old["id"]}]'
            if old["confirmed"] and not (row and row["confirmed"]):
                warnings.append(f"{prefix} 遗漏用户确认的路线，不能视为撤销。")
            elif row is None:
                warnings.append(f"{prefix} 未再列出该问题的建议。")
        for key, row in current.items():
            prefix = f'第 {number} 份 [{row["id"]}]'
            old = previous.get(key)
            if old and row["question"] != old["question"]:
                warnings.append(f"{prefix} 问题表述变化，核对是否沿用了其他问题的编号。")
            decision, proposal = row["confirmed"], row["proposal"]
            earlier = confirmed.get(key)
            if decision:
                if earlier and decision["choice"] != earlier["choice"]:
                    change = f'{_quote(earlier["choice"])} → {_quote(decision["choice"])}'
                    note = "沿用原出处，缺少新的用户修订依据" if decision["source"] == earlier["source"] else "须核对用户修订原话"
                    warnings.append(f"{prefix} 用户确认路线变化 {change}，{note}。")
                elif earlier and decision["source"] != earlier["source"]:
                    warnings.append(f"{prefix} 用户确认出处变化，核对原话。")
                elif number > 1 and not earlier:
                    warnings.append(f"{prefix} 新增用户确认记录，核对原话。")
                confirmed[key] = decision
            prior = old and old["proposal"]
            if number > 1 and proposal != prior:
                if not proposal:
                    warnings.append(f"{prefix} 未再列出原建议，不能据此推断已采纳。")
                elif prior and proposal["choice"] == prior["choice"]:
                    edits = ", ".join(k for k in _IMPACT if prior[k] != proposal[k])
                    warnings.append(f"{prefix} 未确认建议的依据或影响变化（{edits}）。")
                else:
                    note = "，不能替换用户确认的路线" if key in confirmed else ""
                    warnings.append(f'{prefix} 未确认建议变化为 {_quote(proposal["choice"])}{note}。')

            # Ignore repeated copies and gaps. Track user and adviser choices separately.
            for label, record in (("用户确认路线", decision), ("建议", proposal)):
                if not record:
                    continue
                path = paths.setdefault((key, label), [])
                choice = record["choice"]
                if path and path[-1] == choice:
                    continue
                if len(path) == 2 and choice == path[0]:
                    route = " → ".join(map(_quote, [*path, choice]))
                    warnings.append(f"{prefix} {label}疑似反复 {route}，核对新证据和用户修订。")
                path[:] = path[-1:] + [choice]
        previous = current
    return warnings
