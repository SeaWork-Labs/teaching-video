# FFmpeg 命令参考（官方文档核实版）

本文件供需要手工执行或排查时读取。常规处理直接用 `scripts/smooth_audio_join.py`；下列命令解释其底层滤镜与边界，参数以 FFmpeg 4.3+ 官方滤镜手册为准。

## 1. 探测

```bash
# 完整流信息（脚本据此判定编码、采样率、声道、时长、起点）
ffprobe -v error -show_streams -show_format -of json input.mp4

# 只取时长
ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 input.wav
```

注意：ffprobe 不直接测 LUFS。响度用 loudnorm 首遍（JSON）或 ebur128 滤镜，不要把响度测量能力误归给 ffprobe。

## 2. 抽取统一规格 PCM（一切处理的前提）

```bash
ffmpeg -y -i input.mp4 -map 0:a:0 -vn -ac 2 -ar 48000 -c:a pcm_s16le clip.wav
```

- 48kHz 是视频交付的通用采样率；脚本内部用 pcm_f32le 处理、交付可转 pcm_s24le。
- 声道布局必须显式决定（`-ac 1` 或 `-ac 2`）；单/双声道混接不指定布局是常见翻车点。
- 有损编码（AAC/MP3/Opus）只能作为输入端；中间处理一律 PCM，最终只编码一次 AAC。

## 3. loudnorm 响度归一（EBU R128，两遍法）

第一遍只测量：

```bash
ffmpeg -hide_banner -nostats -i clip.wav -map 0:a:0 \
  -af loudnorm=I=-16:TP=-1:LRA=11:print_format=json -f null -
```

从输出 JSON 读取 `input_i / input_tp / input_lra / input_thresh / target_offset`，第二遍带入：

```bash
ffmpeg -y -i clip.wav -af \
 "loudnorm=I=-16:TP=-1:LRA=11:measured_I=<input_i>:measured_TP=<input_tp>:\
measured_LRA=<input_lra>:measured_thresh=<input_thresh>:offset=<target_offset>:\
linear=true:print_format=json" -ar 48000 -c:a pcm_s16le norm.wav
```

官方要点：

- `I` 范围 -70~-5 LUFS；`TP` 范围 -9~0 dBTP；`LRA` 范围 1~50。
- `linear=true`（默认）为线性缩放；当目标 LRA 低于源 LRA，或线性增益会导致真峰值超目标 TP 时，会**自动回退到 dynamic 模式**，并在输出 JSON 的 `normalization_type` 中体现。脚本默认拒绝未确认的动态回退。
- dynamic 模式内部会上采样到 192kHz 检测真峰值，交付采样率需显式 `-ar` 或 aresample。

## 4. 接缝微淡化（保时长硬拼）

```bash
# Ta=第一段时长(秒)，f=淡化时长(秒，口播修click取0.003~0.02)
ffmpeg -i a.wav -i b.wav -filter_complex \
 "[0:a]afade=t=out:st=(Ta-f):d=f:curve=tri[a0];\
  [1:a]afade=t=in:st=0:d=f:curve=tri[a1];\
  [a0][a1]concat=n=2:v=0:a=1[out]" \
 -map "[out]" joined.wav
```

- afade 曲线类型（tri/qsin/sin/exp 等）由 afade 滤镜定义，acrossfade 复用同一组曲线名。
- 微淡化不重叠、不缩短时长；第二段起点不变，不引入音画偏移。
- 若接缝在非零交叉点，淡化也能消除波形突变；更理想的做法是先把切点移到停顿处。

## 5. 交叉淡化（重叠，缩短 d 秒）

官方示例形态：

```bash
ffmpeg -i first.flac -i second.flac \
  -filter_complex "acrossfade=d=10:c1=exp:c2=exp" output.flac
```

本场景口播短重叠（d 用秒，或用 ns 给采样数）：

