"""One-shot metadata comparisons for explicitly named, mutable project outputs."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import stat

import tree_state as tree


_LIMIT = 128


def _names(paths) -> list[str]:
    if len(paths) > _LIMIT:
        raise ValueError(f"活跃路径不能超过 {_LIMIT} 个")
    names = [tree._live_name(path) for path in paths]
    if len(set(map(Path, names))) != len(names):
        raise ValueError("活跃路径重复")
    return names


def _metadata(root: Path, name: str) -> dict | None:
    # lstat only. A missing path is different from an inaccessible or unsafe one.
    try:
        base = root.lstat()
        if tree._link(base) or not stat.S_ISDIR(base.st_mode):
            raise OSError
        info = tree._inspect(root / name, root)
    except OSError:
        raise ValueError("无法安全核对活跃文件，拒绝链接、目录或不可访问的路径") from None
    if info is None:
        return None
    tag = f"{info.st_dev}:{info.st_ino}".encode("ascii")
    return dict(size=info.st_size, mtime_ns=info.st_mtime_ns,
                identity=hashlib.sha256(tag).hexdigest())


def observe(root: Path, paths: list[str]) -> dict:
    """Register exact filenames. Null records denote missing files."""
    if not isinstance(paths, list) or not paths:
        raise ValueError("请指定活跃文件路径")
    return {name: _metadata(root, name) for name in _names(paths)}


def validate(data: dict) -> None:
    """Validate a manifest without accessing the project."""
    if not isinstance(data, dict) or _names(data) != list(data):
        raise ValueError("活跃路径清单无效，须使用规范的项目相对路径")
    for record in data.values():
        if record is None:
            continue
        if (not isinstance(record, dict) or set(record) != {"size", "mtime_ns", "identity"}
                or type(record["size"]) is not int or not 0 <= record["size"] < 2**63
                or type(record["mtime_ns"]) is not int or abs(record["mtime_ns"]) >= 2**70
                or not isinstance(record["identity"], str)
                or not re.fullmatch("[0-9a-f]{64}", record["identity"])):
            raise ValueError("活跃文件元数据无效")


def compare(root: Path, data: dict) -> list[str]:
    """Report hints relative to registration, never infer job status."""
    validate(data)
    changes = []
    for name, before in data.items():
        try:
            now = _metadata(root, name)
        except ValueError:
            message = "无法安全核对，可能是链接、目录或权限变化"
        else:
            if now == before:
                continue
            if before is None:
                message = "刚出现"
            elif now is None:
                message = "已消失"
            elif now["identity"] != before["identity"]:
                message = "文件身份变化，可能已轮转或被替换"
            elif now["size"] < before["size"]:
                message = "文件缩小，可能已截断"
            elif now["size"] > before["size"]:
                message = f"大小增长 {now['size'] - before['size']} 字节"
            else:
                message = "大小不变，修改时间变化"
        changes.append(f"活跃文件「{name}」{message}，请复核。")
    return changes
