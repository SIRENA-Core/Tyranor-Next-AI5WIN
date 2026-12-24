# 第三方声明与开源许可（Third-Party Notices）

`Tyranor-Next-AI5WIN` 是专为 `Tyranor-Next` 提供 AI5WIN（`ai5-sdl2`）外置宿主 APK 的包装与适配仓库，自有代码与补丁以 **GPL-2.0-or-later** 分发（许可证全文见根目录 [LICENSE](LICENSE)），与上游一致且与 `Tyranor-Next` 的 GPL-3.0-or-later 相容。

## 1. 上游核心引擎

- 项目：`nunuhara/ai5-sdl2`
- 仓库：https://github.com/nunuhara/ai5-sdl2
- 协议：`GPL-2.0-or-later`
- 锁定方式：本仓库不直接拷贝上游源码，而是通过 [engine/ai5/source-lock.json](engine/ai5/source-lock.json) 锁定上游 commit 及其 submodule（`nunuhara/libai5`、`nunuhara/nulib`）与全部补丁的 SHA-256；Android 构建支持以 [engine/ai5/patches/](engine/ai5/patches/README.md) 的 `git format-patch` 补丁系列形式维护。

## 2. 第三方组件与许可证分发

编译生成的 Android APK 包含上游 `ai5-sdl2`、补丁引入的 Android 构建配置、宿主层（`engine/ai5/host-apk`）及以下第三方组件（版本固化于 `source-lock.json` 的 `deps` 段，由 `tools/ai5/build-deps.py` 从源码交叉构建）：

1. **SDL2 2.32.10** — zlib License
2. **SDL2_ttf 2.24.0** — zlib License
3. **SDL2_mixer 2.8.2**（vendored `dr_libs` / `minimp3` / `stb_vorbis` 解码器）— zlib License
4. **FreeType 2.14.3** — FreeType License (FTL) / GPL-2.0-or-later 双许可（分发采用 FTL）
5. **libpng 1.6.59** — libpng License（依赖 Android NDK 系统 zlib）
6. **SDL2 Android 模板 Java 源（`org.libsdl.app`）** — zlib License，位于 `engine/ai5/host-apk/src/main/java/org/libsdl/app/`
7. **随上游内嵌字体**：DotGothic16、Kosugi（SIL OFL 1.1）、Noto Sans JP（SIL OFL 1.1）、Wine Tahoma（LGPL-2.1-or-later），原许可证文本随上游 `fonts/` 目录分发

可选的 FFmpeg 电影解码不在当前 Android 构建中启用（上游已将 `doukyuusei` 电影路径隔离在 `HAVE_FFMPEG` 之后）。

## 3. 对应源码与复现构建

1. 本仓库 [engine/ai5/source-lock.json](engine/ai5/source-lock.json) 记录锁定的上游 commit、submodule commit、依赖版本/tarball SHA-256 与每个补丁的 SHA-256 校验值；
2. [engine/ai5/patches/](engine/ai5/patches/) 保存全部 Android 适配补丁；
3. [engine/ai5/host-apk/](engine/ai5/host-apk/) 保存 `Tyranor-Next` 宿主入口与清单契约；
4. 按根目录 [README.md](README.md) 中的构建命令即可完整复现对应产物。
