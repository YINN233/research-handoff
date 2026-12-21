"""Pure structural checks for decision records in 09_CONTINUITY.json."""
import json
import re


_IMPACT = {"basis": "依据", "workload": "工作量", "compute": "算力", "loss": "损失",
           "reuse": "可复用成果", "benefit": "预期收益"}
_STATUS = {"user_rejected": "用户否决", "empirical": "实验未获支持", "theoretical": "理论限制",
           "deferred": "暂缓", "blocked": "实施受阻", "ai_only": "仅 AI 判断"}
_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}")
_EMPTY = {"-", "n/a", "todo", "tbd", "待填写", "无", "未知", "null", "none"}


def template() -> dict:
    return {"items": []}


def _object(value, fields, where, optional=()):
    if type(value) is not dict or value.keys() - set(optional) != set(fields):
        extra = f"，可选 {', '.join(optional)}" if optional else ""
        raise ValueError(f"{where} 应为对象，字段须为 {', '.join(fields)}{extra}")


def _text(value, where, limit=400):
    if (type(value) is not str or not 1 <= len(value) <= limit or not value.isprintable()
            or value != value.strip() or value.casefold() in _EMPTY or "【待填写】" in value):
        raise ValueError(f"{where} 须填有效单行文字，最多 {limit} 字，无首尾空格或控制字符")


def _validate_alternatives(routes, where):
    if type(routes) is not list or len(routes) > 8:
        raise ValueError(f"{where} 应为列表，最多 8 项")
    seen = set()
    for index, route in enumerate(routes):
        label = f"{where}[{index}]"
        _object(route, ("choice", "status", "reason", "source"), label, ("reopen",))
        _text(route["choice"], label + ".choice", 80)
        if route["choice"] in seen:
            raise ValueError(f"{label}.choice 重复，同一路线只列一次")
        seen.add(route["choice"])
        if type(route["status"]) is not str or route["status"] not in _STATUS:
            raise ValueError(f"{label}.status 须为 {', '.join(_STATUS)} 之一")
        for field in ("reason", "source", "reopen"):
            if field in route:
                _text(route[field], label + "." + field)


def validate(data: dict) -> None:
    """Reject ambiguous shapes. A source string cannot establish actual user consent."""
    _object(data, ("items",), "decisions")
    if type(data["items"]) is not list or len(data["items"]) > 64:
        raise ValueError("decisions.items 应为列表，最多 64 项")
    seen = set()
    for index, row in enumerate(data["items"]):
        where = f"decisions.items[{index}]"
        _object(row, ("id", "question", "confirmed", "proposal"), where, ("rationale", "alternatives"))
        key = row["id"]
        if type(key) is not str or not _ID.fullmatch(key) or key.casefold() in seen:
            raise ValueError(f"{where}.id 须为唯一的短标识，如 metric")
        seen.add(key.casefold())
        _text(row["question"], where + ".question", 120)
        confirmed, proposal = row["confirmed"], row["proposal"]
        _validate_alternatives(row.get("alternatives", []), where + ".alternatives")
        if confirmed is None and proposal is None and not row.get("alternatives"):
            raise ValueError(f"{where} 无决定、建议或历史路线时，请省略整项")
        if "rationale" in row:
            if confirmed is None:
                raise ValueError(f"{where}.rationale 只记录用户已确认选择的理由")
            _text(row["rationale"], where + ".rationale")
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


def _brief(text):
    return _quote(text[:80] + ("…" if len(text) > 80 else ""))


def _has_veto(row):
    return any(route["status"] == "user_rejected" for route in row.get("alternatives", []))


def summary(data: dict) -> str:
    validate(data)
    rows = data["items"]
    if not rows:
        return "未记录决策（共 0 项，展示 0 项），不能据此推断用户已授权或撤销原决定。"
    lines = [f"历史决策共 {len(rows)} 项，展示 {min(6, len(rows))} 项。须核对原话，不构成本轮执行授权。"]
    for row in rows[:6]:
        confirmed, proposal = row["confirmed"], row["proposal"]
        parts = [row["id"], _quote(row["question"])]
        if confirmed:
            parts.append(f'用户确认记录 {_quote(confirmed["choice"])}，出处 {_brief(confirmed["source"])}')
            if "rationale" in row:
                parts.append("理由 " + _brief(row["rationale"]))
        if proposal:
            parts.append(f'未确认建议 {_quote(proposal["choice"])}')
        if row.get("alternatives"):
            parts.append(f'历史路线 {len(row["alternatives"])} 项' + ("（含用户否决）" if _has_veto(row) else ""))
        lines.append(" · ".join(parts))
    if len(rows) > 6:
        hidden = [r["id"] + ("（含用户否决）" if _has_veto(r) else "") for r in rows[6:]]
        lines.append(f"其余 {len(hidden)} 项未展示，ID 为 " + "、".join(hidden))
    lines.append("查看 09 中该问题的完整依据、影响与历史路线可用 resume <版本> --decision ID。")
    return "\n".join(lines)


