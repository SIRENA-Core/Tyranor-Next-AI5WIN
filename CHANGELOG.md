# CHANGELOG

## v0.1.2

- 发布 APK 资产改为固定资产名 `Tyranor-Next-AI5WIN.apk`（`tools/ai5/build-apk.py` 输出与 Release 附件），对齐 `Tyranor-Next` 外置 APK 引擎模块统一接入要求的固定直链（`releases/latest/download/Tyranor-Next-AI5WIN.apk`）与 `ExternalEngineModuleRegistryTest` 命名约定；构建脚本改为先 `aapt2 link --java` 生成 `R.java` 再编译宿主 Java，支持宿主侧引用字符串资源。
- 宿主 `Ai5LaunchActivity` 增加存储权限引导（仿 AGE）：以共享存储路径（非应用私有目录）启动且未授权时先弹窗引导——Android 11+ 通过 `Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION` 打开「所有文件访问」授权页（无对应页面时回退应用详情页），Android 8–10 请求 `WRITE_EXTERNAL_STORAGE`；返回前台已授权则自动继续启动，未授权则提示并结束；应用私有外部目录（`Android/data/com.tyranor.next.ai5/...`）不触发引导。`AndroidManifest.xml` 的 `WRITE_EXTERNAL_STORAGE` `maxSdkVersion` 调整为 29、`Ai5LaunchActivity` 使用 `Theme.Translucent.NoTitleBar`，新增中/英/日三语言授权文案。

## v0.1.1

