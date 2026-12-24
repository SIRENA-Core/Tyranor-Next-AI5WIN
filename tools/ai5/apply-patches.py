#!/usr/bin/env python3
"""将 engine/ai5/patches/ 中的补丁队列应用到锁定 ai5-sdl2 上游工作区。"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
from ai5_common import (  # noqa: E402
    APPLY_OPTIONS,
    LOCK_PATH,
    PATCHES_DIR,
    SERIES_PATH,
    load_lock,
    run_git,
    validate_patch_series_sync,
)

_spec = importlib.util.spec_from_file_location("verify_upstream_mod", TOOLS_DIR / "verify-upstream.py")
assert _spec and _spec.loader
verify_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify_mod)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="将 ai5-sdl2 补丁队列应用到外部上游工作区")
    parser.add_argument("--source", required=True, type=Path, help="外部 ai5-sdl2 git 工作区")
    parser.add_argument("--lock", type=Path, default=LOCK_PATH, help="source-lock.json 路径")
    parser.add_argument("--patches-dir", type=Path, default=PATCHES_DIR, help="patches 目录")
    parser.add_argument("--series-file", type=Path, default=SERIES_PATH, help="series 文件路径")
    parser.add_argument("--report", type=Path, default=None, help="可选：写入 JSON 应用报告到仓库外路径")
    return parser.parse_args(argv)


def apply_patches(
    source_dir: Path,
    *,
    lock_path: Path = LOCK_PATH,
    patches_dir: Path = PATCHES_DIR,
    series_file: Path = SERIES_PATH,
) -> dict[str, object]:
    """Fail-closed 应用补丁系列：仅接受纯净基线或已精确应用该系列的检出。"""
    source_dir = source_dir.resolve()
    lock = load_lock(lock_path)
    patches = validate_patch_series_sync(lock, patches_dir=patches_dir, series_path=series_file)
    base_commit = str(lock["upstream"]["commit"])

    try:
        verify_mod.verify_upstream_checkout(
            source_dir, lock_path=lock_path, patches_dir=patches_dir, series_file=series_file, patched=False
        )
    except RuntimeError as pristine_err:
        try:
            res = verify_mod.verify_upstream_checkout(
                source_dir, lock_path=lock_path, patches_dir=patches_dir, series_file=series_file, patched=True
            )
            return {
                **res,
                "state": "already-applied",
                "patches": [p["file"] for p in patches],
            }
        except RuntimeError as patched_err:
            raise RuntimeError(
                "上游工作区既非纯净锁定基线，也非精确应用该补丁系列的状态 "
                f"(clean={pristine_err}; patched={patched_err})"
            ) from None

    if patches:
        # 先在临时索引中空跑校验，若任一补丁不适用则绝不触碰工作区
        verify_mod.expected_tree(source_dir, patches, base=base_commit)
        try:
            for patch in patches:
                run_git(source_dir, ["apply", "--index", *APPLY_OPTIONS, "--", str(patch["path"])])
        except RuntimeError:
            run_git(source_dir, ["read-tree", "--reset", "-u", "HEAD"])
            raise

    res = verify_mod.verify_upstream_checkout(
        source_dir, lock_path=lock_path, patches_dir=patches_dir, series_file=series_file, patched=True
    )
    return {
        **res,
        "state": "applied" if patches else "no-patches",
        "patches": [p["file"] for p in patches],
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    source = args.source.resolve()
    report = args.report.resolve() if args.report else None
    if report is not None and (report == source or source in report.parents):
        print("--report 必须位于上游源码目录之外", file=sys.stderr)
        return 2
    try:
        res = apply_patches(
            source,
            lock_path=args.lock.resolve(),
            patches_dir=args.patches_dir.resolve(),
            series_file=args.series_file.resolve(),
        )
        if report is not None:
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print(f"[apply-patches] FAILED: {exc}", file=sys.stderr)
        return 1

    print(f"[apply-patches] OK ({res['state']}): {res['patchCount']} patch(es).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
