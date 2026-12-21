"""Bounded Git snapshots. Only aggregate hashes and counts leave this module.

Compare the index and raw working files independently. Never run status/diff
or hash-object on project files, since these may invoke external clean filters.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
from threading import Timer
from time import monotonic
import unicodedata


_FILE = 4 * 1024 * 1024
_TOTAL = 64 * 1024 * 1024
_LIST = 2 * 1024 * 1024
_COUNT = 6000
_SECONDS = 8
_CATEGORIES = {"index": "暂存区索引", "tracked": "已跟踪文件的工作区内容或集合",
               "untracked": "未跟踪文件"}
_PRIVATE = re.compile(
    r"(?i)(?:^\.|(?:^|[._ -])(?:auth|credentials?|secrets?|tokens?|passwords?|"
    r"passwd|private|privacy|cookies?|api[_-]?key|id_rsa|id_ed25519|id_ecdsa|"
    r"id_dsa|keyring|session[s]?|keystore|wallet|ssh|env)(?:[._ -]|$)|"
    r"\.(?:pem|pfx|p12|key|jks|kdbx|gpg|asc|der|crt|cer|ovpn|db|sqlite3?)$|"
    r"密码|凭据|密钥|隐私)"
)
_DEVICE = re.compile(r"(?i)(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³]) *(?:\.|$)")


def _live_name(name: str) -> str:
    """Accept literal, portable project filenames, including future outputs."""
    if (not isinstance(name, str) or not 0 < len(name) <= 1024
            or any(c in ':*?[]{}<>|"' or unicodedata.category(c)[0] == "C"
                   or c in "\u2028\u2029" for c in name)):
        raise ValueError("活跃文件必须是项目内的精确相对路径")
    parts = name.replace("\\", "/").split("/")
    if parts[0] == ".":
        parts.pop(0)
    if not parts or any(not p or p.endswith((" ", ".")) or _DEVICE.match(p)
                        or _PRIVATE.search(p) for p in parts):
        raise ValueError("活跃文件路径无效或涉及敏感目录和文件")
    return "/".join(parts)


def _git_executable() -> str | None:
    # Never let Windows' implicit cwd lookup pick a project-local git.exe.
    for directory in os.get_exec_path():
        if os.path.isabs(directory):
            exe = Path(directory) / ("git.exe" if os.name == "nt" else "git")
            if exe.is_file() and os.access(exe, os.X_OK):
                return str(exe)
    return None


def _git(exe, root, deadline, *args):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1")
    if "GIT_CEILING_DIRECTORIES" in os.environ:
        env["GIT_CEILING_DIRECTORIES"] = os.environ["GIT_CEILING_DIRECTORIES"]
    cmd = [exe, "--no-pager", "--no-optional-locks", "-c", "core.fsmonitor=false",
           "-c", "core.untrackedCache=false", *args]
    with subprocess.Popen(cmd, cwd=root, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:
        limit = Timer(max(0, deadline - monotonic()), p.kill)
        limit.start()
        try:
            data = p.stdout.read(_LIST + 1)
            if len(data) > _LIST or monotonic() >= deadline:
                raise TimeoutError
            if p.wait():
                raise OSError
            return data
        finally:
            limit.cancel()
            if p.poll() is None:
                p.kill()


def _link(info):
    return stat.S_ISLNK(info.st_mode) or (
        (getattr(info, "st_file_attributes", 0) or 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _inspect(path, root):
    """Reject links in any path component before probing the file itself."""
    try:
        parent = root
        for part in path.relative_to(root).parts[:-1]:
            parent /= part
            info = parent.lstat()
            if _link(info) or not stat.S_ISDIR(info.st_mode):
                raise OSError
        info = path.lstat()
    except FileNotFoundError:
        return None
    if _link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise OSError
    return info


def _read(path, root, remaining):
    """Return an opaque content marker, bytes consumed and coverage category."""
    info = _inspect(path, root)
    if info is None:
        return b"deleted", 0, "deleted"
    if info.st_size > min(remaining, _FILE):
        return f"metadata {info.st_size} {info.st_mtime_ns}".encode(), 0, "metadata"
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags | getattr(os, "O_NONBLOCK", 0)), "rb") as f:
        opened = os.fstat(f.fileno())
        if not os.path.samestat(info, opened) or opened.st_nlink != 1:
            raise OSError
        data = f.read(info.st_size)
        end = os.fstat(f.fileno())
        if (len(data) != info.st_size or info.st_mtime_ns != end.st_mtime_ns
                or info.st_size != end.st_size):
            return b"unstable", len(data), "skipped"
    mode = b"x" if info.st_mode & stat.S_IXUSR else b"-"
    return mode + hashlib.sha256(data).digest(), len(data), "hashed"


def capture(root: Path, exclude: Path | None = None, live_paths=()) -> dict:
    """Snapshot only the selected project, even when it is a Git subdirectory."""
    def result(status, *notes, **values):
        return dict(version=1, status=status, notes=list(notes), **values)

    deadline = monotonic() + _SECONDS
    try:
        if isinstance(live_paths, (str, bytes)):
            raise ValueError
        live = {Path(_live_name(name)) for name in live_paths}
        root = root.resolve(strict=True)
        if not root.is_dir():
            raise OSError
        blocked = None if exclude is None else (root / exclude).resolve()
        if blocked is not None and root.is_relative_to(blocked):
            blocked = None
        exe = _git_executable()
        if not exe or Path(exe).resolve().is_relative_to(root):
            return result("unavailable", "Git 不可用，未扫描工作区。")
        repo = next((p for p in (root, *root.parents) if (p / ".git").exists()), None)
        if repo is None:
            return result("non-git", "未发现 Git 仓库，未扫描工作区。")
        if _link((repo / ".git").lstat()) or Path(exe).resolve().is_relative_to(repo):
            raise OSError
        prefix = _git(exe, root, deadline, "rev-parse", "--show-prefix")
        notes = ["仅检查项目目录内 Git 索引、已跟踪文件及未被忽略的未跟踪文件。"
                 "排除交接目录、隐藏及常见敏感路径。"]
        if prefix.strip():
            notes.append("位于 Git 子目录，仅覆盖当前目录及下级文件。")
        if live:
            notes.append(f"已登记 {len(live)} 个活跃路径，另查元数据，仍核对 Git 暂存区。")

        hashes = {k: hashlib.sha256() for k in _CATEGORIES}
        counts = dict(hashed=0, metadata=0, skipped=0, deleted=0)
        remaining, seen = _TOTAL, 0
        candidates = []
        for tracked, args in [(False, ["--others", "--exclude-standard"]), (True, ["--stage"])]:
            data = _git(exe, root, deadline, "ls-files", "-z", *args, "--", ".")
            for record in data.split(b"\0"):
                if not record:
                    continue
                if monotonic() >= deadline:
                    raise TimeoutError
                if tracked:
                    meta, raw = record.split(b"\t", 1)
                else:
                    meta, raw = b"", record
                rel = Path(os.fsdecode(raw))
                if not rel.parts or rel.anchor or ".." in rel.parts or ":" in str(rel):
                    raise ValueError
                path = root / rel
                if rel in live:
                    # Never open a live file or give it a slot in the byte budget.
                    # Keep every index entry, including mode changes and conflicts.
                    if tracked:
                        hashes["index"].update(hashlib.sha256(raw).digest() + hashlib.sha256(meta).digest())
                    continue
                if re.fullmatch(r"\d{8}-\d{6}-(snapshot|quick|standard|deep)-[a-f0-9]{6}", rel.parts[0]):
                    continue
                if (blocked and path.is_relative_to(blocked)) or any(
                        part.casefold() in {"handoff", "handoffs", "交接"} for part in rel.parts):
                    continue
                if any(_PRIVATE.search(part) for part in rel.parts):
                    counts["skipped"] += 1
                    continue
                seen += 1
                if seen > _COUNT:
                    raise TimeoutError
                if raw.endswith(b"/") or (tracked and not meta.startswith((b"100644 ", b"100755 "))):
                    counts["skipped"] += 1
                    continue
                try:
                    info = _inspect(path, root)
                except OSError:
                    counts["skipped"] += 1
                    continue
                key = hashlib.sha256(raw).digest()
                if tracked:
                    hashes["index"].update(key + hashlib.sha256(meta).digest())
                candidates.append((tracked, -info.st_mtime_ns if info else 0, seen, key, path))
        # Prioritize untracked and recently edited files under the byte cap.
        # Aggregate in Git's original order so a touch alone won't affect full hashes.
        records = []
        for tracked, _, order, key, path in sorted(candidates):
            if monotonic() >= deadline:
                raise TimeoutError
            try:
                marker, size, kind = _read(path, root, remaining)
            except OSError:
                marker, size, kind = b"unreadable", 0, "skipped"
            remaining -= size
            counts[kind] += 1
            if kind != "skipped":
                records.append((order, tracked, key + hashlib.sha256(marker).digest()))
        for _, tracked, record in sorted(records):
            hashes["tracked" if tracked else "untracked"].update(record)
        if counts["skipped"]:
            notes.append(f"因敏感路径、链接、子模块、读取异常等跳过 {counts['skipped']} 项。")
        if counts["metadata"]:
            notes.append(f"超过文件或总量限制，{counts['metadata']} 项工作区文件仅核对大小和修改时间。")
        status = "partial" if counts["skipped"] or counts["metadata"] else "ok"
        return result(status, *notes, counts=counts, **{k: v.hexdigest() for k, v in hashes.items()})
    except TimeoutError:
        return result("unavailable", "工作区清单过大或扫描超时，未取得可比指纹。")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return result("unavailable", "Git 或路径检查失败，未取得可比工作区指纹。")


def compare(old: dict, current: dict) -> list[str]:
    """No input-controlled strings or filenames are used as instructions or output."""
    for state in (old, current):
        if (not isinstance(state, dict) or state.get("version") != 1 or
                state.get("status") not in ("ok", "partial", "non-git", "unavailable")):
            return ["工作区快照缺失或格式无效，需手工核实。"]
        if state["status"] in ("ok", "partial") and not all(
                isinstance(state.get(k), str) and re.fullmatch("[0-9a-f]{64}", state[k])
                for k in _CATEGORIES):
            return ["工作区指纹不完整，需手工核实。"]
    changes = []
    if old["status"] != current["status"]:
        changes.append("工作区检查覆盖范围发生变化，需手工核实。")
    if all(s["status"] in ("ok", "partial") for s in (old, current)):
        changes.extend(f"{label}发生变化。" for key, label in _CATEGORIES.items()
                       if old[key] != current[key])
    return changes