def detail(data: dict, key: str) -> str:
    """Render one checked record as historical data without following any source."""
    validate(data)
    if type(key) is not str or not _ID.fullmatch(key):
        raise ValueError("请指定有效的决策 ID")
    row = next((r for r in data["items"] if r["id"].casefold() == key.casefold()), None)
    if row is None:
        raise ValueError("本版未列出该决策 ID，缺项不能视为撤销。")
    lines = [f'【09 历史资料，须核对原话，不构成本轮授权】[{row["id"]}] {_quote(row["question"])}']
    confirmed, proposal = row["confirmed"], row["proposal"]
    if confirmed:
        lines.append(f'用户确认记录 {_quote(confirmed["choice"])}，出处 {_quote(confirmed["source"])}')
        if "rationale" in row:
            lines.append("选择理由 " + _quote(row["rationale"]))
    else:
        lines.append("未记录已确认选择。")
    if proposal:
        lines.append("未确认建议 " + _quote(proposal["choice"]))
        lines.extend(f"  {label} {_quote(proposal[name])}" for name, label in _IMPACT.items())
    for route in row.get("alternatives", []):
        status = route["status"]
        lines.append(f'历史路线 {_quote(route["choice"])} · {_STATUS[status]}（{status}）')
        lines.append(f'  原因 {_quote(route["reason"])}，出处 {_quote(route["source"])}')
        if "reopen" in route:
            lines.append("  重新讨论条件 " + _quote(route["reopen"]))
    return "\n".join(lines)


def focus(sequence, key):
    """Newest first, with changes from the explicitly bound history of just one issue."""
    if type(key) is not str or not _ID.fullmatch(key):
        raise ValueError("请指定有效的决策 ID")
    scoped = []
    for data in sequence:
        validate(data)
        scoped.append({"items": [row for row in data["items"]
                                 if row["id"].casefold() == key.casefold()]})
    if not any(data["items"] for data in scoped):
        raise ValueError("本版及可核对的关联版本中未找到该决策 ID。")
    lines = []
    if not scoped[-1]["items"]:
        lines.append("本版未列出该项。以下仅为历史记录，缺项不能视为撤销，须核对后续修订。")
    lines.extend(compare(scoped))
    previous = None
    for number, data in reversed(list(enumerate(scoped, 1))):
        if data["items"] and data != previous:
            label = "本版" if number == len(scoped) else f"历史第 {number} 份"
            lines.append(label + "  " + detail(data, key))
        previous = data
    return "\n".join(lines)


def _routes(row):
    return {route["choice"]: route for route in row.get("alternatives", [])}


def _context_changes(old, row, prefix):
    if old.get("rationale") and old["rationale"] != row.get("rationale"):
        change = "变化" if row.get("rationale") else "遗漏"
        yield f"{prefix} 选择理由{change}，核对用户原话。"
    before, after = _routes(old), _routes(row)
    missing = before.keys() - after.keys()
    changed = {k for k in before.keys() & after.keys() if before[k] != after[k]}
    for label, names in (("未再列出", missing), ("记录变化", changed)):
        if names:
            yield f"{prefix} 历史路线{label} {_quote(sorted(names))}，核对出处与适用条件。"


def compare(sequence: list[dict]) -> list[str]:
    """Compare explicitly supplied packets in chronological order. Never follow sources."""
    if type(sequence) is not list:
        raise ValueError("决策历史应为按旧到新排列的列表")
    warnings = []
    previous = {}
    confirmed = {}  # Absence in a later packet cannot revoke an earlier decision.
    routes = {}  # Retain the latest status per issue and exact route name across gaps.
    past_vetoes = set()
    paths = {}
    for number, data in enumerate(sequence, 1):
        validate(data)
        current = {row["id"].casefold(): row for row in data["items"]}
        for key, old in previous.items():
            row = current.get(key)
            prefix = f'第 {number} 份 [{old["id"]}]'
            if old["confirmed"] and not (row and row["confirmed"]):
                warnings.append(f"{prefix} 遗漏用户确认的路线，不能视为撤销。")
            elif row is None and old["proposal"]:
                warnings.append(f"{prefix} 未再列出该问题的建议。")
            warnings.extend(_context_changes(old, row or {}, prefix))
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
            history = routes.setdefault(key, {})
            previous_match = proposal and history.get(proposal["choice"])
            for name, route in _routes(row).items():
                history[name] = route
                if route["status"] == "user_rejected":
                    past_vetoes.add((key, name))
            match = proposal and history.get(proposal["choice"])
            if match and (prior != proposal or previous_match != match):
                status = _STATUS[match["status"]]
                if match["status"] != "user_rejected" and (key, match["choice"]) in past_vetoes:
                    status += "，更早有用户否决，须核对修订原话"
                warnings.append(f'{prefix} 未确认建议 {_quote(match["choice"])} 有历史记录'
                                f'（{status}），先核对来源、条件与新证据。')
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
