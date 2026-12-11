# 课记 ClassNote v1.0 · Windows x64 CPU 预发布版

本地 AI 课堂录音转写工具：在 Windows 上将已有中文录音整理为带时间标记的 Markdown，按课程和日期归档。**安装版包含 Python 和 CPU 依赖，不需要自行安装 Python。**

## 下载

**[下载 Windows 安装包](https://github.com/wzy243702/ClassNote/releases/download/v1.0/ClassNote-1.0-windows-x64-setup.exe)**（54,841,293 字节，约 52.3 MiB）

| 附件 | 用途 |
|---|---|
| `ClassNote-1.0-windows-x64-setup.exe` | 普通用户下载并安装 |
| `ClassNote-1.0-source.zip` | 与已发布 v1.0 对应的项目源码；不是安装程序 |
| `ClassNote-1.0-third-party-sources.zip` | FFmpeg 精确对应源码、签名、构建说明和第三方许可 |
| `SHA256SUMS.txt` | 三个附件的 SHA256 校验值 |

安装包 SHA256：

```text
639ae9137a8bca95933d64ca079aa08c8e09d9fc05ad564380c52ea4dcf6babe
```

可用 Windows PowerShell 的 `Get-FileHash -Algorithm SHA256 <安装包路径>` 核对；普通用户使用软件不需要命令行。此次仅完善发布说明，四个已有附件、Tag 与发布历史保持不变。

## 适用系统与空间

Windows 10/11 **64 位 x64**，简体中文界面，默认 CPU INT8。软件文件约 214.4 MiB；转写模型及录音另计。已有 large-v3-turbo 模型约 1.51 GiB，性能和内存需求以本地短音频测试为准。

当前仍为预发布版：本机实际验收通过，独立干净 Windows 未验证；请勿将其误读为已通过所有 Windows 硬件兼容测试。

## 安装与首次使用

1. 下载并运行 `.exe`，阅读许可，完成安装，可创建正式桌面快捷方式。
2. 打开“课记 ClassNote”，首次设置选择资料根目录；可使用文档目录下的 `ClassNoteData`，也可选择其他磁盘。
3. 自行下载完整 CTranslate2 模型，在“模型与设置” → “本地模型” → “导入本地目录…”登记。
4. 在“运行配置”检查硬件，先使用平衡模式与 CPU INT8，选择清晰中文短音频测试，再保存设置。
5. 新增或选择课程，浏览选择录音，核对日期、顺序和转写任务确认，完成后查看课程“课堂转写”中的 `.md`。

## 模型导入

软件不自动下载或分发 Whisper 转写模型。请从模型维护者发布页获取完整目录：

- [large-v3-turbo](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo)：现有权重已完成 CPU INT8 实测。
- [medium](https://huggingface.co/Systran/faster-whisper-medium)、[small](https://huggingface.co/Systran/faster-whisper-small)：支持同格式文件检查，实际权重推理未验证。

目录至少含 `model.bin`、`config.json`、`tokenizer.json`、`preprocessor_config.json`、`vocabulary.json`，不能是网页、LFS 指针、`.pt` / `.safetensors` 或 `.en` 专用模型。导入后仍需性能测试。可在不同磁盘登记多个目录、切换当前模型；移出列表保留文件，永久删除另有确认。模型与软件升级独立。

## v1.0 内容

- 复用原 Faster-Whisper 后端，保留单/多文件、日期及顺序确认、自动命名、课程归档和累计时间标记。
- SHA256 去重、禁止覆盖、检查点恢复、失败重试及缺失标记。
- 中文 GUI、后台进度、本地模型管理、硬件检测、三个预设、高级参数和短音频测试。
- 实现 Windows 文件拖放及手机 Shell/MTP 导入接口，实机手势和手机兼容仍待验收。
- FFmpeg 8.0.4 采用 LGPL 2.1+ 的可替换动态库，精确对应源码与安装包同页提供。

## 验证与已知限制

已实际通过：开发电脑 x64 安装、首次向导、CPU 模型加载与真实推理、AAC/M4A/MP3/WAV/FLAC 解码、单/多文件合并与归档、去重、断点/失败恢复、GUI 后台响应、卸载保留外部资料。

尚未验证：独立干净 Windows、跨版本升级、NVIDIA GPU 实机推理、medium/small 真实权重、多套真实模型、长课堂准确率与耐久性、原生鼠标拖放及手机实机。GPU 自动安装未实现；1.0 不含麦克风录制。

v1.0 的手动更新查询只看 GitHub 正式版本接口；当前只有预发布版本时可能提示“尚无公开版本”，可直接使用本发布页。更改资料位置需要重启，不会自动迁移旧数据。已有同名 Markdown 禁止覆盖。

维护检查另发现：本机高 DPI 缩放下，v1.0 的设置内容可能挤出底部“保存设置”按钮。此问题已在 [v1.0.1](https://github.com/wzy243702/ClassNote/releases/tag/v1.0.1) 修复并加入可见性回归检查。需要修复的用户请安装新版本；本页 v1.0 安装包保留原样。

## 资料、隐私与许可

`CourseAudio` 与各课程文件夹同级，分别存储原始录音、系统数据和课程资料。模型和资料应放在程序目录外；卸载不会主动删除外部模型、课堂资料或用户配置。

不上传录音、文本和课程资料，无账号、统计、遥测或云端语音 API。仅主动打开模型来源、检查更新等操作联网，不后台下载或安装更新。

自有代码采用 MIT；第三方组件和模型保留原许可，见 [第三方声明](https://github.com/wzy243702/ClassNote/blob/main/THIRD_PARTY_NOTICES.md)。[中文教程与真实截图](https://github.com/wzy243702/ClassNote#readme) · [验收状态](https://github.com/wzy243702/ClassNote/blob/main/docs/验收状态.md)
