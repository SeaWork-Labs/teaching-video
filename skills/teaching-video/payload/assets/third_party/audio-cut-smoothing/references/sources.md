# 参考来源与事实分级

本 Skill 的操作规则来自下列公开资料。分级原则：脚本硬约束只依据“官方事实”；经验数值明确标注为社区实践，不作为硬性合格线。

## 官方事实（厂商/项目官方文档）

1. FFmpeg Filters 手册 — acrossfade（n/ns/d/o/curve1/curve2，d 与 ns 的关系、overlap 默认、官方示例）、afade（曲线类型）、loudnorm（I/TP/LRA 取值范围、measured_* 两遍参数、linear 回退 dynamic 的条件、dynamic 上采样 192kHz）、xfade（offset/duration）、aresample、silencedetect/silenceremove、ebur128。
   https://ffmpeg.org/ffmpeg-filters.html
2. FFmpeg FAQ「How can I concatenate video files?」与 wiki Concatenate — concat filter（需重编码/滤镜）与 concat demuxer（同参数直拼）的边界。
   https://ffmpeg.org/faq.html ；https://trac.ffmpeg.org/wiki/Concatenate
3. FFmpeg Formats 手册 — concat demuxer 的格式要求与限制。
   https://ffmpeg.org/ffmpeg-formats.html
4. Audacity 官方手册 — Editing FAQ（click 成因、Ends to Zero Crossings、去 DC offset、短淡化/Repair）；Crossfade Clips（短 crossfade 修 glitch）；Crossfade Tracks（Constant Gain / Constant Power 1 / Constant Power 2 曲线适用场景）；Macros（批处理能力）。
   https://manual.audacityteam.org/man/faq_editing.html
   https://manual.audacityteam.org/man/crossfade_clips.html
   https://manual.audacityteam.org/man/crossfade_tracks.html
   https://manual.audacityteam.org/man/macros.html
5. Apple Developer — QuickTime 文件格式 / AAC encoding：AAC priming samples（至少 1024）与结尾 remainder/padding，解码需正确裁剪才能恢复 PCM 长度。
   https://developer.apple.com/documentation/quicktime-file-format/background_aac_encoding
6. Apple Podcasts — Audio requirements：约 -16 LKFS/LUFS（±1）、true peak ≤ -1 dBTP，处理发生在编码前。
   https://podcasters.apple.com/support/893-audio-requirements
7. FFmpeg trac ticket #7828 — AAC gapless：编解码往返后采样数变化（如 96000→96256）及 edit list/iTunSMPB 处理方式。佐证“不要把 AAC 当无缝中间格式”。
   https://trac.ffmpeg.org/ticket/7828

## 项目文档（本地工具能力边界）

8. auto-editor 官方文档 — 基于静音阈值的自动剪切、保留边距、命令行自动化；它解决“删静音”而非“接缝平滑”，不作为本流程必需组件。
   https://auto-editor.com/docs/actions
9. pydub 官方文档 — append/crossfade/fade 的脚本化能力（Python 备选，不是本 Skill 依赖）。
   https://pydub.com/
10. MoviePy 官方文档 — 拼接与淡入淡出（视频脚本备选，不是本 Skill 依赖）。
    https://zulko.github.io/moviepy/

## 社区经验（非官方标准，仅作参数起点）

11. AudioScene — 对话编辑切点与 crossfade 经验：修 click 1–3ms 微淡化；对话重叠 0.1–0.3s/0.3–0.8s、场景过渡 0.8–2s；切点优先落在 breath/pause、word boundary、zero-crossing。
    https://www.audioscene.org/article/how-to-use-crossfades-and-cut-points-to-maintain-natural-dialogue-flow/
12. YouTube/Spotify 等平台 -14 LUFS 一类数字为常见社区实践值，未取得平台同等级官方页面，未写入脚本默认值。

## 本地工具链

- 处理主链：系统 ffmpeg/ffprobe（脚本启动检查存在性与版本 ≥4.3）。
- 人工兜底：Audacity（跨平台 GUI，开源）；不随 Skill 分发，由执行者自行准备。
- 全部处理离线完成，不调用任何云 API，不上传媒体。
