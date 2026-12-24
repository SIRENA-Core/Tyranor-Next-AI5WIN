# AGENTS.md

本文件面向协作者与 AI Agent，约定 `Tyranor-Next-AI5WIN` 仓库的架构边界、补丁规范与必过校验。所有对话回复、代码注释与文档默认使用简体中文（技术标识与 API 名保持英文原名）。

## 1. 仓库定位与边界

- **唯一职责**：将上游 [`nunuhara/ai5-sdl2`](https://github.com/nunuhara/ai5-sdl2)（elf AI5WIN 游戏引擎的跨平台实现）包装为供 `Tyranor-Next` 显式调用的 Android 外置宿主 APK，维护 Android 运行时补丁系列、第三方依赖交叉构建脚本与上游同步工具链。
- **不跨仓越界**：`Tyranor-Next` 主工程代码位于主仓库，不在本仓库复制主 App 源码；本仓库不维护桌面端发行目标。
- **严禁拷入上游源码**：不得将 `ai5-sdl2` 源码直接复制提交进本仓库。上游版本完全通过 [`engine/ai5/source-lock.json`](engine/ai5/source-lock.json) 锁定。

## 2. 不可违背的技术约束

1. **上游改动能且仅能以补丁形式存在**
   - 所有针对 `ai5-sdl2` 的新增或修改必须以 `git format-patch` 补丁形式维护在 [`engine/ai5/patches/`](engine/ai5/patches/README.md)。
   - 补丁应保持纯增量与最小化，优先新增文件、不改动桌面既有源码，方便随上游 `master` 自动同步。
   - **禁止修改 submodule 内文件**（`subprojects/libai5` 与 `subprojects/libai5/nulib` 是独立 git 仓库，其版本随锁定上游提交的 gitlink 走，见 `upstream.submodules`）。
   - **禁止手改** `*.patch`、`series` 或 `source-lock.json` 中的补丁 `sha256`；必须由 [`tools/ai5/export-patches.py`](tools/ai5/export-patches.py) 从外部上游补丁分支导出。
2. **禁止桌面图标与非授权入口**
   - `AndroidManifest.xml` 与编译后 APK 严禁包含 `android.intent.category.LAUNCHER`、`LEANBACK_LAUNCHER` 或 `android.intent.action.MAIN`（显式组件启动除外）。
   - 唯一外部入口为 `Ai5LaunchActivity`（`exported="true"`，`launchMode="singleTask"`，action `com.tyranor.next.action.LAUNCH_AI5`），游戏运行窗口 `Ai5Activity`（继承 SDLActivity）必须保持 `exported="false"` 与 `process=":game"`。
3. **不信任输入边界与沙盒**
   - `Ai5LaunchActivity` 必须校验 `GAME_DIR` 为绝对路径、拒绝 `.`/`..`/控制字符穿越，并确认目标目录存在后才拉起 `:game` 进程。
   - 游戏数据默认只通过 POSIX 路径访问；使用应用私有外部目录（`Android/data/<pkg>/files/...`）时不需要任何存储权限。
4. **零污染构建与上游自动同步**
   - 上游克隆、依赖源码/构建缓存、Meson 构建目录、APK 暂存与签名产物一律输出到仓库外部目录，确保本仓库工作区干净。
   - 依赖版本（SDL2/SDL2_ttf/SDL2_mixer/freetype/libpng）与 NDK/build-tools 版本固化在 `source-lock.json`，由 `build-deps.py` 校验 tarball SHA-256 后从源码交叉构建，不做在线浮动下载。
   - CI 固定签名：三个 workflow 优先用 Secrets `AI5_KEYSTORE_BASE64` / `AI5_STORE_PASS` / `AI5_KEY_ALIAS` / `AI5_KEY_PASS` 解码出的固定 keystore（经 `AI5_KEYSTORE_FILE` 等环境变量传给 `build-apk.py`），缺失时 `--dev` 才回退 `build_root/dev-debug.keystore`；严禁把 keystore 或密码提交进仓库或写入日志。
5. **编码规范**
   - 全仓库文本使用 UTF-8（无 BOM）与 `LF` 行尾（`*.patch` 在 `.gitattributes` 中设为 `-text`）。

## 3. 标准作业与验证命令

```bash
# 补丁系列与锁文件静态校验（无需上游克隆）
python3 tools/ai5/verify-upstream.py --series-only
python3 tools/ai5/test-patch-series.py
python3 tools/ai5/test-upstream-integrity.py
python3 tools/ai5/check-host-manifest.py

# 上游工作区补丁应用与状态校验（<Ai5Src> 为仓库外的 ai5-sdl2 克隆）
python3 tools/ai5/apply-patches.py --source <Ai5Src>
python3 tools/ai5/verify-upstream.py --source <Ai5Src> --patched

# 全链路构建（依赖交叉编译 + Meson 交叉编译 libmain.so + 宿主 APK 打包签名）并校验 APK
python3 tools/ai5/build-apk.py --dev --source <Ai5Src> --build-root <OutDir>

# 同步上游新提交（自动重放补丁队列、更新 source-lock.json）
python3 tools/ai5/sync-upstream.py --source <Ai5Src>

# 从外部补丁分支重新导出补丁系列
python3 tools/ai5/export-patches.py --source <Ai5Src> --branch tyn
```

## 4. 文档维护原则

- [`README.md`](README.md) 与本文件须保持清晰、精简、与实际代码及 CI 门禁一致。
- 如无用户明确指令，禁止擅自修改签名密钥配置或强制覆盖远端已发布 Tag。
