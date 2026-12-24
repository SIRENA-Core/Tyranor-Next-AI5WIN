#!/usr/bin/env python3
"""跨平台可复现构建并校验 Tyranor-Next AI5WIN 外置宿主 APK，所有中间产物输出到仓库外部。

流程：校验/应用上游补丁 → 交叉构建依赖（build-deps）→ Meson 交叉编译 libmain.so
→ 编译宿主 Java 层 → aapt2/d8 打包 → zipalign + apksigner 签名 → 校验产物。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
from ai5_common import (  # noqa: E402
    HOST_DIR,
    HOST_MANIFEST_PATH,
    LOCK_PATH,
    REPO_ROOT,
    load_lock,
)


def _load_tool(filename: str, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, TOOLS_DIR / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


apply_patches_mod = _load_tool("apply-patches.py", "apply_patches_build")
verify_upstream_mod = _load_tool("verify-upstream.py", "verify_upstream_build")
build_deps_mod = _load_tool("build-deps.py", "build_deps_build")
check_manifest_mod = _load_tool("check-host-manifest.py", "check_manifest_build")

HOST_APK_NAME = "Tyranor-Next-AI5WIN.apk"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="构建并校验 Tyranor-Next AI5WIN 外置宿主 APK")
    parser.add_argument("--source", required=True, type=Path, help="外部 ai5-sdl2 上游工作区路径")
    parser.add_argument("--build-root", required=True, type=Path, help="外部构建与产物输出目录（位于仓库外）")
    parser.add_argument("--output-apk", type=Path, default=None, help="可选：复制最终已签名 APK 到指定路径")
    parser.add_argument("--abis", default=None, help="目标 ABI（逗号分隔，默认取 source-lock.json 的 android.abis）")
    parser.add_argument("--dev", action="store_true", help="允许使用调试签名：优先固定密钥（--keystore 或 AI5_KEYSTORE_FILE 环境变量），未提供时使用 build_root 下自动生成的临时调试密钥")
    parser.add_argument("--keystore", type=Path, default=None, help="签名 keystore 路径（默认读 AI5_KEYSTORE_FILE / ANDROID_KEYSTORE_FILE 环境变量）")
    parser.add_argument("--store-pass", default=None, help="keystore 密码（默认读 AI5_STORE_PASS / ANDROID_KEYSTORE_PASSWORD 环境变量）")
    parser.add_argument("--key-alias", default=None, help="签名 alias（默认读 AI5_KEY_ALIAS / ANDROID_KEY_ALIAS 环境变量）")
    parser.add_argument("--key-pass", default=None, help="key 密码（默认读 AI5_KEY_PASS / ANDROID_KEY_PASSWORD 环境变量）")
    parser.add_argument("--android-sdk", type=Path, default=None, help="显式指定 Android SDK 目录")
    parser.add_argument("--java-home", type=Path, default=None, help="显式指定 JDK 17 目录")
    parser.add_argument("--skip-apply-patches", action="store_true", help="假设外部工作区已干净打好补丁，跳过重置")
    parser.add_argument("--force-deps", action="store_true", help="强制重新交叉编译全部依赖")
    return parser.parse_args(argv)


def find_java_home(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit.resolve()
    if os.environ.get("JAVA_HOME") and Path(os.environ["JAVA_HOME"]).is_dir():
        return Path(os.environ["JAVA_HOME"]).resolve()
    javac = shutil.which("javac")
    if javac:
        return Path(javac).resolve().parent.parent
    raise FileNotFoundError("找不到 JDK 17，请设置 JAVA_HOME 或传递 --java-home")


def find_sdk_tool(android_sdk: Path, build_tools_version: str, name: str) -> Path:
    bt_dir = android_sdk / "build-tools" / build_tools_version
    if not bt_dir.is_dir():
        bt_root = android_sdk / "build-tools"
        dirs = sorted(bt_root.iterdir(), reverse=True) if bt_root.is_dir() else []
        if not dirs:
            raise FileNotFoundError(f"找不到 Android build-tools：{bt_dir}")
        bt_dir = dirs[0]
    exts = (".bat", ".exe", "") if os.name == "nt" else ("",)
    for ext in exts:
        candidate = bt_dir / f"{name}{ext}"
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"在 {bt_dir} 中找不到 {name}")


def find_android_jar(android_sdk: Path, target_sdk: int) -> Path:
    platforms = android_sdk / "platforms"
    exact = platforms / f"android-{target_sdk}" / "android.jar"
    if exact.is_file():
        return exact
    candidates = sorted(platforms.glob(f"android-{target_sdk}*/android.jar"))
    if candidates:
        return candidates[-1]
    candidates = sorted(platforms.glob("android-*/android.jar"))
    if candidates:
        return candidates[-1]
    raise FileNotFoundError(f"找不到 android.jar（targetSdk={target_sdk}）：{platforms}")


def run_cmd(
    cmd: list[str],
    *,
    env: dict[str, str] | None = None,
    log_prefix: str = "build-apk",
) -> subprocess.CompletedProcess[str]:
    print(f"[{log_prefix}] $ {' '.join(str(c) for c in cmd)}", flush=True)
    proc = subprocess.run(cmd, check=False, env=env, text=True, capture_output=True)
    if proc.stdout:
        sys.stdout.write(proc.stdout if proc.stdout.endswith("\n") else proc.stdout + "\n")
    if proc.stderr:
        sys.stderr.write(proc.stderr if proc.stderr.endswith("\n") else proc.stderr + "\n")
    if proc.returncode != 0:
        raise RuntimeError(f"命令失败（exit={proc.returncode}）：{' '.join(str(c) for c in cmd)}")
    return proc


def write_cross_file(
    cross_path: Path,
    abi: str,
    ndk_dir: Path,
    prefix: Path,
    min_sdk: int,
) -> Path:
    spec = build_deps_mod.ABI_SPECS[abi]
    host_tag = build_deps_mod.ndk_host_tag(ndk_dir)
    bin_dir = ndk_dir / "toolchains" / "llvm" / "prebuilt" / host_tag / "bin"
    clang = bin_dir / f"{spec['triple']}{min_sdk}-clang"
    if not clang.is_file():
        raise FileNotFoundError(f"找不到 NDK clang：{clang}")
    pkg_config = shutil.which("pkg-config")
    if not pkg_config:
        raise FileNotFoundError("找不到 pkg-config 可执行文件")
    cross_path.parent.mkdir(parents=True, exist_ok=True)
    text = (
        "[binaries]\n"
        f"c = '{clang}'\n"
        f"ar = '{bin_dir / 'llvm-ar'}'\n"
        f"strip = '{bin_dir / 'llvm-strip'}'\n"
        f"ranlib = '{bin_dir / 'llvm-ranlib'}'\n"
        f"pkgconfig = '{pkg_config}'\n"
        "\n"
        "[host_machine]\n"
        "system = 'android'\n"
        f"cpu_family = '{spec['cpu_family']}'\n"
        f"cpu = '{spec['cpu']}'\n"
        "endian = 'little'\n"
        "\n"
        "[properties]\n"
        "needs_exe_wrapper = true\n"
        f"pkg_config_libdir = '{prefix / 'lib' / 'pkgconfig'}'\n"
    )
    cross_path.write_text(text, encoding="utf-8", newline="\n")
    return cross_path


def build_libmain(
    *,
    source_dir: Path,
    build_root: Path,
    abi: str,
    prefix: Path,
    ndk_dir: Path,
    min_sdk: int,
) -> Path:
    meson_root = build_root / "meson"
    meson_dir = meson_root / abi
    if meson_dir.exists():
        shutil.rmtree(meson_dir)
    meson_root.mkdir(parents=True, exist_ok=True)
    cross = write_cross_file(meson_root / f"cross-{abi}.ini", abi, ndk_dir, prefix, min_sdk)

    env = os.environ.copy()
    env["PKG_CONFIG_LIBDIR"] = str(prefix / "lib" / "pkgconfig")
    env["PKG_CONFIG_PATH"] = str(prefix / "lib" / "pkgconfig")
    env.pop("PKG_CONFIG_ALLOW_SYSTEM_CFLAGS", None)
    env.pop("PKG_CONFIG_ALLOW_SYSTEM_LIBS", None)

    run_cmd(
        [
            "meson",
            "setup",
            str(meson_dir),
            str(source_dir),
            "--cross-file",
            str(cross),
            "--buildtype=release",
            "-Dsdl_mixer=enabled",
            "-Dprefix=/usr/local",
        ],
        env=env,
    )
    run_cmd(["meson", "compile", "-C", str(meson_dir)], env=env)

    libmain = meson_dir / "libmain.so"
    if not libmain.is_file():
        matches = sorted(meson_dir.rglob("libmain.so"))
        if not matches:
            raise FileNotFoundError(f"Meson 未产出 libmain.so：{meson_dir}")
        libmain = matches[0]

    host_tag = build_deps_mod.ndk_host_tag(ndk_dir)
    strip = ndk_dir / "toolchains" / "llvm" / "prebuilt" / host_tag / "bin" / "llvm-strip"
    if strip.is_file():
        run_cmd([str(strip), "--strip-unneeded", str(libmain)])
    return libmain


def collect_native_libs(libmain: Path, prefix: Path) -> list[Path]:
    libs = [libmain]
    lib_dir = prefix / "lib"
    for path in sorted(lib_dir.glob("*.so")):
        if path.is_symlink():
            continue
        libs.append(path)
    return libs


def compile_host_java(
    *,
    java_home: Path,
    android_jar: Path,
    host_dir: Path,
    stage_dir: Path,
    extra_sources: list[Path] | None = None,
) -> Path:
    classes_dir = stage_dir / "classes"
    if classes_dir.exists():
        shutil.rmtree(classes_dir)
    classes_dir.mkdir(parents=True)
    sources = sorted((host_dir / "src" / "main" / "java").rglob("*.java"))
    if not sources:
        raise FileNotFoundError(f"找不到宿主 Java 源：{host_dir}")
    if extra_sources:
        sources.extend(extra_sources)
    javac = java_home / "bin" / "javac"
    cmd = [
        str(javac),
        "-encoding",
        "UTF-8",
        "-source",
        "8",
        "-target",
        "8",
        "-classpath",
        str(android_jar),
        "-Xlint:-options",
        "-d",
        str(classes_dir),
        *[str(s) for s in sources],
    ]
    run_cmd(cmd, log_prefix="javac")

    classes_jar = stage_dir / "classes.jar"
    with zipfile.ZipFile(classes_jar, "w", zipfile.ZIP_DEFLATED) as zf:
        for cls in sorted(classes_dir.rglob("*.class")):
            zf.write(cls, cls.relative_to(classes_dir).as_posix())
    return classes_jar


def dex_classes(classes_jar: Path, stage_dir: Path, d8: Path, android_jar: Path, min_sdk: int) -> Path:
    dex_dir = stage_dir / "dex"
    if dex_dir.exists():
        shutil.rmtree(dex_dir)
    dex_dir.mkdir(parents=True)
    run_cmd(
        [
            str(d8),
            "--release",
            "--min-api",
            str(min_sdk),
            "--lib",
            str(android_jar),
            "--output",
            str(dex_dir),
            str(classes_jar),
        ],
        log_prefix="d8",
    )
    dex = dex_dir / "classes.dex"
    if not dex.is_file():
        raise FileNotFoundError(f"d8 未产出 classes.dex：{dex_dir}")
    return dex


def link_resources(
    *,
    aapt2: Path,
    android_jar: Path,
    host_dir: Path,
    stage_dir: Path,
    version_code: int,
    version_name: str,
    java_dir: Path | None = None,
) -> Path:
    res_dir = host_dir / "res"
    compiled_res = stage_dir / "res-compiled.zip"
    if res_dir.is_dir() and any(res_dir.rglob("*")):
        run_cmd(
            [str(aapt2), "compile", "--dir", str(res_dir), "-o", str(compiled_res)],
            log_prefix="aapt2",
        )
    base_apk = stage_dir / "base.apk"
    cmd = [
        str(aapt2),
        "link",
        "-o",
        str(base_apk),
        "-I",
        str(android_jar),
        "--manifest",
        str(host_dir / "AndroidManifest.xml"),
        "--version-code",
        str(version_code),
        "--version-name",
        version_name,
    ]
    if java_dir is not None:
        if java_dir.exists():
            shutil.rmtree(java_dir)
        java_dir.mkdir(parents=True)
        cmd.extend(["--java", str(java_dir)])
    if compiled_res.is_file():
        cmd.append(str(compiled_res))
    run_cmd(cmd, log_prefix="aapt2")
    return base_apk


def package_apk(
    *,
    base_apk: Path,
    dex: Path,
    stage_dir: Path,
    libs_by_abi: dict[str, list[Path]],
) -> Path:
    unsigned_apk = stage_dir / "unsigned.apk"
    if unsigned_apk.exists():
        unsigned_apk.unlink()
    with zipfile.ZipFile(base_apk) as zin, zipfile.ZipFile(unsigned_apk, "w") as zout:
        for info in zin.infolist():
            zout.writestr(info, zin.read(info.filename))
        zout.write(dex, "classes.dex", compress_type=zipfile.ZIP_DEFLATED)
        for abi, libs in libs_by_abi.items():
            for lib in libs:
                zout.write(lib, f"lib/{abi}/{lib.name}", compress_type=zipfile.ZIP_DEFLATED)
    return unsigned_apk


def resolve_signing(
    args: argparse.Namespace,
    build_root: Path,
    keytool: Path,
) -> tuple[Path, str, str, str, str]:
    """解析签名密钥：优先 CLI/环境变量的固定密钥；--dev 且未提供固定密钥时回退 build_root 调试密钥。"""
    keystore_arg = args.keystore
    if keystore_arg is None:
        env_ks = os.environ.get("AI5_KEYSTORE_FILE") or os.environ.get("ANDROID_KEYSTORE_FILE")
        if env_ks:
            keystore_arg = Path(env_ks)
    store_pass = args.store_pass or os.environ.get("AI5_STORE_PASS") or os.environ.get("ANDROID_KEYSTORE_PASSWORD")
    key_alias = args.key_alias or os.environ.get("AI5_KEY_ALIAS") or os.environ.get("ANDROID_KEY_ALIAS")
    key_pass = args.key_pass or os.environ.get("AI5_KEY_PASS") or os.environ.get("ANDROID_KEY_PASSWORD")

    if keystore_arg is not None:
        keystore = keystore_arg.resolve()
        if not keystore.is_file():
            raise FileNotFoundError(f"keystore 不存在：{keystore}")
        if not store_pass or not key_alias:
            raise ValueError("使用固定签名 keystore 时必须提供 store-pass 与 key-alias（CLI 或环境变量）")
        if not key_pass:
            key_pass = store_pass
        return keystore, store_pass, key_alias, key_pass, "fixed"

    if not args.dev:
        raise ValueError("非 --dev 构建需提供固定签名 keystore（--keystore 或 AI5_KEYSTORE_FILE / ANDROID_KEYSTORE_FILE 环境变量）")

    keystore = build_root / "dev-debug.keystore"
    if not keystore.is_file():
        run_cmd(
            [
                str(keytool),
                "-genkeypair",
                "-keystore",
                str(keystore),
                "-storepass",
                "android",
                "-keypass",
                "android",
                "-alias",
                "androiddebugkey",
                "-keyalg",
                "RSA",
                "-keysize",
                "2048",
                "-validity",
                "10000",
                "-dname",
                "CN=Android Debug,O=Android,C=US",
            ],
            log_prefix="keytool",
        )
    return keystore, "android", "androiddebugkey", "android", "dev-auto"


def sign_apk(
    *,
    unsigned_apk: Path,
    aligned_apk: Path,
    final_apk: Path,
    zipalign: Path,
    apksigner: Path,
    keytool: Path,
    build_root: Path,
    args: argparse.Namespace,
) -> dict[str, str]:
    if aligned_apk.exists():
        aligned_apk.unlink()
    run_cmd(
        [str(zipalign), "-p", "-f", "4", str(unsigned_apk), str(aligned_apk)],
        log_prefix="zipalign",
    )
    keystore, store_pass, key_alias, key_pass, source = resolve_signing(args, build_root, keytool)

    if final_apk.exists():
        final_apk.unlink()
    run_cmd(
        [
            str(apksigner),
            "sign",
            "--ks",
            str(keystore),
            "--ks-key-alias",
            key_alias,
            "--ks-pass",
            f"pass:{store_pass}",
            "--key-pass",
            f"pass:{key_pass}",
            "--out",
            str(final_apk),
            str(aligned_apk),
        ],
        log_prefix="apksigner",
    )
    verify = run_cmd(
        [str(apksigner), "verify", "--verbose", "--print-certs", str(final_apk)],
        log_prefix="apksigner",
    )
    cert_sha256 = ""
    for line in (verify.stdout or "").splitlines():
        if "certificate SHA-256 digest" in line:
            cert_sha256 = line.split(":", 1)[1].strip()
            break
    return {
        "source": source,
        "keystore": str(keystore),
        "alias": key_alias,
        "cert_sha256": cert_sha256,
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    source_dir = args.source.resolve()
    build_root = args.build_root.resolve()
    try:
        if build_root == REPO_ROOT or REPO_ROOT in build_root.parents:
            raise ValueError("--build-root 必须位于本仓库外部（零污染构建）")

        lock = load_lock(LOCK_PATH)
        host = lock["host"]
        min_sdk = int(host["minSdk"])
        version_code = int(host["versionCode"])
        version_name = str(host["versionName"])
        abis = (
            [a.strip() for a in args.abis.split(",") if a.strip()]
            if args.abis
            else list(lock.get("android", {}).get("abis", ["arm64-v8a"]))
        )

        # 1. 校验/应用补丁
        if args.skip_apply_patches:
            apply_res: dict[str, Any] = verify_upstream_mod.verify_upstream_checkout(source_dir, patched=True)
        else:
            apply_res = apply_patches_mod.apply_patches(source_dir)
        print(
            f"[build-apk] 上游补丁就绪（{apply_res.get('state', apply_res.get('mode'))}）："
            f"base={str(apply_res.get('baseCommit', ''))[:12]}, patches={apply_res.get('patchCount')}"
        )

        # 2. SDK / NDK / JDK
        android_sdk = build_deps_mod.find_android_sdk(args.android_sdk)
        ndk_dir = build_deps_mod.find_ndk_dir(android_sdk, str(lock.get("android", {}).get("ndk", "")))
        java_home = find_java_home(args.java_home)
        bt_version = str(lock.get("android", {}).get("buildTools", ""))
        aapt2 = find_sdk_tool(android_sdk, bt_version, "aapt2")
        d8 = find_sdk_tool(android_sdk, bt_version, "d8")
        zipalign = find_sdk_tool(android_sdk, bt_version, "zipalign")
        apksigner = find_sdk_tool(android_sdk, bt_version, "apksigner")
        android_jar = find_android_jar(android_sdk, int(host["targetSdk"]))
        keytool = java_home / "bin" / "keytool"
        if not keytool.is_file():
            keytool = Path(shutil.which("keytool") or "")

        # 3. 依赖交叉编译
        prefixes = build_deps_mod.ensure_deps(
            build_root,
            abis,
            lock,
            ndk_dir,
            force=args.force_deps,
        )

        # 4. 每个 ABI 编译 libmain.so
        libs_by_abi: dict[str, list[Path]] = {}
        for abi in abis:
            libmain = build_libmain(
                source_dir=source_dir,
                build_root=build_root,
                abi=abi,
                prefix=prefixes[abi],
                ndk_dir=ndk_dir,
                min_sdk=min_sdk,
            )
            libs_by_abi[abi] = collect_native_libs(libmain, prefixes[abi])
            print(
                f"[build-apk] {abi}: libmain.so + {len(libs_by_abi[abi]) - 1} 个依赖库已就绪"
            )

        # 5. 宿主 Java 层与 APK 打包签名（先 aapt2 link 生成 R.java，再随宿主源一起编译）
        stage_dir = build_root / "host-stage"
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
        stage_dir.mkdir(parents=True)
        r_java_dir = stage_dir / "gen"
        base_apk = link_resources(
            aapt2=aapt2,
            android_jar=android_jar,
            host_dir=HOST_DIR,
            stage_dir=stage_dir,
            version_code=version_code,
            version_name=version_name,
            java_dir=r_java_dir,
        )
        classes_jar = compile_host_java(
            java_home=java_home,
            android_jar=android_jar,
            host_dir=HOST_DIR,
            stage_dir=stage_dir,
            extra_sources=sorted(r_java_dir.rglob("*.java")),
        )
        dex = dex_classes(classes_jar, stage_dir, d8, android_jar, min_sdk)
        unsigned_apk = package_apk(
            base_apk=base_apk,
            dex=dex,
            stage_dir=stage_dir,
            libs_by_abi=libs_by_abi,
        )
        aligned_apk = stage_dir / "aligned.apk"
        out_dir = build_root / "out"
        out_dir.mkdir(parents=True, exist_ok=True)
        final_apk = out_dir / HOST_APK_NAME
        signing = sign_apk(
            unsigned_apk=unsigned_apk,
            aligned_apk=aligned_apk,
            final_apk=final_apk,
            zipalign=zipalign,
            apksigner=apksigner,
            keytool=keytool,
            build_root=build_root,
            args=args,
        )
        print(
            f"[build-apk] 签名: source={signing['source']}, alias={signing['alias']}, "
            f"cert-sha256={signing['cert_sha256']}"
        )

        # 6. 校验清单与产物
        check_manifest_mod.check_static_manifest(HOST_MANIFEST_PATH)
        apk_info = check_manifest_mod.check_apk_with_aapt2(final_apk, aapt2)
        if args.output_apk is not None:
            output_apk = args.output_apk.resolve()
            output_apk.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(final_apk, output_apk)
            print(f"[build-apk] 已复制 APK 到 {output_apk}")

        print(
            f"[build-apk] OK: {final_apk} "
            f"(package={apk_info['package']}, version={apk_info['versionName']}, "
            f"abis={','.join(apk_info['nativeAbis'])}, size={final_apk.stat().st_size} bytes)"
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[build-apk] FAILED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
