# -*- coding: utf-8 -*-
"""工程级配置（无外部 API、无密钥）。

工具能力与时长口径：
  - 先查额度：seedance_2.5为5–30秒；不足时seedance_2.0_fast为5–15秒，生产使用generation_profile；
  - 不在生成中静默切换模型，能力不可用则报告阻断。
人声规则：旁白由audio_to_audio_plus参考包内样本独立生成，视频完成后按位置加入；
角色对白、独白与演唱由视频生成。视频提示词明确禁止生成旁白。
素材规则：九段式骨架强制遵守；**场景图保留**，参考图含人物/场景/道具，
  场景同时在九段式提示词第 5 段"场景完整描述"用文字写足。

字幕规则：
  - **默认无字幕**：SUBTITLES_ENABLED 默认 False；只有提示词/调用方明确要求
    "加字幕"时才开启（e2e 用 --subtitles，或环境变量 ENABLE_SUBTITLES=1）。
  - 开启时为中英双行：中文在上（Medium 48px）、英文在下（Regular 42px），
    近白文字 + 2px 深灰描边 + 极轻阴影，底部安全边距 84px、两排间距 10px。
  - 字体优先思源黑体（Source Han Sans SC），其次 Noto Sans SC/CJK，
    均缺失时回退系统自带黑体。
"""
import os

# 输出目录
ROOT = os.getenv("PIPELINE_ROOT", "/tmp/pipeline")
ASSET_DIR = os.path.join(ROOT, "assets")
VIDEO_DIR = os.path.join(ROOT, "videos")
AUDIO_DIR = os.path.join(ROOT, "audio")
SUB_DIR = os.path.join(ROOT, "subs")
OUT_DIR = os.path.join(ROOT, "output")

# 画幅与帧率
ASSET_RATIO = "3:2"
VIDEO_RATIO = "16:9"
FPS = 24
WIDTH, HEIGHT = 1280, 720          # 原生 720p；1080p 为上采样

# 分组与时长
GROUP_CAP_SECONDS = 15             # 离线工具默认值；生产以generation_profile.max_seconds为准

# 参考图（人物/场景/道具，保留场景图）。正式使用替换为资产图 URL。
CHAR_URL = os.getenv("CHAR_URL", "https://example/char.jpg")
SCENE_URL = os.getenv("SCENE_URL", "https://example/scene.jpg")
PROP_URL = os.getenv("PROP_URL", "https://example/prop.jpg")
REF_IMAGES = [CHAR_URL, SCENE_URL, PROP_URL]

# ---------------------------------------------------------------------------
# 旁白样本上传后仅传给audio_to_audio_plus，真实回执由pipeline保存。
NARRATION_VOICE_REF_URL = None
NARRATION_VOICE_REF_FILE = "assets/voice-reference/旁白音色参考.mp3"
NARRATION_VOICE_REF_PROMPT_LINE = "不生成旁白、画外解说或朗读；旁白由后期加入。"

# 权威模板
PROMPT_TEMPLATE = "references/specs/镜头提示词格式规范.md"

# ---------------------------------------------------------------------------
# 字幕总开关：默认关闭。只有明确要求加字幕时才打开。
#   - 环境变量 ENABLE_SUBTITLES=1 显式开启；
#   - e2e_subtitle.py 的 --subtitles 命令行开关优先级最高。
# ---------------------------------------------------------------------------
SUBTITLES_ENABLED = os.getenv("ENABLE_SUBTITLES", "0") == "1"

# ---------------------------------------------------------------------------
# 字体解析：思源黑体（Source Han Sans SC）优先 → Noto Sans SC / CJK 次之 →
# 系统黑体兜底。Regular 用于英文行，Medium 用于中文行。
# 每个候选为 (文件名, ttc 内 face index)；otf/ttf 的 index 固定为 0。
# ---------------------------------------------------------------------------
_FONT_DIRS = [
    os.path.expanduser("~/Library/Fonts"),
    "/Library/Fonts",
    "/System/Library/Fonts",
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    "/usr/share/fonts/opentype/noto",
]

