# -*- coding: utf-8 -*-
"""字幕渲染：把每条字幕渲染成底部居中的文字 PNG（全屏 RGBA，overlay 时定位 0:0）。

版式（1080p 基准，数值与 config.py 一致）：
  - 中文在上：Medium 字重，48px；英文在下：Regular 字重，42px。
  - 两排均为近白色（#F5F5F5），配 2px 深灰描边（#303032）和极轻阴影。
  - 底部安全边距 84px，两排间距 10px；无背景条/底板。
  - 仅中文或仅英文的单排字幕同样支持，底部边距不变。

字幕数据结构：
  SUBS = [
    {"start": 2.0, "end": 5.55,
     "zh": "这就是我买的那本书",
     "en": "This is the book that I bought."},
    {"start": 6.0, "end": 7.5, "zh": "你好"},      # 仅中文
    {"start": 8.0, "end": 9.0, "en": "Hello"},     # 仅英文
  ]
兼容旧结构：含 "lines" 字段时，取各行文本拼接作为中文行。
"""
import os
import json
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import config

W, H = 1920, 1080
_cache = {}


def _font(weight, size):
    path, index = config.FONT_FILES[weight]
    key = (path, index, size)
    if key not in _cache:
        _cache[key] = ImageFont.truetype(path, size, index=index)
    return _cache[key]


def _normalize(sub):
    """返回 [(text, weight, size), ...]，顺序即从上到下：中文在上、英文在下。"""
    rows = []
    zh = sub.get("zh")
    en = sub.get("en")
    if not zh and "lines" in sub:
        # 兼容旧结构：lines = [[(片段, 颜色), ...], ...]
        parts = ["".join(t for t, _ in line) for line in sub["lines"]]
        zh = "".join(parts)
    if zh:
        rows.append((zh, "medium", config.ZH_SIZE))
    if en:
        rows.append((en, "regular", config.EN_SIZE))
    return rows


def _text_box(draw, text, weight, size):
    """文字包围盒 (宽, 高, 顶部 bearing)。"""
    font = _font(weight, size)
    bb = draw.textbbox((0, 0), text, font=font,
                       stroke_width=config.STROKE_WIDTH)
    return bb[2] - bb[0], bb[3] - bb[1], bb[1]


def _draw_text(draw, x, y, text, weight, size, fill, stroke_fill):
    """在 (x, y) 画文字，y 为文字实际顶边（自动抵消字体 bearing）。"""
    font = _font(weight, size)
    draw.text((x, y), text, font=font, fill=fill,
              stroke_width=config.STROKE_WIDTH, stroke_fill=stroke_fill)


def _layout(draw, sub):
    """计算每行的位置，返回 [(text, weight, size, x, y), ...]。"""
    rows = _normalize(sub)
    boxes = [_text_box(draw, t, w, s) for t, w, s in rows]
    if any(box[0] > W - 160 for box in boxes):
        raise ValueError("字幕行超出安全区：按真实停顿拆条或换行后重新渲染")
    total_h = sum(b[1] for b in boxes) + config.LINE_GAP * (len(rows) - 1)
    y = H - config.BOTTOM_MARGIN - total_h
    placements = []
    for (text, weight, size), (tw, th, bearing) in zip(rows, boxes):
        x = (W - tw) // 2
        # textbbox 含描边外扩，顶部留出 bearing 差，保证字形落在计算高度内
        placements.append((text, weight, size, x, y - bearing))
        y += th + config.LINE_GAP
    return placements


def render_one(sub, idx, out_dir):
    """渲染单条字幕到 PNG（无背景条；近白文字 + 深灰描边 + 极轻阴影）。"""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    placements = _layout(draw, sub)

    # 1) 阴影层：偏移画黑色描边文字 → 高斯模糊 → 合成
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    shadow_black = (0, 0, 0, config.SHADOW_ALPHA)
    for t, weight, size, x, y in placements:
        _draw_text(sd, x + config.SHADOW_DX, y + config.SHADOW_DY,
                   t, weight, size, shadow_black, shadow_black)
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=config.SHADOW_BLUR))
    img.alpha_composite(shadow)

    # 2) 主文字（近白 + 深灰描边）
    draw = ImageDraw.Draw(img)
    for t, weight, size, x, y in placements:
        _draw_text(draw, x, y, t, weight, size,
                   config.COLOR_NEAR_WHITE, config.COLOR_STROKE)

    path = f"{out_dir}/sub_{idx:02d}.png"
    img.save(path)
    return path


def render_all(subs, out_dir, times_path=None):
    """渲染全部字幕；返回 PNG 路径列表，并可落盘时间轴 JSON。"""
    os.makedirs(out_dir, exist_ok=True)
    paths = [render_one(s, i, out_dir) for i, s in enumerate(subs)]
    if times_path:
        json.dump([(s["start"], s["end"]) for s in subs], open(times_path, "w"))
    print(f"[subtitles] 已渲染 {len(paths)} 条字幕到 {out_dir}")
    return paths


def render_overlays(overlays, out_dir):
    """标题大字居中；普通说明和英语标签置于上方，与底部字幕分离。"""
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for i, item in enumerate(overlays):
        img = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        text = str(item['text']).strip()
        if not text:
            raise ValueError('贴片文字为空')
        title_purposes = {'title', 'heading', 'chapter_title', 'section_title',
                          '标题', '主标题', '章节标题', '小节标题', '课题', '片名'}
        if str(item['purpose']).strip().lower() in title_purposes:
            font = _font('medium', 96)
            # 标题按安全区自动换行，保留全文；每行及整个文字块均居中。
            lines = []
            for paragraph in text.split('\n'):
                line = ''
                for char in paragraph:
                    trial = line + char
                    bb = draw.textbbox((0, 0), trial, font=font, stroke_width=2)
                    if line and bb[2] - bb[0] > W - 160:
                        lines.append(line); line = char
                    else:
                        line = trial
                lines.append(line)
            title = '\n'.join(lines)
            bb = draw.multiline_textbbox((0, 0), title, font=font, spacing=20,
                                         align='center', stroke_width=2)
            width, height = bb[2]-bb[0], bb[3]-bb[1]
            if width > W-160 or height > H/3:
                raise ValueError('标题过长：请按语义拆成多张标题贴片，保留原文')
            draw.multiline_text(((W-width)/2-bb[0], (H-height)/2-bb[1]),
                                title, font=font, spacing=20, align='center',
                                fill=config.COLOR_NEAR_WHITE,
                                stroke_width=2, stroke_fill=config.COLOR_STROKE)
            path = os.path.join(out_dir, f'overlay_{i:03d}.png')
            img.save(path); paths.append(path)
            continue
        size = 72 if item['purpose'] == 'key_word' else 48
        font = _font('medium', size)
        # 拒绝超宽文本，不静默裁字或压成不可读字号。
        bb = draw.textbbox((0,0), text, font=font)
        width, height = bb[2]-bb[0], bb[3]-bb[1]
        if width > W-160 or height > H/3:
            raise ValueError('贴片超出安全区：先分行或简化显示内容；复杂公式须专门受控绘制')
        x, y = (W-width)/2, 90
        if item['purpose'] == 'key_word':
            draw.rounded_rectangle((x-28,y-20,x+width+28,y+height+20), radius=18, fill=(30,45,65,235))
        draw.text((x-bb[0],y-bb[1]), text, font=font, fill=config.COLOR_NEAR_WHITE,
                  stroke_width=2, stroke_fill=config.COLOR_STROKE)
        path = os.path.join(out_dir, f'overlay_{i:03d}.png')
        img.save(path); paths.append(path)
    return paths
