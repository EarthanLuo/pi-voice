# pi-voice

在 Windows 版 Pi 终端里用普通话听写。扩展把文字插到当前光标处，不覆盖已有草稿，不操作系统剪贴板，也不替你发送。

## 使用

1. 在 Pi 空闲时运行 `/reload`。
2. 按 **F8**，等输入框上方出现「录音中」再说话。音量条会随声音变化。
3. 再按 **F8** 结束。首次转写需要加载模型。按 **Esc** 可以取消本次录音或识别。
4. 检查草稿里的否定词、数字和专有名词。确认后自行发送。

笔记本可能需要 **Fn + F8**。终端拦截功能键时，可以在空输入框里输入 `/voice` 开始，再输入 `/voice` 结束。有草稿时用 F8。单次最长 120 秒。长录音按停顿和低音量位置分段。语音进程空闲 120 秒后退出。

## 术语

把 `voice.example.json` 复制到 Pi 用户配置目录下的 `voice.json`，默认位置是 `~/.pi/agent/voice.json`。已有该文件时直接编辑，下次听写生效。

- `hotwords` 是常用词列表。设置后替代内置列表。
- `projects` 按 Pi 当前工作目录的末级目录名匹配，忽略大小写。
- 识别器优先使用项目术语，再用草稿末尾附近最多 5 个英文标识符和常用词。模型提示空间有限，重要的词放在列表前面。
- 术语提示不会强制替换。词表包含 `Pi` 或 `GitHub` 时，`backend/terms.py` 还会在明确的软件操作语境中修正少量常见误听，例如「给派安装一个扩展」。不会把每个「派」都替换成 `Pi`。没有第二个语言模型改写全文。

## 安装

需要 Windows x64、Pi、Node.js 22.19 或更高版本、uv 和系统自带的 PowerShell、curl、tar。在包目录执行：

```powershell
npm run setup
pi install .
```

安装脚本创建独立的 Python 3.12 环境，下载 [sherpa-onnx 的 Qwen3-ASR 0.6B INT8 模型](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25.tar.bz2)，校验 SHA-256 后解压到 `models/`。下载中断可重跑。完整压缩包和解压后的文件均保留在本机，不进入 Git。已配置本地包时不用重复 `pi install`。

只有安装依赖和模型需要联网。扩展用标准输入输出连接本地 Python 进程，启动听写后才访问 Windows 默认麦克风。音频只在内存中处理，不读取历史消息，不调用云端模型。发送草稿后，文字按 Pi 当前会话设置处理。

## 检查

- `npm test` 运行状态机、词表、录音设备替身和分段测试，不访问麦克风。
- `npm run verify` 使用 Windows 本地中文合成语音和真实识别模型，检查否定词与术语。人工合成的测试音频保存在 `outputs/`。
- 合成测试通过后，运行 `pi --offline --no-session -ne -e ./test/replay.ts`。确认出现 `REPLAY_READY`。输入 `AB`，按左方向键，把光标移到中间。按 F8，等计时到 `0:06` 再按 F8。按 F9 查看草稿。文字应在 A 和 B 之间。再次按 F8，然后按 Esc 和 F9，草稿应保持不变。这个测试入口用合成音频代替麦克风。

若没有 `/voice`，运行 `pi list` 检查本地包并重启 Pi。若录音失败，检查 Windows 的默认输入设备和「允许桌面应用访问麦克风」。若模型缺失，在包目录重跑 `npm run setup`。