_FONT_CANDIDATES = {
    "regular": [
        ("SourceHanSansSC-Regular.otf", 0),
        ("Source Han Sans SC Regular.otf", 0),
        ("SourceHanSansSC-Regular.ttc", 0),
        ("SourceHanSansSC-VF.otf", 0),
        ("NotoSansSC-Regular.otf", 0),
        ("NotoSansCJKsc-Regular.otf", 0),
        ("NotoSansCJK-Regular.ttc", 2),
        ("NotoSansCJK-Regular.ttc", 0),
    ],
    "medium": [
        ("SourceHanSansSC-Medium.otf", 0),
        ("Source Han Sans SC Medium.otf", 0),
        ("SourceHanSansSC-Medium.ttc", 0),
        ("NotoSansSC-Medium.otf", 0),
        ("NotoSansCJKsc-Medium.otf", 0),
        ("NotoSansCJK-Medium.ttc", 2),
        ("NotoSansCJK-Medium.ttc", 0),
    ],
}

# 系统兜底（macOS 自带华文黑体，index=1 为简体 SC face）
_FONT_FALLBACK = {
    "regular": ("/System/Library/Fonts/STHeiti Light.ttc", 1),
    "medium": ("/System/Library/Fonts/STHeiti Medium.ttc", 1),
}


def _parse_env_font(value):
    """环境变量字体覆盖：'路径' 或 '路径:index'。"""
    if not value:
        return None
    if ":" in value and value.rsplit(":", 1)[1].isdigit():
        p, i = value.rsplit(":", 1)
        return (p, int(i))
    return (value, 0)


def _resolve_font(weight):
    """按优先级返回 (字体路径, face index)；找不到用系统兜底。"""
    env = _parse_env_font(os.getenv("SUB_FONT_" + weight.upper()))
    if env and os.path.exists(env[0]):
        return env
    for d in _FONT_DIRS:
        for name, index in _FONT_CANDIDATES[weight]:
            path = os.path.join(d, name)
            if os.path.exists(path):
                return (path, index)
    fb = _FONT_FALLBACK[weight]
    if os.path.exists(fb[0]):
        return fb
    raise FileNotFoundError(
        f"未找到可用字幕字体（{weight}）；请安装思源黑体 Source Han Sans SC，"
        f"或用环境变量 SUB_FONT_{weight.upper()} 指定字体路径。")


# 解析结果：{"regular": (path, index), "medium": (path, index)}
class _LazyFonts(dict):
    def __missing__(self, weight):
        value = _resolve_font(weight)
        self[weight] = value
        return value
FONT_FILES = _LazyFonts()

# ---------------------------------------------------------------------------
# 字幕视觉版式（1080p 基准 1920×1080；其他分辨率按比例缩放）
# ---------------------------------------------------------------------------
ZH_SIZE = 48              # 中文行字号（Medium）
EN_SIZE = 42              # 英文行字号（Regular）
BOTTOM_MARGIN = 84        # 底部安全边距（px）
LINE_GAP = 10             # 两排间距（px）
STROKE_WIDTH = 2          # 描边宽度（px）

COLOR_NEAR_WHITE = (245, 245, 245, 255)   # 近白 #F5F5F5
COLOR_STROKE = (48, 48, 50, 255)          # 深灰描边 #303032

# 极轻阴影
SHADOW_DX = 1             # 阴影水平偏移（px）
SHADOW_DY = 1             # 阴影垂直偏移（px）
SHADOW_BLUR = 1.5         # 高斯模糊半径
SHADOW_ALPHA = 90         # 阴影不透明度（0-255）

# 兼容性别名（旧代码/旧文档可能引用）
COLOR_WHITE = COLOR_NEAR_WHITE
