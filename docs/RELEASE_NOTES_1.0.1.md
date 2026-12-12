# 课记 ClassNote v1.0.1 正式版 · Windows x64

**[下载 Windows 安装包（44.4 MiB）](https://github.com/wzy243702/ClassNote/releases/download/v1.0.1%2B20261212/ClassNote-1.0.1-windows-x64-setup.exe)**

适用于 Windows 10/11 64 位。音频和文稿留在本机。安装包自带 Python 和 CPU 运行环境，首次使用需另行[导入转写模型](https://github.com/wzy243702/ClassNote#模型如何获取)。

## 这次更新

- **直接导入 MP4**，自动读取第一条音轨，省去手动转格式的步骤。
- **日期可以跳过**。程序自动采用识别到的日期。其余录音可手填日期，跳过后每份录音会获得独立的十位随机编号。
- **多天的录音可以一起转写**。同一天的录音合并，读取和校验时显示进度。整批完成后统一显示结果，只打开一次文件夹。
- **文稿统一输出简体中文**。模型把握较低的段落会保留完整文字，在段末加上【待核对】，并标明起止时间，方便只复听这一段。
- **保留断点和去重记录**。恢复旧任务时，程序会尝试补识别旧检查点中仅剩占位符的片段。已经生成的文稿不会被自动改写。

## 安装与升级

已安装 1.0 或 12 月 11 日的 1.0.1 时，请先正常退出，再运行上方安装包，选择原安装位置。外部课程、模型和设置可继续使用。软件中仍显示 1.0.1，本次发布标签为 `v1.0.1+20261212`。

首次使用时，在“模型与设置”中导入完整的 Faster-Whisper / CTranslate2 模型目录。建议先用 CPU INT8 测试一段中文录音。模型推荐仅从已导入的模型中选择。

本机已通过 CPU 转写、批量处理和断点恢复测试。NVIDIA GPU 需要另配兼容的驱动、cuBLAS 12 和 cuDNN 9，尚未完成 GPU 实机验证。详见[测试范围](https://github.com/wzy243702/ClassNote/blob/v1.0.1%2B20261212/docs/验收状态.md)。

## 文件校验

安装包共 46,510,929 字节，SHA256 为

```text
d843528a1d1f199883b03942dba22e5fe538d590a4324110563a028cc81f202d
```

安装只需下载 `.exe`。附件另含项目源码、FFmpeg 对应源码和构建说明，以及 `SHA256SUMS.txt`。自有代码采用 MIT 许可，第三方组件遵循各自许可。

[中文使用说明](https://github.com/wzy243702/ClassNote#readme) · [第三方声明](https://github.com/wzy243702/ClassNote/blob/v1.0.1%2B20261212/THIRD_PARTY_NOTICES.md) · [反馈问题](https://github.com/wzy243702/ClassNote/issues)
