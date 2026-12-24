#!/usr/bin/env python3
"""ai5-sdl2 上游锁定、补丁队列与构建工具链共享基础库。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
ENGINE_DIR = REPO_ROOT / "engine" / "ai5"
LOCK_PATH = ENGINE_DIR / "source-lock.json"
PATCHES_DIR = ENGINE_DIR / "patches"
SERIES_PATH = PATCHES_DIR / "series"
HOST_DIR = ENGINE_DIR / "host-apk"
HOST_MANIFEST_PATH = HOST_DIR / "AndroidManifest.xml"

COMMIT_HEX_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
PATCH_NAME_RE = re.compile(r"^(\d{4})-[A-Za-z0-9._-]+\.patch$")

FORMAT_OPTIONS = (
    "-U3",
    "--inter-hunk-context=0",
    "-N",
    "--no-signature",
    "--zero-commit",
    "--no-stat",
    "--binary",
    "--full-index",
    "--no-renames",
    "--no-base",
    "--no-cover-letter",
    "--no-notes",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--diff-algorithm=myers",
    "--src-prefix=a/",
    "--dst-prefix=b/",
    "--filename-max-length=64",
    "--start-number=1",
    "--subject-prefix=PATCH",
)
FORMAT_CONFIG_PINS = (
    "-c", "diff.context=3",
    "-c", "diff.interHunkContext=0",
    "-c", "core.quotepath=false",
    "-c", "diff.noprefix=false",
    "-c", "diff.mnemonicPrefix=false",
    "-c", "diff.relative=false",
)
APPLY_OPTIONS = ("--whitespace=nowarn", "--binary")


def git_environment(extra: dict[str, str] | None = None) -> dict[str, str]:
    """返回隔离用户全局 Git 配置的确定性环境变量。"""
    env = os.environ.copy()
    env.setdefault("LC_ALL", "C")
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_TERMINAL_PROMPT"] = "0"
    if extra:
        env.update(extra)
    return env


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def write_lf_utf8(path: Path, text: str) -> None:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    atomic_write_bytes(path, normalized.encode("utf-8"))


def load_lock(lock_path: Path = LOCK_PATH) -> dict[str, Any]:
    if not lock_path.is_file():
        raise FileNotFoundError(f"找不到锁定文件：{lock_path}")
    data = json.loads(lock_path.read_text(encoding="utf-8"))
    if data.get("schemaVersion") != 1:
        raise ValueError(f"不支持的 source-lock schemaVersion：{data.get('schemaVersion')}")
    upstream = data.get("upstream", {})
    commit = upstream.get("commit", "")
    if not COMMIT_HEX_RE.match(commit):
        raise ValueError(f"upstream.commit 必须为 40 位小写十六进制 SHA：{commit!r}")
    subs = upstream.get("submodules", {})
    if not isinstance(subs, dict):
        raise ValueError("upstream.submodules 必须为 {路径: 40 位 SHA} 对象")
    for path, sha in subs.items():
        if not isinstance(path, str) or not path or path.startswith("/") or ".." in path.split("/"):
            raise ValueError(f"非法 submodule 路径：{path!r}")
        if not isinstance(sha, str) or not COMMIT_HEX_RE.match(sha):
            raise ValueError(f"submodule {path!r} 的 commit 必须为 40 位小写十六进制 SHA：{sha!r}")
    deps = data.get("deps", {})
    if not isinstance(deps, dict):
        raise ValueError("deps 必须为对象")
    for name, dep in deps.items():
        if not isinstance(dep, dict):
            raise ValueError(f"deps.{name} 必须为对象")
        for key in ("version", "url", "sha256"):
            if not isinstance(dep.get(key), str) or not dep.get(key):
                raise ValueError(f"deps.{name}.{key} 缺失或非法")
        if not SHA256_HEX_RE.match(dep["sha256"]):
            raise ValueError(f"deps.{name}.sha256 必须为 64 位小写十六进制：{dep['sha256']!r}")
    return data


def save_lock(data: dict[str, Any], lock_path: Path = LOCK_PATH) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    write_lf_utf8(lock_path, text)


def load_series_file(series_path: Path = SERIES_PATH) -> list[str]:
    if not series_path.is_file():
        return []
    items: list[str] = []
    for raw_line in series_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        items.append(line)
    return items


def save_series_file(entries: list[str], series_path: Path = SERIES_PATH) -> None:
    if not entries:
        write_lf_utf8(
            series_path,
            "# 按顺序应用到 ai5-sdl2 上游提交的补丁列表（每行一个相对本目录的 .patch 文件名；当前为空）\n",
        )
        return
    body = "\n".join(entries)
    write_lf_utf8(
        series_path,
        "# 按顺序应用到 ai5-sdl2 上游提交的补丁列表（由 export-patches.py 生成，勿手改）\n"
        f"{body}\n",
    )


def resolve_patches_dir(lock: dict[str, Any], lock_path: Path, patches_dir: Path | None = None) -> Path:
    if patches_dir is not None:
        return patches_dir
    rel = lock.get("patches", {}).get("dir", "patches")
    candidate = (lock_path.parent / rel).resolve() if not Path(rel).is_absolute() else Path(rel).resolve()
    if candidate.is_dir():
        return candidate
    repo_relative = (REPO_ROOT / rel).resolve()
    return repo_relative


def validate_patch_series_sync(
    lock: dict[str, Any],
    patches_dir: Path = PATCHES_DIR,
    series_path: Path = SERIES_PATH,
) -> list[dict[str, Any]]:
    """校验 source-lock.json 中的 patches.series 与 series 文件、磁盘文件及 SHA-256 完全一致。"""
    raw_series = lock.get("patches", {}).get("series", [])
    if not isinstance(raw_series, list):
        raise ValueError("source-lock.json 的 patches.series 必须为数组")

    lock_names: list[str] = []
    lock_entries: list[dict[str, Any]] = []
    prev_number = 0
    for item in raw_series:
        if not isinstance(item, dict):
            raise ValueError(f"patches.series 条目必须为 {{file, sha256}} 对象：{item!r}")
        name = item.get("file", "")
        digest = item.get("sha256", "")
        if not isinstance(name, str) or "/" in name or "\\" in name or ".." in name:
            raise ValueError(f"非法补丁文件名：{name!r}")
        match = PATCH_NAME_RE.fullmatch(name)
        if not match:
            raise ValueError(f"补丁文件名不符合 NNNN-name.patch 规范：{name!r}")
        number = int(match.group(1))
        if number <= prev_number:
            raise ValueError(f"补丁序号必须严格递增：{name!r} (前序 {prev_number:04d})")
        prev_number = number
        if not isinstance(digest, str) or not SHA256_HEX_RE.match(digest):
            raise ValueError(f"补丁 {name!r} 缺少有效的 64 位小写 SHA-256：{digest!r}")
        patch_path = patches_dir / name
        if not patch_path.is_file():
            raise FileNotFoundError(f"series 声明的补丁文件不存在：{patch_path}")
        actual_sha = sha256_file(patch_path)
        if actual_sha != digest:
            raise ValueError(
                f"补丁 {name} SHA-256 校验失败：expected={digest}, actual={actual_sha}"
            )
        lock_names.append(name)
        lock_entries.append({"file": name, "sha256": digest, "path": patch_path})

    file_series = load_series_file(series_path)
    if lock_names != file_series:
        raise ValueError(
            "source-lock.json 中的 patches.series 与 patches/series 不一致："
            f"lock={lock_names!r}, series={file_series!r}"
        )

    if patches_dir.is_dir():
        on_disk = sorted(p.name for p in patches_dir.glob("*.patch"))
        if on_disk != lock_names:
            raise ValueError(
                f"{patches_dir} 存在未登记或缺失的 .patch 文件：disk={on_disk!r}, series={lock_names!r}"
            )
    return lock_entries


def lock_submodules(lock: dict[str, Any]) -> dict[str, str]:
    subs = lock.get("upstream", {}).get("submodules", {})
    return {str(k): str(v) for k, v in subs.items()}


def resolve_submodules(source_dir: Path) -> dict[str, str]:
    """读取 source_dir 中实际检出的递归 submodule commit（路径相对仓库根）。"""
    out = run_git(source_dir, ["submodule", "status", "--recursive"]).stdout
    result: dict[str, str] = {}
    for line in out.splitlines():
        if not line.strip():
            continue
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        sha = parts[0].lstrip("+-U")
        path = parts[1]
        result[path] = sha
    return result


def update_submodules(source_dir: Path) -> None:
    """把全部递归 submodule 同步并强制检出到上游锁定的 gitlink 提交。"""
    run_git(source_dir, ["submodule", "sync", "--recursive"])
    run_git(source_dir, ["submodule", "update", "--init", "--recursive", "--force", "--checkout"])


def validate_submodules(lock: dict[str, Any], source_dir: Path) -> dict[str, str]:
    expected = lock_submodules(lock)
    actual = resolve_submodules(source_dir)
    if actual != expected:
        raise RuntimeError(
            "上游 submodule 状态与 source-lock.json 不一致："
            f"expected={expected!r}, actual={actual!r}"
        )
    return actual


def run_git(
    repo_dir: Path,
    args: list[str],
    *,
    check: bool = True,
    capture: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = ["git", "-C", str(repo_dir), *args]
    proc = subprocess.run(
        cmd,
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
        env=env or git_environment(),
    )
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"git 命令执行失败 ({' '.join(cmd)}): {detail}")
    return proc
