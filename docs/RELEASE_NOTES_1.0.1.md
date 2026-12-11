# 课记 ClassNote v1.0.1 · Windows x64 CPU 预发布版

将中文课堂录音在本机转写为带时间标记的 Markdown，按课程和日期归档。安装版包含 Python 和 CPU 运行依赖，无需另行安装 Python。**软件不录制麦克风；请导入已有录音。**

## 下载

**[下载 Windows x64 安装包](https://github.com/wzy243702/ClassNote/releases/download/v1.0.1/ClassNote-1.0.1-windows-x64-setup.exe)**（46,499,771 字节，约 44.3 MiB）

| 附件 | 用途 |
|---|---|
| `ClassNote-1.0.1-windows-x64-setup.exe` | 普通用户下载安装 |
| `ClassNote-1.0.1-source.zip` | 与本次发布 Tag 对应的项目源码 |
| `ClassNote-1.0.1-third-party-sources.zip` | FFmpeg 对应源码、签名、构建与替换说明、第三方许可；组件版本未变，内容与 v1.0 对应附件一致 |
| `SHA256SUMS.txt` | 上述三个附件的 SHA256 |

安装包 SHA256：

```text
5cf4717983a74fa454ff7f5a529541676994b74475f0de3daf9af0c03d2456c5
```

如需核对，可在 PowerShell 使用 `Get-FileHash -Algorithm SHA256 <安装包路径>`。日常使用软件不需要命令行。

## 系统和空间

Windows 10/11 **64 位 x64**，简体中文，默认 CPU INT8。程序文件约 173.1 MiB；模型、录音及转写资料另计。已有 large-v3-turbo 模型约 1.51 GiB，实际速度和内存需求应通过本地短音频测试确认。

本次仍按 **CPU 预发布版** 发布：已完成本机验证，独立干净 Windows、真实 GPU 和长课堂等范围尚未验证。

## 安装、升级与首次使用

1. 下载上方 `.exe`，运行安装向导，可创建“课记 ClassNote”桌面快捷方式。
2. 从 v1.0 升级时，先正常关闭软件，再安装到原位置；保留原资料和模型目录，不必重新下载模型。旧版附件和历史继续保留。
3. 首次启动选择资料根目录，建议文档目录下的 `ClassNoteData`，也可选择其他磁盘。
4. 打开“模型与设置” → “本地模型” → “导入本地目录…”，选择自行下载的完整模型文件夹。
5. 在“运行配置”查看硬件，先选平衡模式和 CPU INT8，使用清晰中文短音频测试，再保存设置。
6. 新增或选择课程，浏览选择录音，核对日期、顺序和任务确认，开始转写。
7. 完成后打开课程文件夹，在“课堂转写”中查看 `.md`。

修改资料根目录后重启生效；软件不会自动迁移旧资料。卸载移除程序和快捷方式，保留外部资料、模型及用户配置；请勿将个人资料手工放入程序安装目录。

## 模型获取与导入

安装包不含 Whisper 转写模型，不自动下载模型。用户自行从维护者发布页获取 **Faster-Whisper / CTranslate2 格式**的完整目录：

- [large-v3-turbo](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo)：已有权重通过 CPU INT8 实际推理。
- [medium](https://huggingface.co/Systran/faster-whisper-medium)、[small](https://huggingface.co/Systran/faster-whisper-small)：支持同格式目录检查，实际权重推理尚未验证。

目录至少包含 `model.bin`、`config.json`、`tokenizer.json`、`preprocessor_config.json`、`vocabulary.json`。不要导入网页、Git LFS 指针、`.pt` / `.safetensors` 或 `.en` 英语专用模型。导入检查通过后仍须运行短音频测试。

模型可以放在用户指定的不同磁盘，登记多目录并切换；移出列表保留文件，永久删除另有确认。模型与软件升级相互独立。

## 本次更新

- 修复高 DPI 缩放下设置窗口底部“保存设置”按钮被内容区挤出的问题，检查本地模型、硬件和资料页按钮可见性。
- 修复 GUI 对后端 Windows 接口导入的隐式依赖，统一版本号、仓库链接和对话框图标。
- 删除闲置 CLI 和函数，复用原子配置写入；保留原有转写、命名、归档、去重、断点和失败恢复规则。
- 移除重复 OpenBLAS 和未被 Python 推理使用的独立 ONNX C API DLL，保留必要 Python 扩展及全部核心依赖。安装包约从 52.3 MiB 降至 44.3 MiB。
- 完善中文 README、真实运行截图、安装及模型教程、第三方声明和发布材料。

## 实际验证与已知限制

已实际通过：GUI 与首次向导、设置页保存按钮可见性、模型登记/切换逻辑、硬件检测与推荐、已有 large-v3-turbo 的 CPU INT8/VAD、单/多文件、累计时间戳、命名归档、SHA256 去重、禁止覆盖、检查点与失败恢复、后台转写时 GUI 响应。

本机使用独立测试 AppId 完成 1.0 安装 → 1.0.1 升级 → 启动 → 卸载；外部配置、文本及模型标记摘要不变，现有正式安装和桌面入口未改变。该结果**不等同于独立干净 Windows 验证**。

仍未验证：无预装 Python 的独立干净 Windows、NVIDIA GPU 实机、medium/small 与多套真实权重、长课堂准确率和耐久性、原生鼠标拖放及手机 MTP 实机。GPU 自动组件安装未实现；GPU 初始化失败时的 CPU 回退仅完成注入测试。

手动检查更新只查询 GitHub 正式版本；当前只有预发布版本时会提示尚无正式版本，请直接使用本页下载。已有同名 Markdown 禁止覆盖。

## 隐私与许可证

录音、转写和课程资料在本机处理，不上传、不收集统计、无遥测、无账号、无云端语音 API。只有用户主动打开模型来源、检查更新等操作联网，不后台下载或安装更新。

自有代码采用 MIT；第三方组件及模型适用各自许可。FFmpeg 使用可替换的 LGPL 2.1+ 动态库，本页附精确对应源码及构建材料。完整原文随安装包和源码保留。

[中文教程与真实截图](https://github.com/wzy243702/ClassNote#readme) · [第三方声明](https://github.com/wzy243702/ClassNote/blob/v1.0.1/THIRD_PARTY_NOTICES.md) · [验收状态](https://github.com/wzy243702/ClassNote/blob/v1.0.1/docs/验收状态.md)
