#!/usr/bin/env python3
"""将 ai5-sdl2 上游同步到目标提交，校验并重放补丁系列、刷新 submodule 记录并更新 source-lock.json。"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
from ai5_common import (  # noqa: E402
    APPLY_OPTIONS,
    LOCK_PATH,
    PATCHES_DIR,
    SERIES_PATH,
    git_environment,
    load_lock,
    resolve_submodules,
    run_git,
    save_lock,
    update_submodules,
    validate_patch_series_sync,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="同步 ai5-sdl2 上游提交与 submodule 记录")
    parser.add_argument("--source", required=True, type=Path, help="外部 ai5-sdl2 git 工作区")
    parser.add_argument("--lock", type=Path, default=LOCK_PATH, help="source-lock.json 路径")
    parser.add_argument("--patches-dir", type=Path, default=PATCHES_DIR, help="patches 目录")
    parser.add_argument("--series-file", type=Path, default=SERIES_PATH, help="series 文件路径")
    parser.add_argument("--target-commit", default=None, help="指定同步的目标提交（默认拉取远端跟踪分支）")
    parser.add_argument("--branch", default=None, help="指定上游分支名（默认读取 source-lock.json）")
    parser.add_argument("--no-fetch", action="store_true", help="离线模式：跳过 git fetch，仅从本地引用解析")
    parser.add_argument("--release-tag", default=None, help="可选：发版标签（如 v0.1.0），更新 versionName 与递增 versionCode")
    parser.add_argument("--version-code", type=int, default=None, help="可选：显式指定 host.versionCode")
    parser.add_argument("--dry-run", action="store_true", help="试运行：验证合并与补丁重放但不写入仓库文件")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出同步摘要")
    parser.add_argument("--github-output", type=Path, default=None, help="可选：写入 GITHUB_OUTPUT 格式变量")
    return parser.parse_args(argv)


def clone_if_missing(source_dir: Path, repo_url: str) -> None:
    if (source_dir / ".git").exists():
        return
    source_dir.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "-c", "core.autocrlf=false", "clone", repo_url, str(source_dir)],
        check=False,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        env=git_environment(),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"克隆上游仓库失败：{proc.stderr or proc.stdout}")


def _parse_release_version_name(release_tag: str) -> str:
    raw = release_tag.strip()
    if not raw or any(ch.isspace() for ch in raw) or "/" in raw:
        raise ValueError(f"非法的 release_tag：{release_tag!r}")
    version_name = raw[1:] if raw.startswith("v") else raw
    if not version_name:
        raise ValueError(f"非法的 release_tag：{release_tag!r}")
    return version_name


def resolve_tag_for_commit(source_dir: Path, commit: str) -> str:
    exact = run_git(source_dir, ["tag", "--points-at", commit], check=False)
    tags = [t.strip() for t in exact.stdout.splitlines() if t.strip()] if exact.returncode == 0 else []
    # 优先语义化稳定标签，忽略 nightly 等滚动标签
    stable = [t for t in tags if t.lower() != "nightly"]
    if stable:
        return sorted(stable)[-1]
    nearest = run_git(source_dir, ["describe", "--tags", "--exclude=nightly", "--abbrev=0", commit], check=False)
    if nearest.returncode == 0 and nearest.stdout.strip():
        return nearest.stdout.strip()
    if tags:
        return tags[0]
    return ""


def sync_upstream(
    source_dir: Path,
    *,
    lock_path: Path = LOCK_PATH,
    patches_dir: Path = PATCHES_DIR,
    series_file: Path = SERIES_PATH,
    target_commit: str | None = None,
    branch: str | None = None,
    release_tag: str | None = None,
    version_code: int | None = None,
    fetch: bool = True,
    dry_run: bool = False,
) -> dict[str, Any]:
    lock = load_lock(lock_path)
    upstream_cfg = lock["upstream"]
    old_commit = str(upstream_cfg["commit"])
    old_tag = str(upstream_cfg.get("tag", ""))
    target_branch = branch or str(upstream_cfg.get("branch", "master"))

    clone_if_missing(source_dir, str(upstream_cfg["repo"]))
    run_git(source_dir, ["config", "core.autocrlf", "false"])

    if fetch:
        run_git(source_dir, ["fetch", "--tags", "origin"])

    if target_commit:
        resolved_ref = target_commit
    elif fetch:
        resolved_ref = f"origin/{target_branch}"
    else:
        resolved_ref = target_branch

    new_commit = run_git(source_dir, ["rev-parse", f"{resolved_ref}^{{commit}}"]).stdout.strip()
    new_tag = resolve_tag_for_commit(source_dir, new_commit)

    # 重置工作区到目标上游提交，同步递归 submodule，再用 --index 重放全部补丁校验无冲突
    run_git(source_dir, ["am", "--abort"], check=False)
    run_git(source_dir, ["checkout", "--detach", new_commit])
    run_git(source_dir, ["reset", "--hard", new_commit])
    run_git(source_dir, ["clean", "-fd"])
    update_submodules(source_dir)

    patches = validate_patch_series_sync(lock, patches_dir=patches_dir, series_path=series_file)
    try:
        for patch in patches:
            run_git(source_dir, ["apply", "--index", *APPLY_OPTIONS, "--", str(patch["path"])])
    except RuntimeError as exc:
        # 失败回滚到干净锁定基线，绝不留下半应用状态
        run_git(source_dir, ["read-tree", "--reset", "-u", "HEAD"], check=False)
        run_git(source_dir, ["reset", "--hard"], check=False)
        run_git(source_dir, ["clean", "-fd"], check=False)
        raise RuntimeError(
            f"补丁重放冲突，已回滚到干净上游基线 {new_commit[:12]}：{exc}"
        ) from None

    new_submodules = resolve_submodules(source_dir)

    updated_lock = json.loads(json.dumps(lock))
    updated_lock["upstream"]["branch"] = target_branch
    updated_lock["upstream"]["commit"] = new_commit
    updated_lock["upstream"]["tag"] = new_tag
    updated_lock["upstream"]["submodules"] = new_submodules

    host_cfg = updated_lock.get("host")
    if (release_tag is not None or version_code is not None) and isinstance(host_cfg, dict):
        old_version_name = str(host_cfg.get("versionName", ""))
        old_version_code = int(host_cfg.get("versionCode", 1))
        target_version_name = old_version_name
        if release_tag is not None:
            target_version_name = _parse_release_version_name(release_tag)
            host_cfg["versionName"] = target_version_name
        if version_code is not None:
            host_cfg["versionCode"] = int(version_code)
        elif release_tag is not None and target_version_name != old_version_name:
            host_cfg["versionCode"] = old_version_code + 1
    version_changed = updated_lock.get("host") != lock.get("host")
    commit_changed = old_commit != new_commit or old_tag != new_tag
    submodules_changed = updated_lock["upstream"]["submodules"] != upstream_cfg.get("submodules", {})

    if not dry_run and (commit_changed or version_changed or submodules_changed or not lock_path.is_file()):
        save_lock(updated_lock, lock_path)

    resolved_host = updated_lock.get("host") if isinstance(updated_lock.get("host"), dict) else {}
    return {
        "changed": commit_changed or version_changed or submodules_changed,
        "commitChanged": commit_changed,
        "versionChanged": version_changed,
        "submodulesChanged": submodules_changed,
        "oldCommit": old_commit,
        "newCommit": new_commit,
        "oldTag": old_tag,
        "newTag": new_tag,
        "submodules": new_submodules,
        "versionCode": resolved_host.get("versionCode", ""),
        "versionName": resolved_host.get("versionName", ""),
        "patchCount": len(patches),
        "dryRun": dry_run,
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        summary = sync_upstream(
            args.source.resolve(),
            lock_path=args.lock.resolve(),
            patches_dir=args.patches_dir.resolve(),
            series_file=args.series_file.resolve(),
            target_commit=args.target_commit,
            branch=args.branch,
            release_tag=args.release_tag,
            version_code=args.version_code,
            fetch=not args.no_fetch,
            dry_run=args.dry_run,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[sync-upstream] FAILED: {exc}", file=sys.stderr)
        return 1

    gh_out = args.github_output or (
        Path(os.environ["GITHUB_OUTPUT"]) if os.environ.get("GITHUB_OUTPUT") else None
    )
    if gh_out is not None:
        lines = [
            f"changed={'true' if summary['changed'] else 'false'}",
            f"version_changed={'true' if summary['versionChanged'] else 'false'}",
            f"old_commit={summary['oldCommit']}",
            f"new_commit={summary['newCommit']}",
            f"old_tag={summary['oldTag']}",
            f"new_tag={summary['newTag']}",
            f"version_code={summary['versionCode']}",
            f"version_name={summary['versionName']}",
            f"patch_count={summary['patchCount']}",
        ]
        gh_out.parent.mkdir(parents=True, exist_ok=True)
        with gh_out.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines) + "\n")

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        status = "UPDATED" if summary["changed"] else "UP-TO-DATE"
        print(
            f"[sync-upstream] {status}: "
            f"{summary['oldCommit'][:12]} ({summary['oldTag'] or 'no-tag'}) -> "
            f"{summary['newCommit'][:12]} ({summary['newTag'] or 'no-tag'}), "
            f"submodules={len(summary['submodules'])}, patches={summary['patchCount']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
