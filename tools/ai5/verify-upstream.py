#!/usr/bin/env python3
"""校验 ai5-sdl2 上游工作区提交、submodule、补丁系列 SHA-256 与索引树一致性。"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai5_common import (  # noqa: E402
    APPLY_OPTIONS,
    LOCK_PATH,
    PATCHES_DIR,
    SERIES_PATH,
    git_environment,
    load_lock,
    run_git,
    validate_patch_series_sync,
    validate_submodules,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="校验 ai5-sdl2 上游克隆与补丁系列状态")
    parser.add_argument("--source", type=Path, default=None, help="外部 ai5-sdl2 上游 git 工作区路径")
    parser.add_argument("--lock", type=Path, default=LOCK_PATH, help="source-lock.json 路径")
    parser.add_argument("--patches-dir", type=Path, default=PATCHES_DIR, help="patches 目录路径")
    parser.add_argument("--series-file", type=Path, default=SERIES_PATH, help="patches/series 文件路径")
    parser.add_argument("--patched", action="store_true", help="校验已应用 patches/series 的工作区")
    parser.add_argument("--series-only", action="store_true", help="仅校验锁文件、series 与补丁 SHA-256，无需上游克隆")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出校验报告")
    return parser.parse_args(argv)


def index_tree(source_dir: Path, env: dict[str, str] | None = None) -> str:
    return run_git(source_dir, ["write-tree"], env=env).stdout.strip()


def expected_tree(source_dir: Path, patches: list[dict[str, Any]], base: str) -> str:
    """在临时 git index 中从 base 重放 patches 并返回结果 tree SHA（不改写工作区）。"""
    if not patches:
        return run_git(source_dir, ["rev-parse", f"{base}^{{tree}}"]).stdout.strip()
    with tempfile.TemporaryDirectory(prefix="ai5-tree-") as tmp:
        scratch_index = str(Path(tmp) / "index")
        env = git_environment({"GIT_INDEX_FILE": scratch_index})
        run_git(source_dir, ["read-tree", base], env=env)
        for patch in patches:
            run_git(
                source_dir,
                ["apply", "--cached", *APPLY_OPTIONS, "--", str(patch["path"])],
                env=env,
            )
        return index_tree(source_dir, env=env)


def _check_clean_working_tree(source_dir: Path, *, allow_staged_index: bool = False) -> None:
    # 检查未跟踪及被忽略的注入文件
    untracked = run_git(
        source_dir, ["status", "--porcelain", "--untracked-files=all", "--ignored=matching"]
    ).stdout
    bad_lines = []
    for line in untracked.splitlines():
        if not line:
            continue
        code = line[:2]
        if allow_staged_index and code[0] in ("A", "M", "D", "R") and code[1] == " ":
            continue
        if line.startswith("?? ") and line[3:].startswith("subprojects/"):
            # 上游子模块工作树中的未跟踪文件由 submodule 状态校验负责
            continue
        bad_lines.append(line)
    if bad_lines:
        raise RuntimeError("上游工作区存在未预期的改动或注入文件：\n" + "\n".join(bad_lines))

    # 即使被 --assume-unchanged / --skip-worktree 隐藏，diff-files 仍能发现工作区差异
    worktree_diff = run_git(source_dir, ["diff-files", "--name-status"]).stdout.strip()
    if worktree_diff:
        raise RuntimeError(f"上游工作区文件与暂存索引不一致：\n{worktree_diff}")

    if not allow_staged_index:
        index_diff = run_git(source_dir, ["diff-index", "--cached", "--name-status", "HEAD"]).stdout.strip()
        if index_diff:
            raise RuntimeError(f"上游暂存区不干净：\n{index_diff}")


def verify_upstream_checkout(
    source_dir: Path,
    *,
    lock_path: Path = LOCK_PATH,
    patches_dir: Path = PATCHES_DIR,
    series_file: Path = SERIES_PATH,
    patched: bool = False,
) -> dict[str, Any]:
    if not (source_dir / ".git").exists():
        raise FileNotFoundError(f"上游目录不是有效的 git 仓库：{source_dir}")
    toplevel = Path(run_git(source_dir, ["rev-parse", "--show-toplevel"]).stdout.strip()).resolve()
    if toplevel != source_dir.resolve():
        raise RuntimeError(f"source 必须是 git 仓库根目录：expected={toplevel}, actual={source_dir}")

    lock = load_lock(lock_path)
    expected_commit = str(lock["upstream"]["commit"])
    patches = validate_patch_series_sync(lock, patches_dir=patches_dir, series_path=series_file)

    replaces = run_git(source_dir, ["for-each-ref", "refs/replace/"]).stdout.strip()
    if replaces:
        raise RuntimeError(f"禁止在上游仓库使用 git replace 引用：\n{replaces}")

    head_sha = run_git(source_dir, ["rev-parse", "HEAD"]).stdout.strip()
    if head_sha != expected_commit:
        raise RuntimeError(
            f"上游 HEAD 与 source-lock.json 不一致：expected={expected_commit}, actual={head_sha}"
        )

    submodules = validate_submodules(lock, source_dir)

    if not patched or not patches:
        _check_clean_working_tree(source_dir, allow_staged_index=False)
        head_tree = run_git(source_dir, ["rev-parse", f"{expected_commit}^{{tree}}"]).stdout.strip()
        if index_tree(source_dir) != head_tree:
            raise RuntimeError("工作区索引树与锁定基线不一致")
        return {
            "mode": "patched" if patched else "clean",
            "head": head_sha,
            "baseCommit": expected_commit,
            "tree": head_tree,
            "patchCount": len(patches),
            "submodules": submodules,
        }

    _check_clean_working_tree(source_dir, allow_staged_index=True)
    want_tree = expected_tree(source_dir, patches, base=expected_commit)
    actual_tree = index_tree(source_dir)
    if actual_tree != want_tree:
        raise RuntimeError(
            f"已打补丁的索引树与补丁系列重放结果不匹配：expected={want_tree}, actual={actual_tree}"
        )
    return {
        "mode": "patched",
        "head": head_sha,
        "baseCommit": expected_commit,
        "tree": actual_tree,
        "patchCount": len(patches),
        "submodules": submodules,
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.series_only:
            lock = load_lock(args.lock.resolve())
            patches = validate_patch_series_sync(
                lock,
                patches_dir=args.patches_dir.resolve(),
                series_path=args.series_file.resolve(),
            )
            result: dict[str, Any] = {
                "seriesOnly": True,
                "baseCommit": lock["upstream"]["commit"],
                "submodules": lock.get("upstream", {}).get("submodules", {}),
                "patches": [{"file": p["file"], "sha256": p["sha256"]} for p in patches],
            }
        else:
            if args.source is None:
                raise ValueError("未指定 --series-only 时必须传递 --source")
            result = verify_upstream_checkout(
                args.source.resolve(),
                lock_path=args.lock.resolve(),
                patches_dir=args.patches_dir.resolve(),
                series_file=args.series_file.resolve(),
                patched=args.patched,
            )
    except Exception as exc:  # noqa: BLE001
        print(f"[verify-upstream] FAILED: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.series_only:
        print(
            f"[verify-upstream] OK (series-only): "
            f"base={result['baseCommit'][:12]}, patches={len(result['patches'])}, "
            f"submodules={len(result['submodules'])}"
        )
    else:
        print(
            f"[verify-upstream] OK ({result['mode']}): "
            f"base={result['baseCommit'][:12]}, tree={result['tree'][:12]}, "
            f"patches={result['patchCount']}, submodules={len(result['submodules'])}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
