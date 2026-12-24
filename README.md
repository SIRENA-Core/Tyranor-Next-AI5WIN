# Tyranor-Next-AI5WIN

专为 `Tyranor-Next` 提供 AI5WIN（elf AI5 引擎，上游 [`nunuhara/ai5-sdl2`](https://github.com/nunuhara/ai5-sdl2)）Android 外置宿主 APK 的包装仓库。

本仓库**不复制上游源码、不搬运上游历史**：上游通过 [`engine/ai5/source-lock.json`](engine/ai5/source-lock.json) 锁定 commit 与递归 submodule（`libai5` → `nulib`），所有 Android 适配以 [`engine/ai5/patches/`](engine/ai5/patches/) 下的 `git format-patch` 补丁系列维护，可随时执行同步脚本追上游 `master`。

## 仓库结构

| 路径 | 作用 |
| --- | --- |
| `engine/ai5/source-lock.json` | 锁定上游仓库/分支/commit/tag、submodule commit、补丁 SHA-256、宿主配置（包名/入口/SDK/版本号）、Android 配置（ABI/NDK/build-tools）与依赖版本 |
| `engine/ai5/patches/` | 叠在锁定上游之上的 Android 构建/运行时补丁系列（`series` + `NNNN-tyn-*.patch`） |
| `engine/ai5/host-apk/` | 宿主契约：`AndroidManifest.xml`、`Ai5LaunchActivity`/`Ai5Activity` 与 SDL2 Android 模板 Java 层（`org.libsdl.app`） |
| `tools/ai5/` | 同步、校验、导出、依赖交叉构建与 APK 构建脚本 |
| `.github/workflows/` | 校验 CI、上游同步 PR CI、Release 构建 CI |

## 宿主契约

- **唯一外部入口**：`Ai5LaunchActivity`（`com.tyranor.next.action.LAUNCH_AI5`，`exported="true"`，`launchMode="singleTask"`），读取 `GAME_DIR`（游戏目录绝对路径，必填）、`GAME`（可选 `--game` 引擎 id）、`ARGS`（可选附加参数，空白分隔）。
- **游戏运行窗口**：`Ai5Activity`（`exported="false"`，`process=":game"`），继承 `org.libsdl.app.SDLActivity`，按顺序加载 `SDL2`、`SDL2_ttf`、`SDL2_mixer`、`main`，并把上述参数作为 `argv[1..]` 传给 `SDL_main`（`ai5-sdl2` 的 `main` 支持直接传游戏目录并 `chdir`）。
- **存储**：推荐把游戏放入 `Android/data/com.tyranor.next.ai5/files/games/<name>/`（应用私有外部目录，无需任何权限，不触发授权引导）；使用 `/sdcard` 其他共享存储路径时，首次启动会先弹出存储权限引导（仿 AGE）：Android 11+ 跳转「所有文件访问」授权页（`Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION`，失败回退应用详情页），Android 8–10 请求 `WRITE_EXTERNAL_STORAGE` 权限；授权后返回前台自动继续启动，未授权则提示并结束。存档与截图写在游戏目录（cwd）内。
- **触摸与虚拟按键**（补丁 0002/0004/0006）：SDL 的触摸合成鼠标事件被接管——**轻点**=左键（`ACTIVATE`）、**长按 450ms**=右键（`CANCEL`）、拖动只移动指针；右下角绘制半透明虚拟按键条，按下即触发、抬起释放（支持按住 Ctrl/Shift 持续快进，滑出按钮即松开；按游戏默认：YU-NO 等 `CANCEL,CTRL,SPACE`，遗作 `CANCEL,SPACE,S,L`，臭作 `CANCEL,SPACE,F1,MENU`），最右侧带**收起/展开图标**（展开态 `>` 收起为角落 `<`，再点展开；`AI5SDL2.INI` 可用 `[AI5SDL2] VIRTUALPAD=0` 彻底关闭、`VIRTUALPADKEYS=...` 自定义，逗号分隔：`CANCEL/SPACE/CTRL/SHIFT/L/S/TAB/...`、SDL 键名如 `F1`、特殊 `MENU`=中键点击）。
- **Restart**（补丁 0003）：Android 上 `execv` 无效，`restart()` 改为经 JNI 调用 `Ai5Activity.relaunchGame()` 重启游戏进程（臭作菜单使用）。
- **单窗口叠加层**（补丁 0005）：SDL Android 仅支持单窗口（第二窗口会直接报错），臭作的 `SPACE` 日程表、`F1` 状态栏与 `MENU` 上下文菜单（含 Restart/Quit）改为主窗口逻辑坐标叠加渲染；日程表按视口缩放并支持左右滑动滚屏与网格点击，弹出菜单支持触摸悬停/点击/子菜单、长按或 Esc 或点外部关闭（底部预留虚拟键条高度）。
- **弹窗样式**：播放器内 SDL 消息框（Fatal Error、Really Quit? 等）由 `Ai5Activity` 复写 `messageboxCreateAndShow` 渲染为 **MD3 深色风格** Dialog（28dp 圆角 tonal 容器、24sp 标题、14sp 正文、右侧胶囊按钮，默认按钮填充 tonal、其余文本按钮 + ripple；不引入 AndroidX/Material 依赖、未改动 SDL 模板文件）；补丁 0007 保证从弹出菜单触发弹窗前先重绘主画面，避免菜单残影。
- **构建产物**：`libmain.so` 由 `tools/ai5/build-apk.py` 在仓库外用 Meson 交叉编译上游 + 补丁得到，内嵌字体；`libSDL2.so` 等依赖由 `build-deps.py` 按锁定版本从源码用 NDK 交叉编译。

## 构建

前置：Python 3.9+、`meson`、`ninja`、`pkg-config`、`xxd`、JDK 17、Android SDK（含 build-tools 与 NDK，版本见 `source-lock.json` 的 `android` 段）、网络（首次下载依赖 tarball，之后离线缓存）。

```bash
# 1. 在仓库外准备上游工作区并检出锁定提交（首次）
git -c core.autocrlf=false clone --recurse-submodules https://github.com/nunuhara/ai5-sdl2.git ../ai5-sdl2-src
git -C ../ai5-sdl2-src checkout --detach "$(python3 -c "import json;print(json.load(open('engine/ai5/source-lock.json'))['upstream']['commit'])")"
git -C ../ai5-sdl2-src submodule update --init --recursive --force

# 2. 全链路构建（依赖交叉编译 + Meson + APK 打包签名，全部输出到仓库外）
python3 tools/ai5/build-apk.py --dev --source ../ai5-sdl2-src --build-root ../Tyranor-Next-AI5WIN-build
# 产物：<build-root>/out/Tyranor-Next-AI5WIN.apk（固定资产名，发布附件同名；--output-apk 可另存）

# 3. 单独验证
python3 tools/ai5/verify-upstream.py --series-only
python3 tools/ai5/verify-upstream.py --source ../ai5-sdl2-src --patched
```

签名：CI（三个 workflow）统一使用 GitHub Secrets `AI5_KEYSTORE_BASE64` / `AI5_STORE_PASS` / `AI5_KEY_ALIAS` / `AI5_KEY_PASS` 解码出的固定 keystore（当前为与本地开发调试一致的 `androiddebugkey`，证书 SHA-256 `80:26:FE:47:47:11:00:3F:4B:F2:C3:22:3A:BB:03:CF:72:B3:7D:46:BF:3A:F4:08:3F:B5:7D:34:2D:CE:9A:B7`），每次 CI 产物签名一致、可覆盖安装；未配置 Secrets 时 `--dev` 回退到 `build_root/dev-debug.keystore`（首次自动生成）。本地固定签名可传 `--keystore <path> --store-pass <pwd> --key-alias <alias> --key-pass <pwd>`，或环境变量 `AI5_KEYSTORE_FILE` / `AI5_STORE_PASS` / `AI5_KEY_ALIAS` / `AI5_KEY_PASS`（兼容 `ANDROID_KEYSTORE_FILE` / `ANDROID_KEYSTORE_PASSWORD` / `ANDROID_KEY_ALIAS` / `ANDROID_KEY_PASSWORD`）；构建输出会打印 `签名: source=fixed|dev-auto, alias=..., cert-sha256=...`。

## 维护与上游同步

```bash
# 同步上游新提交：fetch → 检出 → 重放补丁队列（冲突即失败并回滚）→ 更新 source-lock.json
python3 tools/ai5/sync-upstream.py --source ../ai5-sdl2-src
# 如需发版号更新：追加 --release-tag v0.2.0（versionName 更新且 versionCode 自动 +1）

# 修改 Android 适配：在外部工作区基于锁定提交建补丁分支，逐 commit 提交（标题 ASCII，以 tyn: 开头）
python3 tools/ai5/export-patches.py --source ../ai5-sdl2-src --branch tyn
```

详细规范见 [AGENTS.md](AGENTS.md)、[engine/ai5/patches/README.md](engine/ai5/patches/README.md)。

## 许可

自有代码与补丁：GPL-2.0-or-later（见 [LICENSE](LICENSE)）；上游与第三方组件声明见 [NOTICE.md](NOTICE.md)。
