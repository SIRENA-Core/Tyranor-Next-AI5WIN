# ai5-sdl2 上游补丁系列

本目录维护叠在锁定上游提交（见 [`../source-lock.json`](../source-lock.json)）之上的经审计补丁系列。
构建产物中的 Android 构建支持（Meson `libmain.so` 目标、内嵌字体启用等）均来自「锁定上游提交 + 本补丁系列」，不直接拷贝或修改上游源码。

| 文件 | 作用 |
| --- | --- |
| `NNNN-tyn-*.patch` | `git format-patch` 格式的补丁，四位序号递增，一个补丁一类改动 |
| `series` | 按顺序列出补丁文件名，每行一个；空行与 `#` 开头的行是注释 |
| `../source-lock.json` 的 `patches` | 完整性记录：`dir`、`seriesFile` 与有序的 `series: [{file, sha256}]` |

补丁文件、`series` 与 `source-lock.json` 三者必须完全一致：文件缺失、多出未登记的 `*.patch`、顺序不同或 SHA-256 不符时，`verify-upstream.py`、`apply-patches.py` 与 `build-apk.py` 都会直接失败。**不要手改 `.patch`、`series` 或 `sha256`**，务必通过下方导出流程生成。

## 补丁约束

- 不得改动 submodule（`subprojects/libai5`、`subprojects/libai5/nulib`）内的任何文件：它们是独立 git 仓库，版本由锁定上游提交的 gitlink 与 `source-lock.json` 的 `upstream.submodules` 决定。
- 优先新增加 Android 专用文件（如交叉编译配置生成逻辑放在 `tools/ai5/build-apk.py`），对上游既有文件只做最小必要修改，便于随上游 `master` 自动同步。

## 维护流程

```bash
# 1. 在仓库外部克隆上游并基于 source-lock.json 锁定提交建补丁分支
git -c core.autocrlf=false clone --recurse-submodules https://github.com/nunuhara/ai5-sdl2.git ../ai5-sdl2-src
cd ../ai5-sdl2-src
git submodule update --init --recursive
git checkout -b tyn <source-lock.json 中的 upstream.commit>

# 2. 每个逻辑改动提交为一个 commit（标题以 tyn: 开头并使用 ASCII 描述）
git add -A && git commit -m "tyn: describe change"

# 3. 导出补丁系列，自动重排编号、更新 series 并写入 source-lock.json 的 SHA-256
python3 ../Tyranor-Next-AI5WIN/tools/ai5/export-patches.py --source . --branch tyn
```

## 常用校验与同步命令

```bash
# 校验锁定上游与补丁系列完整性（无需上游克隆即可校验 series 与 sha256）
python3 tools/ai5/verify-upstream.py --series-only

# 将补丁系列应用到干净的上游克隆并校验（含递归 submodule 校验）
python3 tools/ai5/apply-patches.py --source ../ai5-sdl2-src
python3 tools/ai5/verify-upstream.py --source ../ai5-sdl2-src --patched

# 同步上游新提交（自动重放补丁队列、更新 submodule 记录与 source-lock.json）
python3 tools/ai5/sync-upstream.py --source ../ai5-sdl2-src
```
