#!/usr/bin/env python3
"""静态校验宿主 AndroidManifest.xml 与构建产物 APK 的清单契约。"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai5_common import HOST_MANIFEST_PATH, LOCK_PATH, load_lock  # noqa: E402

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def _android_attr(elem: ET.Element, name: str) -> str | None:
    return elem.get(f"{ANDROID_NS}{name}")


def _resolve_activity_name(package: str, name: str) -> str:
    if name.startswith("."):
        return package + name
    if "." not in name:
        return package + "." + name
    return name


def check_static_manifest(manifest_path: Path, lock_path: Path = LOCK_PATH) -> dict[str, object]:
    lock = load_lock(lock_path)
    host = lock["host"]
    package = str(host["packageName"])

    tree = ET.parse(manifest_path)
    root = tree.getroot()
    if root.tag != "manifest":
        raise RuntimeError(f"根元素不是 manifest：{root.tag}")
    actual_package = root.get("package")
    if actual_package != package:
        raise RuntimeError(f"manifest package 不一致：expected={package}, actual={actual_package}")

    forbidden_actions = {"android.intent.action.MAIN"}
    forbidden_categories = {
        "android.intent.category.LAUNCHER",
        "android.intent.category.LEANBACK_LAUNCHER",
    }
    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag == "action" and _android_attr(elem, "name") in forbidden_actions:
            raise RuntimeError("禁止声明 android.intent.action.MAIN")
        if tag == "category" and _android_attr(elem, "name") in forbidden_categories:
            raise RuntimeError("禁止声明 LAUNCHER / LEANBACK_LAUNCHER 桌面入口")

    app = root.find("application")
    if app is None:
        raise RuntimeError("manifest 缺少 application 节点")

    uses_sdk = root.find("uses-sdk")
    if uses_sdk is None:
        raise RuntimeError("manifest 缺少 uses-sdk")
    if _android_attr(uses_sdk, "minSdkVersion") != str(host["minSdk"]):
        raise RuntimeError(
            f"minSdkVersion 不一致：expected={host['minSdk']}, actual={_android_attr(uses_sdk, 'minSdkVersion')}"
        )
    if _android_attr(uses_sdk, "targetSdkVersion") != str(host["targetSdk"]):
        raise RuntimeError(
            f"targetSdkVersion 不一致：expected={host['targetSdk']}, "
            f"actual={_android_attr(uses_sdk, 'targetSdkVersion')}"
        )

    activities = {_resolve_activity_name(package, a.get(f"{ANDROID_NS}name", "")): a for a in app.findall("activity")}

    launch_name = str(host["launchActivity"])
    runtime_name = str(host["runtimeActivity"])
    if launch_name not in activities:
        raise RuntimeError(f"缺少外部入口 Activity：{launch_name}")
    if runtime_name not in activities:
        raise RuntimeError(f"缺少游戏窗口 Activity：{runtime_name}")

    launch = activities[launch_name]
    if _android_attr(launch, "exported") != "true":
        raise RuntimeError(f"{launch_name} 必须 exported=true")
    if _android_attr(launch, "launchMode") != "singleTask":
        raise RuntimeError(f"{launch_name} 必须 launchMode=singleTask")
    action_names = {
        _android_attr(a, "name")
        for f in launch.findall("intent-filter")
        for a in f.findall("action")
    }
    if str(host["launchAction"]) not in action_names:
        raise RuntimeError(f"{launch_name} 缺少 action {host['launchAction']}")
    category_names = {
        _android_attr(c, "name")
        for f in launch.findall("intent-filter")
        for c in f.findall("category")
    }
    if "android.intent.category.DEFAULT" not in category_names:
        raise RuntimeError(f"{launch_name} 缺少 android.intent.category.DEFAULT")

    runtime = activities[runtime_name]
    if _android_attr(runtime, "exported") != "false":
        raise RuntimeError(f"{runtime_name} 必须 exported=false")
    if _android_attr(runtime, "process") != ":game":
        raise RuntimeError(f"{runtime_name} 必须 process=\":game\"")

    return {
        "package": package,
        "activities": sorted(activities.keys()),
        "launchAction": host["launchAction"],
    }


def check_apk_with_aapt2(apk_path: Path, aapt2: Path, lock_path: Path = LOCK_PATH) -> dict[str, object]:
    lock = load_lock(lock_path)
    host = lock["host"]
    expected_abis = list(lock.get("android", {}).get("abis", []))
    apk_path = apk_path.resolve()
    if not apk_path.is_file():
        raise FileNotFoundError(f"APK 不存在：{apk_path}")

    proc = subprocess.run(
        [str(aapt2), "dump", "badging", str(apk_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"aapt2 dump badging 失败：{proc.stderr or proc.stdout}")
    badging = proc.stdout

    pkg_match = re.search(r"package: name='([^']+)' versionCode='([^']*)' versionName='([^']*)'", badging)
    if not pkg_match:
        raise RuntimeError("无法从 badging 解析 package 信息")
    name, version_code, version_name = pkg_match.groups()
    if name != host["packageName"]:
        raise RuntimeError(f"APK 包名不一致：expected={host['packageName']}, actual={name}")
    if version_code != str(host["versionCode"]):
        raise RuntimeError(f"APK versionCode 不一致：expected={host['versionCode']}, actual={version_code}")
    if version_name != str(host["versionName"]):
        raise RuntimeError(f"APK versionName 不一致：expected={host['versionName']}, actual={version_name}")
    if "launchable-activity:" in badging:
        raise RuntimeError("APK 不允许包含 launchable-activity（桌面入口）")

    sdk_match = re.search(r"(?:minSdkVersion|sdkVersion):'(\d+)'", badging)
    target_match = re.search(r"targetSdkVersion:'(\d+)'", badging)
    if not sdk_match or int(sdk_match.group(1)) != int(host["minSdk"]):
        raise RuntimeError(f"APK minSdkVersion 不一致：{sdk_match.group(1) if sdk_match else None}")
    if not target_match or int(target_match.group(1)) != int(host["targetSdk"]):
        raise RuntimeError(f"APK targetSdkVersion 不一致：{target_match.group(1) if target_match else None}")

    native_match = re.search(r"native-code: ((?:'[^']+' ?)+)", badging)
    native_abis = re.findall(r"'([^']+)'", native_match.group(1)) if native_match else []
    missing = [abi for abi in expected_abis if abi not in native_abis]
    if missing:
        raise RuntimeError(f"APK 缺少 ABI：{missing}（实际 {native_abis}）")

    return {
        "package": name,
        "versionCode": version_code,
        "versionName": version_name,
        "nativeAbis": native_abis,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="校验 AI5WIN 宿主 Manifest 与 APK 契约")
    parser.add_argument("--manifest", type=Path, default=HOST_MANIFEST_PATH, help="AndroidManifest.xml 路径")
    parser.add_argument("--lock", type=Path, default=LOCK_PATH, help="source-lock.json 路径")
    parser.add_argument("--apk", type=Path, default=None, help="可选：同时校验 APK 产物")
    parser.add_argument("--aapt2", type=Path, default=None, help="校验 APK 时使用的 aapt2 路径")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        result: dict[str, object] = {
            "manifest": check_static_manifest(args.manifest.resolve(), args.lock.resolve())
        }
        if args.apk is not None:
            if args.aapt2 is None:
                raise ValueError("校验 APK 时必须提供 --aapt2")
            result["apk"] = check_apk_with_aapt2(args.apk.resolve(), args.aapt2.resolve(), args.lock.resolve())
    except Exception as exc:  # noqa: BLE001
        print(f"[check-host-manifest] FAILED: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"[check-host-manifest] OK: package={result['manifest']['package']}, "
            f"activities={len(result['manifest']['activities'])}"
            + (f", apk={result['apk']['versionName']}" if "apk" in result else "")
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
