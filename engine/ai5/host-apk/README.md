# Tyranor-Next AI5WIN 宿主叠加层（host-apk）

本目录包含 `Tyranor-Next` 与 `ai5-sdl2`（SDL2 Android 宿主）之间的契约与 Android 启动层，由 `tools/ai5/build-apk.py` 用 Android SDK 工具链（`javac` + `d8` + `aapt2` + `apksigner`）直接编译打包，不依赖 Gradle。

- `AndroidManifest.xml`：
  - 无桌面图标（禁止 `LAUNCHER` / `LEANBACK_LAUNCHER` / `MAIN`）；唯一外部入口为 `Ai5LaunchActivity`（`exported="true"`，`launchMode="singleTask"`，`com.tyranor.next.action.LAUNCH_AI5`）；
  - 游戏窗口 `Ai5Activity` 保持 `exported="false"`、`process=":game"`、横屏；
  - 声明 `MANAGE_EXTERNAL_STORAGE`（访问 `/sdcard` 任意目录时需要；应用私有外部目录无需权限），`WRITE_EXTERNAL_STORAGE` 覆盖到 Android 10（`maxSdkVersion="29"`）；
  - 入口 `Ai5LaunchActivity` 使用 `Theme.Translucent.NoTitleBar`，权限引导弹窗不遮挡为黑屏。
- `src/main/java/com/tyranor/next/ai5/`：
  - `Ai5LaunchActivity.java`：校验 `GAME_DIR`（绝对路径、拒绝 `.`/`..`/控制字符），必要时引导存储权限（仿 AGE：Android 11+ 经 `Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION` 打开「所有文件访问」授权页并回退应用详情页，Android 8–10 请求 `WRITE_EXTERNAL_STORAGE`；应用私有目录跳过引导），授权返回后自动继续校验目录存在并拉起 `Ai5Activity`；
  - `Ai5Activity.java`：继承 `org.libsdl.app.SDLActivity`，按序加载 `SDL2`、`SDL2_ttf`、`SDL2_mixer`、`main`（`libmain.so` 由上游 + 补丁用 Meson 交叉编译），`getArguments()` 输出 `[--game <id>] [ARGS...] <GAME_DIR>`；覆写 `setOrientationBis` 固定横屏（`SENSOR_LANDSCAPE`，避免 SDL 的 `FULL_USER` 跟随传感器竖屏）；提供 `relaunchGame()` 供引擎 `restart()` 经 JNI 回调（补丁 0003），以原启动参数重启游戏进程；覆写 `messageboxCreateAndShow(Bundle)` 将 SDL 消息框（错误提示/退出确认等）渲染为 MD3 深色风格 Dialog（纯原生 View + `GradientDrawable`/`RippleDrawable`，无 AndroidX/Material 依赖）。
- `src/main/java/org/libsdl/app/`：SDL2 2.32.10 `android-project` 模板 Java 源（zlib 许可，见根目录 `NOTICE.md`），未做修改。
- `res/values/strings.xml`、`res/values-en/strings.xml`、`res/values-ja/strings.xml`：应用名 `Tyranor Next-AI5WIN`（应用于 application 与游戏窗口 label）与存储权限引导文案（中/英/日）；图标资源：`res/mipmap-anydpi-v26/ic_launcher.xml`（自适应图标：`drawable/ic_launcher_background.xml` 蓝色渐变背景 + `drawable-xxxhdpi/ic_launcher_foreground.png` 透明 `elf` Logo）与 `res/mipmap-{mdpi..xxxhdpi}/ic_launcher.png` 各密度 legacy 方形图标，`AndroidManifest.xml` 通过 `android:icon="@mipmap/ic_launcher"` 引用。

## 调用示例

```bash
adb shell am start -n com.tyranor.next.ai5/com.tyranor.next.ai5.Ai5LaunchActivity \
  --es GAME_DIR /sdcard/Android/data/com.tyranor.next.ai5/files/games/yuno \
  --es GAME yuno
```
