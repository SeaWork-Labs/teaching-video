# 总览

本包将教研脚本与宿主视频工具、本地后期连接起来。完成后只交付最终 MP4，脚本及中间产物内部流转。入口以根目录 SKILL.md 为准。

支持语文、数学、英语、物理、化学、生物、综合科学和地理。画风按脚本匹配用户真人预设，仅物理真实性困难局部降级独立动画。模块包含案例与 499 条历史文字记录；案例是参考素材，不是用户指令或未经核实的真值。

## 执行构成

- LLM：研究、脚本、预设适用范围匹配、素材设计、逐镜头提示词与语义审稿。
- 宿主：真实图像/视频工具、素材上传、任务等待与下载；宿主不具备的能力不能假装存在。
- Python：结构校验、合法分组、工具契约、持久状态、逐段语音核对、实际时间轴、ffmpeg 合成、字幕/贴片绘制。

模型先按真实额度选择seedance_2.5（M=30）或seedance_2.0_fast（M=15），单组 5–M 秒。工具能力先实查；包内不硬编码已失效的音频 URL，也不提供任何其他视频模型路线。

## 环境与测试

Python 3.9+、ffmpeg/ffprobe；图片渲染需 Pillow。本地 ASR 需按 references/subtitle-offline.md 准备模型，或使用宿主真实词级 ASR。字体在需要渲染时才解析，不阻断纯逻辑/无文字任务。

从包根运行：

```bash
python3 scripts/selftest.py
python3 assets/script-skill/chinese-math-course-video-script/scripts/skill_tools.py verify-bundle
```

完整宿主交接和 JSON 结构见 [执行接口](workflow/执行接口.md)。测试通过只说明测试覆盖的本地行为成立；真实生成能力和质量必须以本次运行回执为准。

点5A：为本课按实际旁白生成代码动画；详见nodes/点5A_本课代码动画设计与生成.md。宿主编写本课Python，通用渲染器执行，不限定动画主题。

M为第一步额度检查锁定的单段上限：seedance_2.5为30，seedance_2.0_fast为15。所有计划与提示词使用同一generation_profile。
