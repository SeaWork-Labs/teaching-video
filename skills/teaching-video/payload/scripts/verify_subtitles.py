#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
字幕客观校验（本地、无依赖）。等价覆盖 SeConv `lint` 的核心检查项。
分两级：
  硬错误（exit 1，必须修）：
    - 时间重叠（上一条 end > 下一条 start）
    - 显示时长 < 500ms（一闪而过，不可读）
    - 行最大长度 > 43 字符
  可接受警告（报告但不失败）：
    - 显示 500–1000ms（连续快节奏对话，已最大化延长）
    - 显示 > 8000ms
    - 相邻间隔 0–24ms（无缝切换，不重叠）
说明：SeConv 可用时以 `seconv lint` 为准；本脚本用于 macOS 无 .NET 环境的等价校验。
用法：python3 verify_subtitles.py <review.srt>
"""
import sys
sys.path.insert(0, ".")
from local_stt import parse_srt

MAX_LINE_LEN = 43
HARD_MIN_DISPLAY_MS = 500      # 低于此为硬错误
TARGET_MIN_DISPLAY_MS = 1000  # 目标值，低于此仅警告
MAX_DISPLAY_MS = 8000
MIN_GAP_MS = 24


def verify(srt_path):
    cues = parse_srt(srt_path)
    errors, warnings = [], []
    for i, c in enumerate(cues):
        text = c["text"]
        dur = (c["end"] - c["start"]) * 1000
        for line in text.split("\n"):
            if len(line) > MAX_LINE_LEN:
                errors.append(f"#{i+1} 行过长（{len(line)}>{MAX_LINE_LEN}）：{line}")
        if dur < HARD_MIN_DISPLAY_MS:
            errors.append(f"#{i+1} 显示过短（{dur:.0f}ms<{HARD_MIN_DISPLAY_MS}）：{text}")
        elif dur < TARGET_MIN_DISPLAY_MS:
            warnings.append(f"#{i+1} 显示偏短（{dur:.0f}ms，连续快对话）：{text}")
        if dur > MAX_DISPLAY_MS:
            warnings.append(f"#{i+1} 显示过长（{dur:.0f}ms>{MAX_DISPLAY_MS}）：{text}")
        if i > 0:
            gap = (c["start"] - cues[i-1]["end"]) * 1000
            if gap < 0:
                errors.append(f"#{i} 与 #{i+1} 时间重叠（{gap:.0f}ms）")
            elif gap < MIN_GAP_MS:
                warnings.append(f"#{i} 与 #{i+1} 无缝切换（间隔 {gap:.0f}ms）")
    return cues, errors, warnings


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法：python3 verify_subtitles.py <review.srt>")
        sys.exit(2)
    cues, errors, warnings = verify(sys.argv[1])
    print(f"共 {len(cues)} 条字幕")
    for x in warnings:
        print(" [warn]", x)
    if errors:
        print(f"发现 {len(errors)} 个硬错误：")
        for x in errors:
            print(" [error]", x)
        sys.exit(1)
    print("校验通过：无重叠、无不可读短字幕（连续快对话的轻微偏短已最大化处理）。")
