"""Opt-in, read-only baselines for independent Git roots within one project."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import subprocess
from time import monotonic

import tree_state as tree


_OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def _names(paths):
    if isinstance(paths, (str, bytes)) or paths is None:
        raise ValueError("子仓库须逐个指定项目相对目录")
    try:
        names = [tree._live_name(p) for p in paths]
    except (TypeError, ValueError):
        raise ValueError("子仓库必须是项目内的精确相对目录，拒绝敏感或歧义路径") from None
    if len(names) > 8 or len(set(map(Path, names))) != len(names):
        raise ValueError("最多登记 8 个子仓库，不可重复")
    return names


def _branch(value):
    return (isinstance(value, str) and 1 <= len(value) <= 1024 and value.isprintable()
            and not any(c in value for c in ("..", "\\", ":", " ", "~", "^", "*", "?", "[", "@{"))
            and all(part and not part.startswith(".") and not part.endswith((".", ".lock"))
                    for part in value.split("/")))


def _validate(baseline, workspace):
    """Validate packet structure before resolving any supplied paths."""
    if not isinstance(baseline, dict) or _names(baseline) != list(baseline):
        raise ValueError("子仓库清单须使用规范相对路径")
    fields = {"head", "branch", "workspace"} if workspace else {"head", "branch"}
    for entry in baseline.values():
        if not isinstance(entry, dict) or set(entry) != fields:
            raise ValueError("子仓库清单结构无效")
        head, branch = entry["head"], entry["branch"]
        if (not isinstance(head, str) or not _OID.fullmatch(head)
                or (branch is not None and not _branch(branch))):
            raise ValueError("子仓库 HEAD 或分支名无效")
        if not workspace:
            continue
        ws = entry["workspace"]
        if (not isinstance(ws, dict) or ws.get("status") not in ("ok", "partial")
                or tree.compare(ws, ws) or not isinstance(ws.get("counts"), dict)
                or set(ws["counts"]) != {"hashed", "metadata", "skipped", "deleted"}
                or any(type(n) is not int or n < 0 for n in ws["counts"].values())
                or not isinstance(ws.get("notes"), list)
                or not all(isinstance(n, str) for n in ws["notes"])):
            raise ValueError("子仓库工作区指纹无效或不可用")


def validate_identities(baseline: dict) -> None:
    _validate(baseline, workspace=False)


def validate(baseline: dict) -> None:
    _validate(baseline, workspace=True)


def _ordinary_repo(root, repo, exe):
    # Require an independent .git directory. Gitfiles, commondir, links and
    # path overrides could otherwise redirect a registered name elsewhere.
    path = root
    for part in (*repo.relative_to(root).parts, ".git"):
        path /= part
        info = path.lstat()
        if tree._link(info) or not stat.S_ISDIR(info.st_mode):
            raise OSError
    if path.resolve(strict=True) != path:
        raise OSError
    for folder in ("objects", "refs"):
        info = (path / folder).lstat()
        if tree._link(info) or not stat.S_ISDIR(info.st_mode):
            raise OSError
    for name in ("commondir", "config.worktree", "objects/info/alternates"):
        if tree._inspect(path / name, path) is not None:
            raise OSError
    for name in ("HEAD", "config", "index", "packed-refs", "info/exclude"):
        if tree._inspect(path / name, path) is None and name in ("HEAD", "config"):
            raise OSError
    # Check the loose branch path before Git resolves it. A packed branch
    # may have no loose ref, but may never redirect through a linked parent.
    with (path / "HEAD").open("rb") as source:
        head = source.read(4097).decode("utf-8").rstrip("\r\n")
    if head.startswith("ref: refs/heads/") and _branch(head[len("ref: refs/heads/"):]):
        tree._inspect(path / head[len("ref: "):], path)
    elif not _OID.fullmatch(head):
        raise OSError
    keys = tree._git(exe, repo, monotonic() + tree._SECONDS, "config", "--file", ".git/config",
                     "--no-includes", "--null", "--name-only", "--list").lower().split(b"\0")
    if any(k.startswith((b"include.", b"includeif.")) or
           k in (b"core.worktree", b"core.excludesfile") for k in keys):
        raise OSError


def _identity(repo, exe):
    raw = tree._git(exe, repo, monotonic() + tree._SECONDS, "rev-parse", "--show-toplevel",
                    "--absolute-git-dir", "HEAD", "--symbolic-full-name", "HEAD")
    top, gitdir, head, ref = raw.splitlines()
    if Path(os.fsdecode(top)) != repo or Path(os.fsdecode(gitdir)) != repo / ".git":
        raise OSError
    if ref != b"HEAD" and not ref.startswith(b"refs/heads/"):
        raise OSError
    branch = None if ref == b"HEAD" else ref[len(b"refs/heads/"):].decode("utf-8")
    return head.decode("ascii"), branch


def identities(root: Path, paths) -> dict:
    """Registration reads Git metadata only, before live paths are known."""
    return _scan(root, paths, workspace=False)


def capture(root: Path, paths, exclude: Path | None, live_paths: dict) -> dict:
    return _scan(root, paths, workspace=True, exclude=exclude, live_paths=live_paths)


def _scan(root, paths, *, workspace, exclude=None, live_paths=()):
    names = _names(paths)
    if not names:
        return {}
    root = root.resolve(strict=True)
    exe = tree._git_executable()
    if not exe or Path(exe).resolve().is_relative_to(root):
        raise ValueError("缺少项目外的 Git，无法核对子仓库")
    blocked = None if exclude is None else root / exclude
    active = [Path(tree._live_name(p)) for p in live_paths]
    result = {}
    for name in names:
        repo = root / name
        try:
            _ordinary_repo(root, repo, exe)
            head, branch = _identity(repo, exe)
            result[name] = dict(head=head, branch=branch)
            if workspace:
                live = [p.relative_to(name).as_posix() for p in active if p.is_relative_to(name)]
                state = tree.capture(repo, exclude=blocked, live_paths=live)
                if state["status"] not in ("ok", "partial") or (head, branch) != _identity(repo, exe):
                    raise OSError
                result[name]["workspace"] = state
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            raise ValueError("无法安全核对已登记子仓库。请检查路径、独立 .git 目录、"
                             "已提交的 HEAD、配置重定向及工作区是否稳定。") from None
    _validate(result, workspace)
    return result


def compare(baseline: dict, current: dict, blind=False) -> list[str]:
    validate(baseline)
    validate(current)
    changes = []
    if baseline.keys() != current.keys():
        changes.append("登记的子仓库集合发生变化。")
    for name, old in baseline.items():
        if name not in current:
            continue
        new = current[name]
        prefix = "子仓库（首读隐藏路径）" if blind else f"子仓库「{name}」"
        if old["head"] != new["head"]:
            changes.append(prefix + " HEAD 发生变化。")
        if old["branch"] != new["branch"]:
            changes.append(prefix + "分支或分离状态发生变化。")
        messages = tree.compare(old["workspace"], new["workspace"])
        if not messages and old["workspace"]["counts"] != new["workspace"]["counts"]:
            messages.append("工作区覆盖计数变化，请核查。")
        changes.extend(prefix + msg for msg in messages)
    return changes
