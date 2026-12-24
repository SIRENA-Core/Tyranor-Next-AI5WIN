#!/usr/bin/env python3
"""校验 source-lock.json 的完整性、依赖清单与宿主 Manifest 静态契约。"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai5_common import (  # noqa: E402
    HOST_MANIFEST_PATH,
    LOCK_PATH,
    PATCHES_DIR,
    REPO_ROOT,
    SERIES_PATH,
    load_lock,
    sha256_file,
    validate_patch_series_sync,
)

_spec = importlib.util.spec_from_file_location("check_manifest_mod", Path(__file__).resolve().parent / "check-host-manifest.py")
assert _spec and _spec.loader
check_manifest_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_manifest_mod)

EXPECTED_DEPS = {"sdl2", "sdl2_ttf", "sdl2_mixer", "freetype", "libpng"}
EXPECTED_SUBMODULES = {"subprojects/libai5", "subprojects/libai5/nulib"}


def main() -> int:
    lock = load_lock(LOCK_PATH)
    upstream = lock["upstream"]

    assert upstream["repo"].startswith("https://github.com/nunuhara/ai5-sdl2"), upstream["repo"]
    assert upstream["branch"] in ("master", "main")
    assert upstream["license"] == "GPL-2.0-or-later"
    assert set(upstream.get("submodules", {})) == EXPECTED_SUBMODULES

    assert lock["patches"]["dir"] == "engine/ai5/patches"
    assert lock["patches"]["seriesFile"] == "engine/ai5/patches/series"
    assert (REPO_ROOT / lock["patches"]["dir"]).resolve() == PATCHES_DIR.resolve()
    assert (REPO_ROOT / lock["patches"]["seriesFile"]).resolve() == SERIES_PATH.resolve()
    validate_patch_series_sync(lock, patches_dir=PATCHES_DIR, series_path=SERIES_PATH)

    host = lock["host"]
    for key in ("packageName", "launchActivity", "runtimeActivity", "launchAction", "minSdk", "targetSdk", "versionCode", "versionName"):
        assert key in host, f"host.{key} 缺失"
    assert host["launchActivity"].endswith("Ai5LaunchActivity")
    assert host["runtimeActivity"].endswith("Ai5Activity")

    android = lock["android"]
    assert set(android["abis"]) <= {"arm64-v8a", "x86_64"} and android["abis"]
    assert android["ndk"] and android["buildTools"]
    assert int(android["pageSize"]) in (4096, 16384, 65536)

    deps = lock["deps"]
    assert set(deps) == EXPECTED_DEPS, f"依赖集合变化：{sorted(deps)}"
    for name, dep in deps.items():
        assert dep["version"], f"deps.{name}.version 为空"
        assert dep["url"].startswith("https://"), f"deps.{name}.url 非 https"
    # 本地若已有 tarball 缓存则顺带核对 SHA-256（可选）
    cache_dir = REPO_ROOT.parent / "Tyranor-Next-AI5WIN-build" / "deps-cache"
    if cache_dir.is_dir():
        for name, dep in deps.items():
            tarball = cache_dir / Path(dep["url"]).name
            if tarball.is_file():
                assert sha256_file(tarball) == dep["sha256"], f"{tarball.name} SHA-256 与锁文件不一致"

    manifest = check_manifest_mod.check_static_manifest(HOST_MANIFEST_PATH, LOCK_PATH)
    assert manifest["package"] == host["packageName"]

    print(
        f"[test-upstream-integrity] OK: upstream={upstream['commit'][:12]} ({upstream['tag']}), "
        f"submodules={len(upstream['submodules'])}, deps={len(deps)}, "
        f"patch(es)={len(lock['patches']['series'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
