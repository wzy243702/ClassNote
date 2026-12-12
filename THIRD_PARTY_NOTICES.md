# 第三方软件与模型声明

ClassNote 自有代码和书本图标采用 MIT（LICENSE）。第三方软件、运行库及模型适用各自许可，不能把整个安装包视为仅受 MIT 约束。完整原文、版权和免责声明见安装版 `_internal/licenses/`，源码仓库对应 `docs/licenses/`。

## FFmpeg 与重新链接

安装版使用官方未修改源码构建的 FFmpeg 8.0.4。实际 `avcodec_license()` 为 **LGPL version 2.1 or later**。采用动态 DLL；不启用 GPL、nonfree、网络或外部编码库，不含 x264/x265，保留原业务 WAV、M4A/AAC、MP3、FLAC 解码与重采样能力。

对应源码与安装包在同一 [GitHub Release](https://github.com/wzy243702/ClassNote/releases/tag/v1.0.1%2B20261212) 提供，附件 `ClassNote-1.0.1-third-party-sources.zip` 包含官方源包、分离签名、公钥、构建参数和替换说明。1.0.1 的 FFmpeg 与第三方组件版本未变，该附件内容与 v1.0 对应附件一致。源包 SHA256 为 `4ac09a40b68b0d5328c195b264ed92021d821bfc26dfba80c3be25c47aec2e3a`。来源见 [FFmpeg 下载](https://ffmpeg.org/download.html)和[许可说明](https://ffmpeg.org/legal.html)。

用户可修改、重建并替换 `_internal/classnote_ffmpeg/` 下 ABI 兼容的动态库；本项目不禁止为调试 LGPL 修改所需的逆向工程。没有库签名锁定。PyAV 构建副本调整了 DLL 导入名称及搜索路径，仍适用 BSD-3-Clause；修改记录见 `runtime-manifest.json`。详细步骤见 `docs/第三方构建与替换.md`。

开发电脑原有虚拟环境保持原样。其 PyAV wheel 中带 x264/x265 的 FFmpeg DLL 不进入安装包。

## 组件与许可

| 组件 | 版本 | 处理 |
|---|---|---|
| Python / Tcl/Tk | 3.12.10 / 8.6.15 | 保留 PSF、Tcl/Tk 及随附第三方条款 |
| Faster-Whisper / Silero VAD | 1.2.1 / 随附分段资源 | MIT，保留版权；VAD 是必要运行资源 |
| CTranslate2 | 4.9.2 | MIT；推理扩展保持未修改，原生依赖另行保留条款 |
| Intel OpenMP / oneMKL | 2025.3 | Intel Simplified Software License October 2022；保留 OpenMP、oneMKL 及所引用 oneTBB 的完整第三方声明 |
| oneDNN | 3.1.1 | Apache-2.0 及 THIRD-PARTY-PROGRAMS |
| CT2 内嵌代码 | v4.9.2 子模块版本 | cpu_features、ruy、spdlog/fmt、线程池、SIMD、CUTLASS/CCCL 等保留原版权及 MIT/BSD/Apache 条款 |
| PyAV / FFmpeg | 16.1.0 / 8.0.4 | BSD-3-Clause / LGPL-2.1-or-later；动态链接，提供对应源码 |
| MinGW-w64 / GCC 运行支持 | w64devkit 2.12.0 / GCC 16.2.0 | MinGW-w64 声明、GPL-3.0 及 GCC Runtime Library Exception 3.1；使用未修改的 GCC 完成符合例外的编译 |
| NumPy / OpenBLAS 等 | 2.5.5 随附版本 | 保留 wheel 的完整 LICENSE；构建副本仅调整 Microsoft CRT 导入名称 |
| ONNX Runtime | 1.32.0 | MIT 与完整 ThirdPartyNotices.txt |
| tokenizers | 0.23.3 | Apache-2.0；按官方 Python sdist 锁文件核验 151 个 crate 的 SHA256 并保留声明，清单包含可选及其他平台依赖 |
| Microsoft VC++ CRT | 14.44.35211.0 x64 | 官方直接获取并核验签名，原名称、内容不修改；适用 Microsoft 原许可及 Community 2022 Distributable Code 条款 |
| psutil | 7.2.2 | BSD-3-Clause |
| 其他 Python 包 | 见 packaging/dependency-licenses.json | 保留原许可；依赖中存在 HTTP/Hub 库不表示自动联网或上传资料 |

Intel OpenMP DLL 与官方 `intelopenmp.redist.win 2025.3.0.640` 的 x64 DLL 内容一致。Intel 专有组件未修改、不改为 MIT，保留其反编译/修改限制；其第三方开源部分继续按对应开源许可处理。

Microsoft 运行库从官方 VC++ 2015–2022 Redistributable 提取。NumPy 构建副本引用标准 `msvcp140.dll`，不再分发 wheel 内哈希命名的 Microsoft DLL。发布者须持有有效的适用 Visual Studio 授权并遵守分发条件；安装许可要求下游遵守适用于 Microsoft 组件的保护条款。这些条件不重新限制 ClassNote MIT 源码或 LGPL 组件。

CPU 包不分发 CUDA、cuBLAS、cuDNN DLL，不安装驱动。CT2 原扩展保留可选 CUDA 支持及相应开源头文件声明；已有 GPU 环境由用户自行配置、验证，GPU 实机验收未通过。

## 构建工具与模型

PyInstaller 6.22.3 bootloader 使用 GPL 与特殊分发例外，保留 COPYING。Inno Setup 6.7.4 按原许可生成安装程序，保留 LICENSE。编译器、虚拟机、操作系统镜像不进入软件。

安装包、Git 仓库、公开第三方源码附件不包含 Whisper 转写模型权重、用户录音或课堂文本。用户自行获取并遵守模型卡与许可。已有 large-v3-turbo 完成实际 CPU 验证；medium/small 仅支持格式导入，真实推理未验证。

本说明记录实际构建处理，不额外授权第三方商标、专利或模型。各组件原条款优先适用。
