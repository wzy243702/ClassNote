# 第三方软件与模型声明

ClassNote 自有 Python 代码与书本图标采用 MIT（见 LICENSE）。该许可不覆盖第三方软件、编解码库、微软运行库或模型权重。不得将整个安装包宣称为仅受 MIT 许可约束。

## 当前分发状态

**源码可按本项目 MIT 许可分发；本轮生成的二进制安装包仅供本机验收，尚未获准公开分发。**

现有 PyAV 16.1.0 Windows 环境捆绑了 FFmpeg 动态库及 x264、x265 等编码组件。实际 DLL 的 `avcodec_license()` 返回 LGPL version 3 or later，但构建参数同时出现 `--enable-libx264` / `--enable-libx265`。这些标签不足以证明下游具备商业例外或完整 GPL 分发材料。不能以 PyAV 源码的 BSD 许可证替代其二进制依赖的分发审查。

公开上传安装包前，必须取得适用的完整分发条款及精确对应源码/构建材料，或在独立打包环境中替换成许可证和对应源码均核对完成的兼容音频运行库，并重新做所有音频与推理验收。不得改变已部署用户的音频库来规避这一检查。

来源：[PyAV 上游分发讨论](https://github.com/PyAV-Org/PyAV/issues/2270)、[PyAV FFmpeg 构建项目](https://github.com/PyAV-Org/pyav-ffmpeg)、[FFmpeg 许可](https://ffmpeg.org/legal.html)。

## Python 依赖

完整版本与原许可证文件索引见 `packaging/dependency-licenses.json`、`docs/licenses/`。已从实际安装的分发包保留许可证原文、版权和第三方声明；缺失的源码许可证从对应官方标签补全。此索引是审查记录，不代表每种二进制组件已获分发许可。

| 组件 | 版本 | 源码声明与注意事项 |
|---|---|---|
| Python | 3.12.10 | PSF 与其随附第三方许可，见保留的 LICENSE.txt |
| Tcl/Tk | 8.6.15 | Tcl/Tk 许可；须保留版权和许可原文 |
| Faster-Whisper | 1.2.1 | MIT；随包 Silero VAD 权重保留上游声明 |
| CTranslate2 | 4.9.2 | MIT；OpenMP/CPU 运行库另行保留其许可，不能据 MIT 推断 NVIDIA 库许可 |
| PyAV | 16.1.0 | PyAV 源码 BSD-3-Clause；其 FFmpeg、x264、x265 和其他 DLL 分别受原许可约束，当前二进制分发审查未完成 |
| NumPy | 2.5.5 | BSD-3-Clause 等；保留打包分发包的完整 LICENSE 文件 |
| ONNX Runtime | 1.32.0 | MIT 及其 ThirdPartyNotices.txt |
| psutil | 7.2.2 | BSD-3-Clause |
| tokenizers | 0.23.3 | Apache-2.0 |
| 其他 Python 依赖 | 见版本索引 | Hugging Face Hub、HTTP 库、protobuf、flatbuffers、PyYAML、tqdm 等保留原声明 |

PyInstaller 是构建工具，使用 GPL-2.0-or-later 与 bootloader 分发例外；Inno Setup 是安装程序生成工具，按其原许可使用。二者均不是 ClassNote 自有代码的 MIT 许可来源。构建工具许可原文和微软 VC Runtime、Intel OpenMP、NVIDIA DLL 的精确分发范围须在最终二进制清单审查时单独核对。

## 模型

安装包与源码仓库不包含 Whisper 转写模型权重。安装包包含 Faster-Whisper 随附的 Silero VAD 分段资源，保留其 MIT 声明。用户自行从转写模型来源下载，并遵守相应模型卡及许可证。本机仅对已有的 `mobiuslabsgmbh/faster-whisper-large-v3-turbo` 做过实际推理测试；medium、small 的来源链接仅用于格式兼容导入，不代表本机已验证其推理或重授权其权重。

## 修改与重新链接

本项目不附加限制用户调试或替换 LGPL 组件的条款。构建采用目录模式，库保存在程序的 `_internal` 中，不把 FFmpeg 静态链接到 ClassNote 自有代码。即使允许替换动态库，也不免除随包保留许可、提供适用对应源码等其他分发义务。
