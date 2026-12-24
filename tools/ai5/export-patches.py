#!/usr/bin/env python3
"""从外部 ai5-sdl2 工作区分支导出补丁系列并同步更新 series 与 source-lock.json。"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
from ai5_common import (  # noqa: E402
    FORMAT_CONFIG_PINS,
    FORMAT_OPTIONS,
    LOCK_PATH,
    PATCH_NAME_RE,
    PATCHES_DIR,
    SERIES_PATH,
    atomic_write_bytes,
    load_lock,
    run_git,
    save_series_file,
    sha256_file,
    validate_patch_series_sync,
)

_spec = importlib.util.spec_from_file_location("verify_upstream_mod", TOOLS_DIR / "verify-upstream.py")
assert _spec and _spec.loader
verify_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify_mod)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="从上游补丁分支导出稳定补丁系列与 SHA-256 清单")
    parser.add_argument("--source", required=True, type=Path, help="包含补丁分支的外部 ai5-sdl2 克隆")
    parser.add_argument("--branch", default="HEAD", help="要导出的补丁分支或提交（默认 HEAD）")
    parser.add_argument("--lock", type=Path, default=LOCK_PATH, help="source-lock.json 路径")
    parser.add_argument("--patches-dir", type=Path, default=PATCHES_DIR, help="patches 输出目录")
    parser.add_argument("--series-file", type=Path, default=SERIES_PATH, help="series 输出路径")
    return parser.parse_args(argv)


def export_patches(
    source_dir: Path,
    *,
    branch: str = "HEAD",
    lock_path: Path = LOCK_PATH,
    patches_dir: Path = PATCHES_DIR,
    series_file: Path = SERIES_PATH,
) -> dict[str, object]:
    source_dir = source_dir.resolve()
    lock_path = lock_path.resolve()
    patches_dir = patches_dir.resolve()
    series_file = series_file.resolve()

    if not (source_dir / ".git").exists():
        raise FileNotFoundError(f"上游目录不是 git 仓库：{source_dir}")
    toplevel = Path(run_git(source_dir, ["rev-parse", "--show-toplevel"]).stdout.strip()).resolve()
    if toplevel != source_dir:
        raise RuntimeError(f"--source 必须是仓库根目录：{source_dir}")

    lock = load_lock(lock_path)
    revision = str(lock["upstream"]["commit"])

    tip = run_git(source_dir, ["rev-parse", "--verify", f"{branch}^{{commit}}"]).stdout.strip()
    is_anc = run_git(source_dir, ["merge-base", "--is-ancestor", revision, tip], check=False)
    if is_anc.returncode != 0:
        raise RuntimeError(f"分支 {branch} 不是基于锁定基线 {revision} 创建的")
    merges = run_git(source_dir, ["rev-list", "--merges", f"{revision}..{tip}"]).stdout.strip()
    if merges:
        raise RuntimeError("补丁分支必须是线性的（检测到合并提交），请先变基")

    with tempfile.TemporaryDirectory(prefix="ai5-export-") as tmp:
        tmp_path = Path(tmp)
        formatted = tmp_path / "formatted"
        formatted.mkdir()

        rev_count = int(run_git(source_dir, ["rev-list", "--count", f"{revision}..{tip}"]).stdout.strip())
        entries: list[dict[str, object]] = []
        if rev_count > 0:
            run_git(
                source_dir,
                [*FORMAT_CONFIG_PINS, "format-patch", *FORMAT_OPTIONS, "-o", str(formatted), f"{revision}..{tip}"],
            )
            for path in sorted(formatted.glob("*.patch")):
                if not PATCH_NAME_RE.fullmatch(path.name):
                    raise RuntimeError(f"非法补丁文件名 {path.name!r}，请使用 ASCII 提交标题")
                entries.append({"file": path.name, "sha256": sha256_file(path), "path": path})

        replayed_tree = verify_mod.expected_tree(source_dir, entries, base=revision)
        branch_tree = run_git(source_dir, ["rev-parse", f"{tip}^{{tree}}"]).stdout.strip()
        if replayed_tree != branch_tree:
            raise RuntimeError(
                f"导出补丁重放后的树与分支末端不一致：replayed={replayed_tree}, branch={branch_tree}"
            )

        # 在临时目录整体预检通过后再原子落盘
        stage_dir = tmp_path / "stage"
        stage_patches = stage_dir / "patches"
        stage_patches.mkdir(parents=True)
        for item in entries:
            atomic_write_bytes(stage_patches / str(item["file"]), Path(item["path"]).read_bytes())
        stage_series = stage_patches / "series"
        save_series_file([str(item["file"]) for item in entries], stage_series)
        updated_lock = json.loads(json.dumps(lock))
        updated_lock.setdefault("patches", {})["series"] = [
            {"file": item["file"], "sha256": item["sha256"]} for item in entries
        ]
        stage_lock = stage_dir / "source-lock.json"
        atomic_write_bytes(stage_lock, (json.dumps(updated_lock, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        validate_patch_series_sync(updated_lock, patches_dir=stage_patches, series_path=stage_series)

        patches_dir.mkdir(parents=True, exist_ok=True)
        for item in entries:
            atomic_write_bytes(patches_dir / str(item["file"]), (stage_patches / str(item["file"])).read_bytes())
        atomic_write_bytes(series_file, stage_series.read_bytes())
        atomic_write_bytes(lock_path, stage_lock.read_bytes())
        keep = {str(item["file"]) for item in entries}
        for old in patches_dir.glob("*.patch"):
            if old.name not in keep:
                old.unlink()

    validate_patch_series_sync(load_lock(lock_path), patches_dir=patches_dir, series_path=series_file)
    return {
        "revision": revision,
        "tip": tip,
        "tree": branch_tree,
        "patches": [{"file": e["file"], "sha256": e["sha256"]} for e in entries],
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        res = export_patches(
            args.source,
            branch=args.branch,
            lock_path=args.lock,
            patches_dir=args.patches_dir,
            series_file=args.series_file,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[export-patches] FAILED: {exc}", file=sys.stderr)
        return 1

    print(f"[export-patches] OK: exported {len(res['patches'])} patch(es) (tree={str(res['tree'])[:12]}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
