# -*- coding: utf-8 -*-
"""宿主工具契约。按任务额度决策使用seedance_2.5（5–30秒）或seedance_2.0_fast（5–15秒）。
本模块不冒充远端执行器；宿主负责提交、等待、下载并记录真实结果。
"""
import math
import os
import re
from style_presets import validate_prompt_style
from voice_reference import valid_url
IMAGE_MODELS = ("seedream_5.0_flash", "seedream_5.0_pro", "seedream_4.5")
DEFAULT_IMAGE_MODEL = IMAGE_MODELS[0]
VIDEO_MODELS = ("seedance_2.5", "seedance_2.0_fast")
DEFAULT_VIDEO_MODEL = PREFERRED_VIDEO_MODEL = VIDEO_MODELS[0]
VIDEO_DURATION_RANGE = {"seedance_2.5": (5, 30), "seedance_2.0_fast": (5, 15)}
DEFAULT_NARRATION_VOICE_REF = None

class BuiltinToolContract:
    def __init__(self, tool_name, tool_args):
        self.tool_name, self.tool_args = tool_name, tool_args
    def as_dict(self):
        return {"tool": self.tool_name, "arguments": self.tool_args}
    def __repr__(self):
        return repr(self.as_dict())

class VideoPlan:
    def __init__(self, primary):
        self.primary = primary
    def as_dict(self):
        return {"primary": self.primary.as_dict()}

def video_duration_range(model):
    if model not in VIDEO_DURATION_RANGE:
        raise ValueError("仅允许任务额度决策所选的seedance_2.5或seedance_2.0_fast")
    return VIDEO_DURATION_RANGE[model]

def _validate_duration(duration, model):
    lo, hi = video_duration_range(model)
    if isinstance(duration, bool) or not math.isfinite(float(duration)) or float(duration) != int(duration):
        raise ValueError("生成时长必须为整数秒")
    if not lo <= int(duration) <= hi:
        raise ValueError(f"当前模型单段须为 {lo}–{hi} 秒；超长镜头需先按教学语义拆镜")
    return int(duration)

def build_image_call(prompt, ratio="3:2", reference_urls=None, model=DEFAULT_IMAGE_MODEL):
    """生成内置图片工具的调用入参。

    有参考图 -> image_edit（保持角色/场景一致性）；无参考图 -> image_gen。
    ratio 单独传入，不写进 prompt；文件路径、URL、模型名不写进 prompt。
    """
    markers = re.findall(r'【预设风格块开始：([^】]+)】', str(prompt))
    if len(markers) != 1:
        raise ValueError('资产提示词必须使用asset_prompt插入独立用户预设')
    validate_prompt_style(prompt, markers[0])
    if reference_urls:
        return BuiltinToolContract("image_edit", {
            "image_reference_url_list": list(reference_urls),
            "prompt": prompt,
            "ratio": ratio,
            "model_version": model,
        })
    return BuiltinToolContract("image_gen", {
        "prompt": prompt,
        "ratio": ratio,
        "model_version": model,
    })


def generate_image(prompt, out_path=None, reference_urls=None,
                   ratio="3:2", model=DEFAULT_IMAGE_MODEL):
    """业务入口：生成一张资产图。返回内置工具调用契约。

    实际执行由智能体工具完成；工具返回图片 URL 后，按需下载到 out_path。
    """
    return build_image_call(prompt, ratio, reference_urls, model)



def build_video_call(prompt, duration, ratio="16:9", image_urls=None,
                     video_urls=None, audio_urls=None, model=DEFAULT_VIDEO_MODEL,
                     voice_ref_audio=DEFAULT_NARRATION_VOICE_REF):
    duration = _validate_duration(duration, model)
    if voice_ref_audio is not None:
        raise ValueError('旁白音色样本只传给audio_to_audio_plus，不传给视频生成')
    audio = list(audio_urls or [])
    return BuiltinToolContract("media_to_video", {
        "prompt": prompt,
        "ratio": ratio,
        "duration": duration,
        "model_version": model,
        "input_video_urls": list(video_urls or []),
        "input_audio_urls": audio,
        "image_reference_url_list": list(image_urls or []),
    })


def plan_video(prompt, duration, **kwargs):
    if kwargs.get("model") is None:
        kwargs.pop("model", None)
    return VideoPlan(build_video_call(prompt, duration, **kwargs))

def generate_video(prompt, duration, image_urls=None, ratio="16:9", model=DEFAULT_VIDEO_MODEL, voice_ref_audio=None):
    return build_video_call(prompt, duration, image_urls=image_urls, ratio=ratio, model=model, voice_ref_audio=voice_ref_audio)

def continue_video(prompt, duration, prev_video_urls, **kwargs):
    if not prev_video_urls:
        raise ValueError("续写必须传入已生成的上一段视频")
    return plan_video(prompt, duration, video_urls=prev_video_urls, **kwargs)

def edit_video(input_video_url, prompt, duration, ratio="16:9", model=DEFAULT_VIDEO_MODEL, voice_ref_audio=None):
    return build_video_call(prompt, duration, ratio=ratio,
                            video_urls=[input_video_url], model=model, voice_ref_audio=voice_ref_audio)