- 新增补丁 `0002-tyn-add-Android-touch-input-and-virtual-pad.patch`：接管 Android 触摸（轻点=左键、长按 450ms=右键/取消、拖动仅移指针），右下角半透明虚拟按键条（按游戏默认布局 + `AI5SDL2.INI` 的 `VIRTUALPAD` / `VIRTUALPADKEYS` 覆盖；支持输入动作、SDL 键名与 `MENU` 中键）。
- 新增补丁 `0003-tyn-support-Android-restart-via-host-activity-relaunch.patch`：Android 上 `restart()` 经 JNI 调用 `Ai5Activity.relaunchGame()`（以原启动参数重新拉起游戏并退出旧进程），替代无效的 `execv`（臭作菜单「Restart」）。
- 新增补丁 `0004-tyn-fix-Android-touch-coordinates-and-virtual-pad-re.patch`：触摸→逻辑坐标改用 `SDL_GetMouseState` 链路（修复部分设备 SurfaceView 宽度与 SDL 窗口宽不一致导致的命中偏移）；虚拟键改为按下即触发、抬起释放（支持 Ctrl/Shift 按住、滑出取消，长按右键成对按下/抬起）；绘制后恢复渲染器绘制状态，修复渲染清屏色残留导致的白边。
- 新增补丁 `0005-tyn-add-Android-single-window-overlay-for-auxiliary-.patch`：Android 单窗口叠加层——臭作 `SPACE` 日程表（缩放叠加、网格点击、左右滑动滚屏）、`F1` 状态栏、`MENU` 上下文菜单（触摸悬停/点击、子菜单、长按/Esc/点外部关闭，底部预留虚拟键条高度）；修复触摸 DOWN/UP 同批轮询时指针坐标未刷新导致菜单点击被判为「点外部」的问题。
- 新增补丁 `0006-tyn-add-collapsible-virtual-pad-toggle.patch`：虚拟按键条右侧新增收起/展开图标（展开态 `>`、收起态 `<`，点击切换；收起后仅保留右下角展开钮、不遮挡画面）。
- CI/CD 固定 APK 签名：三个 workflow 统一从 GitHub Secrets（`AI5_KEYSTORE_BASE64/AI5_STORE_PASS/AI5_KEY_ALIAS/AI5_KEY_PASS`）解码固定 keystore 并签名（当前为开发调试密钥，证书 SHA-256 `80:26:FE:47:...:CE:9A:B7`，与本地真机验收 APK 同签名，可覆盖安装）；`build-apk.py` 支持 `--keystore/--store-pass/--key-alias/--key-pass` 与 `AI5_KEYSTORE_FILE/AI5_STORE_PASS/AI5_KEY_ALIAS/AI5_KEY_PASS`（兼容 `ANDROID_KEYSTORE_*`）环境变量，并打印 `签名: source=... cert-sha256=...`；未配置 Secrets 时 `--dev` 回退 `build_root/dev-debug.keystore`。
- 宿主播放器弹窗改为 **MD3 深色风格**（`Ai5Activity` 复写 `messageboxCreateAndShow`，纯原生代码实现：28dp 圆角 surfaceContainerHigh 容器、24sp 标题 / 14sp 正文、右侧对齐 40dp 胶囊按钮，默认按钮填充 tonal `secondaryContainer`、其余 primary 文本按钮 + bounded ripple，最大宽 560dp；不引入 AndroidX/Material 依赖、未修改 SDL 模板文件）。
- 新增补丁 `0007-tyn-flush-main-frame-before-popup-menu-callbacks-on-.patch`：Android 叠加菜单关闭后、执行回调（如 Quit 的退出确认弹窗）前先重绘主画面，消除弹窗背后残留的菜单最后一帧。
- 应用名称改为 `Tyranor Next-AI5WIN`（`res/values/strings.xml` 的 `app_name`，应用与游戏窗口共用）。
- 应用图标：基于 elf 标志图生成 Android 图标——`mipmap-anydpi-v26` 自适应图标（蓝色渐变背景 `#010441→#011778→#0053FA` + 透明前景 `elf` Logo）与各密度 legacy `mipmap-*/ic_launcher.png`，`AndroidManifest.xml` 增加 `android:icon="@mipmap/ic_launcher"`。
- 真机（MAA-AN10 / Android 17）验收：YU-NO 完整流程（轻点/长按右键/Ctrl 按住快进/虚拟 Esc 返回/新游戏）；臭作主流程与姓名输入、SPACE 日程表叠加与滑动滚动、F1 状态栏叠加、MENU 上下文菜单全部通过，菜单「Restart」触发 `relaunchGame`（`:game` 进程 24477→24762 重新 `SDL_main`）与「Quit」原生确认框验证通过。
- 宿主 `Ai5Activity` 增加 `relaunchGame()`；应用主题 `AppTheme` 将窗口背景设为黑色，消除 16:10 画面两侧白边。

## v0.1.0

- 初始化包装仓库：锁定上游 `nunuhara/ai5-sdl2`（`5530d04`，tag `1.5.0`）与 submodule（`libai5` `9b490c3`、`nulib` `e007d00`）。
- 引入 Android 构建支持补丁系列（Meson Android `libmain.so` 目标 + 内嵌字体），由 `tools/ai5/export-patches.py` 导出。
- 新增 `tools/ai5/` 工具链：`source-lock.json` 校验、补丁应用/回滚、上游同步、依赖（SDL2/SDL2_ttf/SDL2_mixer/FreeType/libpng）NDK 交叉构建与宿主 APK 打包签名。
- 新增宿主层 `engine/ai5/host-apk/`：`Ai5LaunchActivity`（`com.tyranor.next.action.LAUNCH_AI5`）+ `Ai5Activity`（SDLActivity 子类，`:game` 进程，强制横屏）与 SDL2 Android 模板 Java 层。
- 已在 Pixel_10a（API 37 / arm64-v8a / 16KB 页）模拟器冒烟验收：`Ai5LaunchActivity` → `:game` 进程 → 加载 `libSDL2`/`libSDL2_ttf`/`libSDL2_mixer`/`libmain.so` → `SDL_main` 运行并弹出预期错误框（占位目录缺 `START.MES`）。
- 新增 CI：补丁/清单校验、上游同步 PR、Release 构建。
