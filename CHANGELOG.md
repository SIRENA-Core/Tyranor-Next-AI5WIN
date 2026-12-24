# CHANGELOG

## v0.1.0

- 初始化包装仓库：锁定上游 `nunuhara/ai5-sdl2`（`5530d04`，tag `1.5.0`）与 submodule（`libai5` `9b490c3`、`nulib` `e007d00`）。
- 引入 Android 构建支持补丁系列（Meson Android `libmain.so` 目标 + 内嵌字体），由 `tools/ai5/export-patches.py` 导出。
- 新增 `tools/ai5/` 工具链：`source-lock.json` 校验、补丁应用/回滚、上游同步、依赖（SDL2/SDL2_ttf/SDL2_mixer/FreeType/libpng）NDK 交叉构建与宿主 APK 打包签名。
- 新增宿主层 `engine/ai5/host-apk/`：`Ai5LaunchActivity`（`com.tyranor.next.action.LAUNCH_AI5`）+ `Ai5Activity`（SDLActivity 子类，`:game` 进程，强制横屏）与 SDL2 Android 模板 Java 层。
- 已在 Pixel_10a（API 37 / arm64-v8a / 16KB 页）模拟器冒烟验收：`Ai5LaunchActivity` → `:game` 进程 → 加载 `libSDL2`/`libSDL2_ttf`/`libSDL2_mixer`/`libmain.so` → `SDL_main` 运行并弹出预期错误框（占位目录缺 `START.MES`）。
- 新增 CI：补丁/清单校验、上游同步 PR、Release 构建。
