# CHANGELOG

## v0.1.1

- 新增补丁 `0002-tyn-add-Android-touch-input-and-virtual-pad.patch`：接管 Android 触摸（轻点=左键、长按 450ms=右键/取消、拖动仅移指针），右下角半透明虚拟按键条（按游戏默认布局 + `AI5SDL2.INI` 的 `VIRTUALPAD` / `VIRTUALPADKEYS` 覆盖；支持输入动作、SDL 键名与 `MENU` 中键）。
- 新增补丁 `0003-tyn-support-Android-restart-via-host-activity-relaunch.patch`：Android 上 `restart()` 经 JNI 调用 `Ai5Activity.relaunchGame()`（以原启动参数重新拉起游戏并退出旧进程），替代无效的 `execv`（臭作菜单「Restart」）。
- 新增补丁 `0004-tyn-fix-Android-touch-coordinates-and-virtual-pad-re.patch`：触摸→逻辑坐标改用 `SDL_GetMouseState` 链路（修复部分设备 SurfaceView 宽度与 SDL 窗口宽不一致导致的命中偏移）；虚拟键改为按下即触发、抬起释放（支持 Ctrl/Shift 按住、滑出取消，长按右键成对按下/抬起）；绘制后恢复渲染器绘制状态，修复渲染清屏色残留导致的白边。
- 宿主 `Ai5Activity` 增加 `relaunchGame()`；应用主题 `AppTheme` 将窗口背景设为黑色，消除 16:10 画面两侧白边。

## v0.1.0

- 初始化包装仓库：锁定上游 `nunuhara/ai5-sdl2`（`5530d04`，tag `1.5.0`）与 submodule（`libai5` `9b490c3`、`nulib` `e007d00`）。
- 引入 Android 构建支持补丁系列（Meson Android `libmain.so` 目标 + 内嵌字体），由 `tools/ai5/export-patches.py` 导出。
- 新增 `tools/ai5/` 工具链：`source-lock.json` 校验、补丁应用/回滚、上游同步、依赖（SDL2/SDL2_ttf/SDL2_mixer/FreeType/libpng）NDK 交叉构建与宿主 APK 打包签名。
- 新增宿主层 `engine/ai5/host-apk/`：`Ai5LaunchActivity`（`com.tyranor.next.action.LAUNCH_AI5`）+ `Ai5Activity`（SDLActivity 子类，`:game` 进程，强制横屏）与 SDL2 Android 模板 Java 层。
- 已在 Pixel_10a（API 37 / arm64-v8a / 16KB 页）模拟器冒烟验收：`Ai5LaunchActivity` → `:game` 进程 → 加载 `libSDL2`/`libSDL2_ttf`/`libSDL2_mixer`/`libmain.so` → `SDL_main` 运行并弹出预期错误框（占位目录缺 `START.MES`）。
- 新增 CI：补丁/清单校验、上游同步 PR、Release 构建。
