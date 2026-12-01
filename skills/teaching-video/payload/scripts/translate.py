# -*- coding: utf-8 -*-
"""中文字幕 → 英文翻译适配层（点⑥双行字幕的英文来源）。

定位：开启字幕时，把 STT 切出的中文逐条翻译成英文，
交给 render_subtitles 渲染「中文在上、英文在下」的双行字幕。

后端可插拔（三选一），本模块不硬编码任何密钥：
  1. 函数注入：translate_batch(texts, backend=callable)，Coze 代码节点直接接
     LLM 节点的调用函数；
  2. 命令后端：环境变量 TRANSLATE_CMD 指定可执行命令，子进程 stdin 收 JSON
     字符串数组、stdout 返回 JSON 字符串数组（可接任意本地/自建翻译服务）；
  3. Coze LLM 节点：用 build_llm_prompt 组装提示词、parse_llm_response 解析
     节点输出（见文档中的节点契约）。

口径：只发送字幕文本，不发送音视频媒体；无可用后端时明确报错，不静默降级。
开启字幕固定走自动翻译、产出中英双行，无任何手动开关或单排选项。
"""
import os
import json
import re
import subprocess

# 给 LLM 节点的系统提示词契约：强制逐句对齐、JSON 数组输出、条目数一致
LLM_SYSTEM_PROMPT = (
    "You are a professional Chinese-to-English subtitle translator. "
    "Translate every input line into natural, concise English suitable for "
    "on-screen subtitles. Rules: "
    "1) keep the exact same number and order of lines; "
    "2) output one JSON array of strings only, no numbering, no commentary; "
    "3) do not merge, split, add or drop any line; "
    "4) preserve proper nouns, numbers and punctuation meaning."
)


def build_llm_prompt(texts):
    """组装发给 Coze LLM 节点的完整提示词（系统提示 + 待译 JSON）。"""
    payload = json.dumps(texts, ensure_ascii=False)
    return LLM_SYSTEM_PROMPT + "\n\nTranslate the following JSON array:\n" + payload


def _strip_code_fence(raw):
    """兼容 LLM 把 JSON 包在 ```json 代码块里返回的情况。"""
    m = re.search(r"```(?:json)?\s*(.*?)\s*```", raw, re.S)
    return m.group(1) if m else raw


def parse_llm_response(raw, expected_n):
    """解析 LLM 节点输出为英文列表，并校验条目数与 expected_n 一致。"""
    if not raw or not raw.strip():
        raise ValueError("翻译节点返回为空")
    data = json.loads(_strip_code_fence(raw).strip())
    if not isinstance(data, list) or any(not isinstance(x, str) for x in data):
        raise ValueError("翻译节点输出不是字符串数组")
    en = [x.strip() for x in data]
    if len(en) != expected_n:
        raise ValueError(
            f"翻译条目数不一致：输入 {expected_n} 条、返回 {len(en)} 条；"
            f"要求逐句对齐，不得合并或增删")
    return en


def _command_backend(texts):
    """通过 TRANSLATE_CMD 指定的外部命令翻译（stdin/stdout JSON）。"""
    cmd = os.getenv("TRANSLATE_CMD")
    if not cmd:
        return None
    r = subprocess.run(cmd, shell=True, input=json.dumps(texts, ensure_ascii=False),
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"翻译命令执行失败：{r.stderr[-500:]}")
    return parse_llm_response(r.stdout, len(texts))


def translate_batch(texts, backend=None):
    """把中文列表逐条翻译成英文，返回等长英文列表。

    backend : 可调用对象，接收 list[str]、返回 list[str]；
              None 时依次尝试 TRANSLATE_CMD 命令后端，均不可用则报错。
    """
    texts = [t.strip() for t in texts]
    if not texts:
        return []

    if backend is not None:
        if not callable(backend):
            raise TypeError("backend 必须是可调用对象")
        en = [str(x).strip() for x in backend(texts)]
        if len(en) != len(texts):
            raise ValueError(
                f"翻译条目数不一致：输入 {len(texts)} 条、返回 {len(en)} 条")
        return en

    en = _command_backend(texts)
    if en is not None:
        return en

    raise RuntimeError(
        "未配置翻译后端：请在 Coze 中接入 LLM 翻译节点（见 translate.py 的 "
        "build_llm_prompt/parse_llm_response），或设置环境变量 TRANSLATE_CMD "
        "指定翻译命令。开启字幕固定产出中英双行，无手动/单排选项。")
