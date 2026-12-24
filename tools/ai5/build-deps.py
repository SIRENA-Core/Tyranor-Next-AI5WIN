#!/usr/bin/env python3
"""为 Android 交叉构建 ai5-sdl2 所需第三方依赖（SDL2/SDL2_ttf/SDL2_mixer/FreeType/libpng）。

所有源码 tarball、解压目录、构建目录与安装前缀均位于仓库外部（--build-root），
按 source-lock.json 的 deps 段校验 SHA-256 后从源码构建。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai5_common import LOCK_PATH, load_lock, write_lf_utf8  # noqa: E402

ABI_SPECS = {
    "arm64-v8a": {"cpu_family": "aarch64", "cpu": "aarch64", "triple": "aarch64-linux-android"},
    "x86_64": {"cpu_family": "x86_64", "cpu": "x86_64", "triple": "x86_64-linux-android"},
}

# 依赖包构建顺序
PACKAGE_ORDER = ("freetype", "sdl2", "sdl2_ttf", "sdl2_mixer", "libpng")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_ndk_dir(android_sdk: Path, expected_ndk: str) -> Path:
    pinned = android_sdk / "ndk" / expected_ndk
    if (pinned / "source.properties").is_file():
        return pinned.resolve()
    for env_var in ("ANDROID_NDK_HOME", "ANDROID_NDK_ROOT"):
        val = os.environ.get(env_var)
        if val and (Path(val) / "source.properties").is_file():
            return Path(val).resolve()
    ndk_root = android_sdk / "ndk"
    if ndk_root.is_dir():
        for entry in sorted(ndk_root.iterdir(), reverse=True):
            if (entry / "source.properties").is_file():
                return entry.resolve()
    raise FileNotFoundError(f"找不到 Android NDK（期望 {expected_ndk}）")


def find_android_sdk(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit.resolve()
    for env_var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        val = os.environ.get(env_var)
        if val and Path(val).is_dir():
            return Path(val).resolve()
    home_sdk = Path.home() / "Library" / "Android" / "sdk"
    if home_sdk.is_dir():
        return home_sdk.resolve()
    home_sdk = Path.home() / "Android" / "Sdk"
    if home_sdk.is_dir():
        return home_sdk.resolve()
    raise FileNotFoundError("找不到 Android SDK，请设置 ANDROID_HOME 或传递 --android-sdk")


def ndk_host_tag(ndk_dir: Path) -> str:
    prebuilt = ndk_dir / "toolchains" / "llvm" / "prebuilt"
    candidates = ["linux-x86_64"] if os.name != "nt" else []
    if sys.platform == "darwin":
        candidates.insert(0, "darwin-x86_64")
    for name in candidates:
        if (prebuilt / name / "bin").is_dir():
            return name
    if prebuilt.is_dir():
        for entry in sorted(prebuilt.iterdir()):
            if (entry / "bin").is_dir():
                return entry.name
    raise FileNotFoundError(f"找不到 NDK 预编译工具链目录：{prebuilt}")


def run(
    cmd: list[str],
    *,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> None:
    print(f"[build-deps] $ {' '.join(str(c) for c in cmd)}", flush=True)
    proc = subprocess.run(cmd, check=False, env=env, cwd=str(cwd) if cwd else None)
    if proc.returncode != 0:
        raise RuntimeError(f"命令失败（exit={proc.returncode}）：{' '.join(str(c) for c in cmd)}")


def download_dep(dep: dict[str, str], cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    name = Path(dep["url"]).name
    dest = cache_dir / name
    if dest.is_file():
        if sha256_file(dest) == dep["sha256"]:
            return dest
        dest.unlink()
    tmp = dest.with_name(dest.name + ".part")
    run(["curl", "-fsSL", "--retry", "3", "--max-time", "600", "-o", str(tmp), dep["url"]])
    actual = sha256_file(tmp)
    if actual != dep["sha256"]:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name} SHA-256 校验失败：expected={dep['sha256']}, actual={actual}")
    tmp.replace(dest)
    return dest


def extract_dep(tarball: Path, work_dir: Path) -> Path:
    marker = work_dir / ".extracted"
    if marker.is_file():
        for entry in sorted(work_dir.iterdir()):
            if entry.is_dir():
                return entry
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True)
    with tarfile.open(tarball) as tf:
        try:
            tf.extractall(work_dir, filter="data")  # type: ignore[call-arg]
        except TypeError:
            tf.extractall(work_dir)
    marker.write_text("ok\n", encoding="utf-8")
    for entry in sorted(work_dir.iterdir()):
        if entry.is_dir():
            return entry
    raise RuntimeError(f"解压 {tarball} 后找不到源码目录")


def write_pc(prefix: Path, filename: str, content: str) -> None:
    pc_dir = prefix / "lib" / "pkgconfig"
    pc_dir.mkdir(parents=True, exist_ok=True)
    write_lf_utf8(pc_dir / filename, content)


def write_pc_files(prefix: Path, lock: dict[str, Any]) -> None:
    deps = lock["deps"]
    inc = f"prefix={prefix}\nexec_prefix=${{prefix}}\nlibdir=${{prefix}}/lib\nincludedir=${{prefix}}/include\n\n"

    ft_ver = deps["freetype"]["version"]
    ft_pc = (
        inc
        + f"Name: FreeType 2\nDescription: A free, high-quality, and portable font engine.\nVersion: {ft_ver}\n"
        + "Libs: -L${libdir} -lfreetype\nCflags: -I${includedir}/freetype2\n"
    )
    write_pc(prefix, "freetype2.pc", ft_pc)

    sdl_ver = deps["sdl2"]["version"]
    sdl_pc = (
        inc
        + f"Name: sdl2\nDescription: Simple DirectMedia Layer\nVersion: {sdl_ver}\n"
        + "Libs: -L${libdir} -lSDL2\nLibs.private: -lm -ldl -llog -lOpenSLES -lGLESv2 -landroid\n"
        + "Cflags: -I${includedir}/SDL2 -D_REENTRANT\n"
    )
    write_pc(prefix, "sdl2.pc", sdl_pc)
    write_pc(prefix, "SDL2.pc", sdl_pc)

    ttf_ver = deps["sdl2_ttf"]["version"]
    ttf_pc = (
        inc
        + f"Name: SDL2_ttf\nDescription: ttf library for Simple DirectMedia Layer with FreeType 2 support\n"
        + f"Version: {ttf_ver}\n"
        + "Requires.private: freetype2\n"
        + "Libs: -L${libdir} -lSDL2_ttf\nCflags: -I${includedir}/SDL2\n"
    )
    write_pc(prefix, "SDL2_ttf.pc", ttf_pc)
    write_pc(prefix, "sdl2_ttf.pc", ttf_pc)

    mix_ver = deps["sdl2_mixer"]["version"]
    mix_pc = (
        inc
        + f"Name: SDL2_mixer\nDescription: mixer library for Simple DirectMedia Layer\nVersion: {mix_ver}\n"
        + "Libs: -L${libdir} -lSDL2_mixer\nCflags: -I${includedir}/SDL2\n"
    )
    write_pc(prefix, "SDL2_mixer.pc", mix_pc)
    write_pc(prefix, "sdl2_mixer.pc", mix_pc)

    png_ver = deps["libpng"]["version"]
    png_pc = (
        inc
        + f"Name: libpng\nDescription: Loads and saves PNG files\nVersion: {png_ver}\n"
        + "Libs: -L${libdir} -lpng16\nLibs.private: -lz -lm\nCflags: -I${includedir}\n"
    )
    write_pc(prefix, "libpng.pc", png_pc)
    write_pc(prefix, "libpng16.pc", png_pc)


def cmake_configure_and_install(
    *,
    pkg: str,
    source_dir: Path,
    build_root: Path,
    abi: str,
    ndk_dir: Path,
    min_sdk: int,
    prefix: Path,
    extra_args: list[str],
    env: dict[str, str],
) -> None:
    toolchain = ndk_dir / "build" / "cmake" / "android.toolchain.cmake"
    build_dir = build_root / "deps-build" / abi / pkg
    if build_dir.exists():
        shutil.rmtree(build_dir)
    args = [
        "cmake",
        "-S", str(source_dir),
        "-B", str(build_dir),
        "-DCMAKE_TOOLCHAIN_FILE=" + str(toolchain),
        f"-DANDROID_ABI={abi}",
        f"-DANDROID_PLATFORM=android-{min_sdk}",
        "-DCMAKE_BUILD_TYPE=Release",
        f"-DCMAKE_INSTALL_PREFIX={prefix}",
        "-DCMAKE_INSTALL_LIBDIR=lib",
        "-DCMAKE_POSITION_INDEPENDENT_CODE=ON",
        f"-DCMAKE_PREFIX_PATH={prefix}",
        # NDK toolchain 将 CMAKE_FIND_ROOT_PATH_MODE_PACKAGE 设为 ONLY，需把安装前缀加入搜索根
        f"-DCMAKE_FIND_ROOT_PATH={prefix}",
    ]
    if shutil.which("ninja"):
        args += ["-G", "Ninja"]
    args += extra_args
    run(args, env=env)
    jobs = str(max(1, (os.cpu_count() or 4)))
    run(["cmake", "--build", str(build_dir), "--parallel", jobs], env=env)
    run(["cmake", "--install", str(build_dir)], env=env)


def build_abi(
    *,
    abi: str,
    build_root: Path,
    lock: dict[str, Any],
    ndk_dir: Path,
    cache_dir: Path,
    force: bool = False,
) -> Path:
    host_cfg = lock["host"]
    min_sdk = int(host_cfg["minSdk"])
    deps = lock["deps"]
    prefix = build_root / "deps" / abi / "prefix"
    stamp_path = build_root / "deps" / abi / "stamp.json"

    wanted_stamp = {
        "lockDeps": {name: deps[name]["version"] for name in PACKAGE_ORDER},
        "minSdk": min_sdk,
        "ndk": lock.get("android", {}).get("ndk", ndk_dir.name),
    }
    if not force and stamp_path.is_file():
        try:
            if json.loads(stamp_path.read_text(encoding="utf-8")) == wanted_stamp:
                if (prefix / "lib" / "libSDL2.so").is_file():
                    print(f"[build-deps] {abi}: 命中缓存，跳过构建（{prefix}）")
                    return prefix
        except json.JSONDecodeError:
            pass

    if prefix.exists():
        shutil.rmtree(prefix)
    prefix.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    host_tag = ndk_host_tag(ndk_dir)
    sysroot = ndk_dir / "toolchains" / "llvm" / "prebuilt" / host_tag / "sysroot"
    triple = ABI_SPECS[abi]["triple"]
    env["PKG_CONFIG_LIBDIR"] = str(prefix / "lib" / "pkgconfig")
    env["PKG_CONFIG_PATH"] = str(prefix / "lib" / "pkgconfig")
    env["CMAKE_PREFIX_PATH"] = str(prefix)

    tarballs = {name: download_dep(deps[name], cache_dir) for name in PACKAGE_ORDER}
    sources = {
        name: extract_dep(tarballs[name], build_root / "deps-work" / f"{name}-{deps[name]['version']}")
        for name in PACKAGE_ORDER
    }

    # 1. FreeType
    cmake_configure_and_install(
        pkg="freetype",
        source_dir=sources["freetype"],
        build_root=build_root,
        abi=abi,
        ndk_dir=ndk_dir,
        min_sdk=min_sdk,
        prefix=prefix,
        extra_args=[
            "-DBUILD_SHARED_LIBS=ON",
            "-DFT_DISABLE_HARFBUZZ=ON",
            "-DFT_DISABLE_BROTLI=ON",
            "-DFT_DISABLE_BZIP2=ON",
            "-DFT_DISABLE_PNG=ON",
            "-DFT_DISABLE_ZLIB=ON",
        ],
        env=env,
    )
    write_pc_files(prefix, lock)

    # 2. SDL2
    cmake_configure_and_install(
        pkg="sdl2",
        source_dir=sources["sdl2"],
        build_root=build_root,
        abi=abi,
        ndk_dir=ndk_dir,
        min_sdk=min_sdk,
        prefix=prefix,
        extra_args=[
            "-DSDL_SHARED=ON",
            "-DSDL_STATIC=OFF",
            "-DSDL_TEST_LIBRARY=OFF",
            "-DSDL_TESTS=OFF",
        ],
        env=env,
    )
    write_pc_files(prefix, lock)

    # 3. SDL2_ttf（链接外部 FreeType 与 SDL2）
    cmake_configure_and_install(
        pkg="sdl2_ttf",
        source_dir=sources["sdl2_ttf"],
        build_root=build_root,
        abi=abi,
        ndk_dir=ndk_dir,
        min_sdk=min_sdk,
        prefix=prefix,
        extra_args=[
            "-DBUILD_SHARED_LIBS=ON",
            "-DSDL2TTF_VENDORED=OFF",
            "-DSDL2TTF_SAMPLES=OFF",
            "-DSDL2TTF_HARFBUZZ=OFF",
        ],
        env=env,
    )
    write_pc_files(prefix, lock)

    # 4. SDL2_mixer（vendored 解码器：dr_wav/dr_mp3/minimp3/stb_vorbis/dr_flac）
    cmake_configure_and_install(
        pkg="sdl2_mixer",
        source_dir=sources["sdl2_mixer"],
        build_root=build_root,
        abi=abi,
        ndk_dir=ndk_dir,
        min_sdk=min_sdk,
        prefix=prefix,
        extra_args=[
            "-DBUILD_SHARED_LIBS=ON",
            "-DSDL2MIXER_VENDORED=ON",
            "-DSDL2MIXER_DEPS_SHARED=OFF",
            "-DSDL2MIXER_SAMPLES=OFF",
            "-DSDL2MIXER_MOD=OFF",
            "-DSDL2MIXER_MIDI=OFF",
            "-DSDL2MIXER_OPUS=OFF",
            "-DSDL2MIXER_WAVPACK=OFF",
            "-DSDL2MIXER_GME=OFF",
            "-DSDL2MIXER_FLAC=ON",
            "-DSDL2MIXER_MP3=ON",
            "-DSDL2MIXER_MP3_MINIMP3=ON",
            "-DSDL2MIXER_VORBIS=STB",
        ],
        env=env,
    )
    write_pc_files(prefix, lock)

    # 5. libpng（链接 NDK sysroot 中的 zlib）
    zlib_lib = sysroot / "usr" / "lib" / triple / str(min_sdk) / "libz.so"
    zlib_inc = sysroot / "usr" / "include"
    cmake_configure_and_install(
        pkg="libpng",
        source_dir=sources["libpng"],
        build_root=build_root,
        abi=abi,
        ndk_dir=ndk_dir,
        min_sdk=min_sdk,
        prefix=prefix,
        extra_args=[
            "-DPNG_SHARED=ON",
            "-DPNG_STATIC=OFF",
            "-DPNG_TESTS=OFF",
            "-DPNG_TOOLS=OFF",
            "-DPNG_FRAMEWORK=OFF",
            f"-DZLIB_LIBRARY={zlib_lib}",
            f"-DZLIB_INCLUDE_DIR={zlib_inc}",
        ],
        env=env,
    )
    write_pc_files(prefix, lock)

    required_libs = ["libSDL2.so", "libSDL2_ttf.so", "libSDL2_mixer.so", "libfreetype.so", "libpng16.so"]
    missing = [name for name in required_libs if not (prefix / "lib" / name).is_file()]
    if missing:
        raise RuntimeError(f"{abi} 依赖构建后缺少产物：{missing}（{prefix / 'lib'}）")

    stamp_path.parent.mkdir(parents=True, exist_ok=True)
    write_lf_utf8(stamp_path, json.dumps(wanted_stamp, ensure_ascii=False, indent=2) + "\n")
    print(f"[build-deps] {abi}: 完成（{prefix}）")
    return prefix


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="交叉构建 ai5-sdl2 的 Android 第三方依赖")
    parser.add_argument("--build-root", required=True, type=Path, help="外部构建目录")
    parser.add_argument("--abis", default=None, help="目标 ABI（逗号分隔，默认取 source-lock.json 的 android.abis）")
    parser.add_argument("--android-sdk", type=Path, default=None, help="显式指定 Android SDK 目录")
    parser.add_argument("--lock", type=Path, default=LOCK_PATH, help="source-lock.json 路径")
    parser.add_argument("--force", action="store_true", help="忽略缓存强制重建")
    return parser.parse_args(argv)


def ensure_deps(
    build_root: Path,
    abis: list[str],
    lock: dict[str, Any],
    ndk_dir: Path,
    *,
    force: bool = False,
    cache_dir: Path | None = None,
) -> dict[str, Path]:
    build_root = build_root.resolve()
    cache = (cache_dir or (build_root / "deps-cache")).resolve()
    prefixes: dict[str, Path] = {}
    for abi in abis:
        if abi not in ABI_SPECS:
            raise ValueError(f"不支持的 ABI：{abi}")
        prefixes[abi] = build_abi(
            abi=abi,
            build_root=build_root,
            lock=lock,
            ndk_dir=ndk_dir,
            cache_dir=cache,
            force=force,
        )
    return prefixes


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        lock = load_lock(args.lock.resolve())
        android_sdk = find_android_sdk(args.android_sdk)
        ndk_dir = find_ndk_dir(android_sdk, str(lock.get("android", {}).get("ndk", "")))
        abis = (
            [a.strip() for a in args.abis.split(",") if a.strip()]
            if args.abis
            else list(lock.get("android", {}).get("abis", ["arm64-v8a"]))
        )
        ensure_deps(args.build_root.resolve(), abis, lock, ndk_dir, force=args.force)
    except Exception as exc:  # noqa: BLE001
        print(f"[build-deps] FAILED: {exc}", file=sys.stderr)
        return 1
    print("[build-deps] OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
