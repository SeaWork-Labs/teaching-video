# 本地 ASR 与可选字幕

ASR仅在用户开启句级字幕时使用，识别实际底片并生成字幕时间轴。若宿主有可靠词级 ASR，可直接使用真实输出，不强制安装本地模型。

本地方案：Python 3.11 独立环境、faster-whisper、已缓存模型、ffmpeg。assets/third_party/setup_stt.sh 是首次安装入口，执行前检查环境和网络；生产识别使用已下载模型离线执行。

```bash
assets/third_party/stt-main/venv/bin/python scripts/local_stt.py /绝对路径/unit.mp4 --language auto --model medium --out-dir /绝对路径/asr
```

输出 words.json 内 words 数组包含 word/start/end，用于字幕定位；保留模型、语言、来源媒体哈希等原始记录。数字、单字不能过滤。识别结果不用于视频质量判断或重生成。

句级字幕开启时，在拼接后的 base.mp4 上重新识别、校验时间、翻译为双语 captions，再通过 pipeline assemble 烧录。translate.py 提供后端接口，未配置后端就明确报错；不能把它称为内置离线翻译模型。

SeConv/verify_subtitles.py 可辅助检查重叠和行长，不能替代实际字幕查看。第三方工具保持原许可证，不将其界面程序/安装脚本当作必需在线服务。
