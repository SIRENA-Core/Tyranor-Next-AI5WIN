#!/usr/bin/env python3
"""校验 patch 系列与 source-lock.json 的一致性约束及防篡改行为。"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai5_common import (  # noqa: E402
    LOCK_PATH,
    PATCHES_DIR,
    SERIES_PATH,
    load_lock,
    validate_patch_series_sync,
)


def expect_error(fn, label: str) -> None:
    try:
        fn()
    except Exception:
        return
    raise AssertionError(f"预期失败但通过了：{label}")


def main() -> int:
    lock = load_lock(LOCK_PATH)
    entries = validate_patch_series_sync(lock, patches_dir=PATCHES_DIR, series_path=SERIES_PATH)
    assert len(entries) == len(lock["patches"]["series"])

    names = [e["file"] for e in entries]
    assert names == sorted(names), "补丁顺序必须稳定"
    numbers = [int(n.split("-", 1)[0]) for n in names]
    assert numbers == list(range(1, len(numbers) + 1)), f"补丁编号必须从 0001 连续递增：{numbers}"

    with tempfile.TemporaryDirectory(prefix="ai5-test-patches-") as tmp:
        tmp_path = Path(tmp)
        tmp_patches = tmp_path / "patches"
        shutil.copytree(PATCHES_DIR, tmp_patches)
        tmp_series = tmp_patches / "series"
        tmp_lock = tmp_path / "source-lock.json"
        tmp_lock.write_text(json.dumps(lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        # 基线应通过
        validate_patch_series_sync(lock, patches_dir=tmp_patches, series_path=tmp_series)

        if entries:
            first_patch = tmp_patches / entries[0]["file"]
            original = first_patch.read_bytes()

            # SHA-256 篡改必须被拒绝
            first_patch.write_bytes(original + b"\n# tampered\n")
            expect_error(
                lambda: validate_patch_series_sync(lock, patches_dir=tmp_patches, series_path=tmp_series),
                "补丁 SHA-256 被篡改",
            )
            first_patch.write_bytes(original)

        # 未登记的 .patch 必须被拒绝
        extra = tmp_patches / "9999-tyn-extra.patch"
        extra.write_text("dummy\n", encoding="utf-8")
        expect_error(
            lambda: validate_patch_series_sync(lock, patches_dir=tmp_patches, series_path=tmp_series),
            "存在未登记的补丁文件",
        )
        extra.unlink()

        # series 与 lock 不一致必须被拒绝
        if entries:
            bad_series = tmp_path / "bad-series"
            bad_series.write_text("# bad\n", encoding="utf-8")
            expect_error(
                lambda: validate_patch_series_sync(lock, patches_dir=tmp_patches, series_path=bad_series),
                "series 与 lock 不一致",
            )

    print(f"[test-patch-series] OK: {len(entries)} patch(es)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
