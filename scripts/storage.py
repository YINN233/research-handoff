"""Locate packets without creating directories or searching other projects."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import host  # noqa: E402


_ID = re.compile(r"[0-9]{8}-[0-9]{6}-(snapshot|quick|standard|deep)-[a-f0-9]{6}")
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                   r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})?")
_MAX_MANIFEST = 4 * 1024 * 1024
V3 = ("research-handoff/3", "research-handoff/3.1")


def project_id(root: Path) -> str:
    """Key by physical project directory, independent of name, Git or thread."""
    path = os.path.normcase(str(root.resolve(strict=True)))
    return hashlib.sha256(os.fsencode(path)).hexdigest()[:24]


def _link(info):
    return stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _directory(path: Path, *, missing_ok=False) -> Path:
    """Check each component before descending, including those before '..'."""
    if not path.is_absolute():
        raise ValueError("请提供完整的绝对路径或项目内相对路径")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        if part == "..":
            current = current.parent
            continue
        if os.name == "nt" and (":" in part or part.endswith((" ", "."))):
            raise ValueError("拒绝目录别名或数据流")
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            if missing_ok:
                continue
            raise ValueError("找不到交接目录，请核实项目和版本") from None
        if _link(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("交接路径经过链接、重定向或非目录，请指定真实目录")
    if current.resolve() != current:
        raise ValueError("交接路径经过链接或别名，请指定真实目录")
    return current


def _explicit(root, value, *, missing_ok=False):
    path = Path(value)
    if not value.strip() or (path.anchor and not path.is_absolute()):
        raise ValueError("请明确指定交接目录")
    return _directory(root / path, missing_ok=missing_ok)


def _repository(root):
    # A .git file also marks a linked worktree or submodule. Never read it.
    ceilings = {Path(s) for s in os.getenv("GIT_CEILING_DIRECTORIES", "").split(os.pathsep)
                if s and Path(s).is_absolute()}
    for parent in (root, *root.parents):
        if parent != root and parent in ceilings:
            break
        try:
            (parent / ".git").lstat()
        except FileNotFoundError:
            continue
        return parent
    return root


def base_for(root: Path, base: str | None = None) -> Path:
    """Return the default external store or a user-selected v2 output path."""
    root = root.resolve(strict=True)
    if base is not None:
        return _explicit(root, base, missing_ok=True)
    home = host.home()
    if not home.is_absolute():
        raise ValueError(f"{host.home_label()} 必须是绝对路径，请检查设置或明确指定 --base")
    target = _directory(home / "research-handoff-packets" / project_id(root), missing_ok=True)
    if target.is_relative_to(_repository(root)):
        raise ValueError(f"默认交接目录位于项目或同一仓库内，请指定外部 {host.home_label()} 或明确指定 --base")
    return target


def _legacy(root):
    try:
        return _directory(root / "handoff")
    except ValueError:
        return None
    except OSError:
        raise ValueError("无法检查项目内的旧交接目录，请核实目录权限") from None


def _collision(legacy, name):
    if legacy is None:
        return False
    try:
        (legacy / name).lstat()
    except FileNotFoundError:
        return False
    except OSError:
        raise ValueError("无法核实旧交接目录是否有同名版本，请核实目录权限") from None
    return True


def resolve_packet(root: Path, ref: str) -> Path:
    """Bare IDs refer to external packets. Paths are relative to the project."""
    root = root.resolve(strict=True)
    if _ID.fullmatch(ref):
        packet = _directory(base_for(root) / ref)
        if _collision(_legacy(root), ref):
            raise ValueError("交接版本有歧义，请用 external/版本号 或 handoff/版本号 明确指定")
        return packet
    path = Path(ref)
    if (len(path.parts) == 2 and path.parts[0] == "external" and _ID.fullmatch(path.name)
            and not ref.startswith(("./", ".\\"))):
        return _directory(base_for(root) / path.name)
    return _explicit(root, ref)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("清单键重复")
        result[key] = value
    return result


def _summary(folder, mode, ref, project):
    info = folder.lstat()
    if _link(info) or not stat.S_ISDIR(info.st_mode):
        return None
    path = folder / "packet.json"
    info = path.lstat()
    if (_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_size > _MAX_MANIFEST):
        return None
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags | getattr(os, "O_NONBLOCK", 0)), "rb") as file:
        opened = os.fstat(file.fileno())
        if not os.path.samestat(info, opened) or opened.st_nlink != 1:
            return None
        data = file.read(_MAX_MANIFEST + 1)
    if len(data) != info.st_size:
        return None
    m = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique)
    if (not isinstance(m, dict)
            or m.get("schema") not in ("research-handoff/1", "research-handoff/2", *V3)
            or (m["schema"] in V3 and m.get("project_id") != project)
            or m.get("kind") not in ("dev", "research", "study") or m.get("mode") != mode
            or not _TIME.fullmatch(m.get("created", ""))
            or (m.get("sealed") is not None and not _TIME.fullmatch(m["sealed"]))):
        return None
    return dict(id=folder.name, kind=m["kind"], mode=mode, sealed=bool(m.get("sealed")),
                ref=ref, created=m["created"])


def list_packets(root: Path) -> list[dict]:
    """List only neutral metadata. Never open documents or follow manifest paths."""
    root = root.resolve(strict=True)
    try:
        external = base_for(root)
    except OSError:
        raise ValueError(f"无法检查外部交接目录，请核实 {host.home_label()} 及目录权限") from None
    legacy = _legacy(root)
    result = []
    for directory in (external, legacy):
        if directory is None:
            continue
        try:
            folders = list(directory.iterdir())
        except FileNotFoundError:
            continue
        except OSError:
            raise ValueError("无法访问交接目录，请核实目录权限") from None
        for folder in folders:
            match = _ID.fullmatch(folder.name)
            if not match:
                continue
            ref = folder.name
            if directory == legacy:
                ref = "handoff/" + ref
            elif _collision(legacy, ref):
                ref = "external/" + ref
            try:
                record = _summary(folder, match[1], ref, external.name)
            except (OSError, ValueError, TypeError, RecursionError):
                continue
            if record is not None:
                result.append(record)
    return sorted(result, key=lambda item: item["id"], reverse=True)