```bash
ffmpeg -i a.wav -i b.wav -filter_complex \
 "acrossfade=d=0.2:c1=qsin:c2=qsin" joined.wav
```

官方要点：

- `d`/`ns`：淡化时长，二选一；默认 ns=44100 个采样。
- `overlap(o)` 默认开启：第一段尾部与第二段头部重叠混合，输出时长 = T1+T2−d。
- `c1/c2`：两端淡化曲线；音乐/持续声音可试 qsin（近似等功率），语音短淡化用 tri 即可。
- 时长缩短必须同步处理画面与字幕——这是脚本把该模式拆成独立 WAV 产物并强制确认的原因。

## 6. 画面叠化必须与音频同参数（仅在确实要画面叠化时）

```bash
# offset = 第一段视频时长 - d；视频xfade与音频acrossfade的d必须相同
ffmpeg -i a.mp4 -i b.mp4 -filter_complex \
 "[0:v]format=yuv420p[v0];[1:v]format=yuv420p[v1];\
  [v0][v1]xfade=transition=fade:offset=(T1-d):duration=d[v];\
  [0:a][1:a]acrossfade=d=0.2:c1=tri:c2=tri[a]" \
 -map "[v]" -map "[a]" out.mp4
```

默认交付路径不做画面叠化（教学画面硬切更稳），而是保持原画面、只换音轨（见第 8 节）。

## 7. concat 的两条官方路径与选择

FFmpeg 官方 FAQ / wiki：

- **concat filter**：需要重编码或加任何滤镜（loudnorm、acrossfade、aresample 等）时使用。本流程的处理环节走这一类思路（在 PCM 域）。
- **concat demuxer + `-c copy`**：仅当所有分段编码参数完全一致、且不做任何处理时直接拼容器。AAC 直拼会把每段的 encoder delay/padding 一起拼进去，可能出现接缝缝隙或时长偏差，不作为本流程的接缝处理手段。

结论：接缝修复阶段永远“先 PCM、再处理、最后编码一次”，不要在 AAC 上反复剪拼。

## 8. 只换音轨、画面零重编码（默认交付路径）

```bash
# master=已按硬切顺序拼接的成片；joined.wav=脚本输出的等时长PCM音轨
ffmpeg -y -i master.mp4 -i joined.wav \
 -map 0 -map -0:a -map 1:a:0 -map_metadata 0 -map_chapters 0 \
 -c copy -c:a aac -b:a 192k -movflags +faststart final.mp4
```

- 视频/字幕流 `-c copy` 原样保留，只有音频按交付编码一次 AAC。
- 执行前必须确认 WAV 与画面等时长、内容对应；禁止用 `-shortest` 掩盖长度不一致（长度问题应在 PCM 阶段暴露）。
- AAC 交付后用 ffprobe 复核时长，并复听接缝与尾部。

## 9. 静音找点与清理（辅助）

```bash
# 检测静音区间（用于判断切点两侧有没有停顿余量）
ffmpeg -i clip.wav -af silencedetect=noise=-35dB:d=0.3 -f null -
# 删除首尾静音（谨慎：会改变时长，删除后必须重新对齐）
ffmpeg -i clip.wav -af "silenceremove=start_periods=1:start_silence=0.1:start_threshold=-35dB" out.wav
```

## 10. 常见坑

- 反复 AAC 编码：每编一次都会产生 priming/padding，中间环节不要落到 AAC。
- acrossfade 缩短时长后直接回封装硬切画面 → 音画错位；脚本通过“overlap 只出 WAV + 显式确认”规避。
- crossfade 曲线对语音用了过长 d → 吞辅音、产生双人声重叠感。
- 只看积分响度不看真峰值 → 归一后削波；脚本对 TP>0 中止、对超目标 TP 警告。
- Windows PowerShell 下滤镜参数含逗号/冒号时整体用双引号包裹；路径不用相对 `..\` 猜测，传绝对路径。
