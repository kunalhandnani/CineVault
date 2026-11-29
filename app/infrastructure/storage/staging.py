"""Safe job-specific staging paths. Incoming filenames never select a directory."""

from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}


def display_filename(raw: str) -> str:
    leaf = re.split(r"[/\\]", raw)[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", leaf).strip(" .")
    suffix = Path(name).suffix
    if len(name) > 180:
        name = name[:180 - len(suffix)].rstrip(" .") + suffix
    name = name or "media"
    if name.split(".", 1)[0].upper() in _RESERVED:
        name = f"_{name}"
    return name


def _reject_links(path: Path) -> None:
    for parent in (path, *path.parents):
        if parent.is_symlink() or parent.is_junction():
            raise ValueError("Staging root cannot contain a link or junction")


def make_stage(root: Path, original_filename: str) -> tuple[str, Path, Path]:
    _reject_links(root)
    root.mkdir(parents=True, exist_ok=True)
    _reject_links(root)
    resolved_root = root.resolve(strict=True)
    job_id = uuid4().hex
    job_dir = resolved_root / job_id
    job_dir.mkdir(exist_ok=False)
    safe_name = display_filename(original_filename)
    part = job_dir / f"{safe_name}.part"
    staged = job_dir / safe_name
    if part.resolve().parent != job_dir or staged.resolve().parent != job_dir:
        raise ValueError("Staging path escaped the configured root")
    return job_id, part, staged
