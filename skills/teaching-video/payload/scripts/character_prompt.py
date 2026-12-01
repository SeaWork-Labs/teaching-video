"""Character diptych builder. Fields follow the user-supplied character template."""
import re
from style_presets import validate_selection, asset_prompt

ORDER = ('COMPOSITION & BACKGROUND','LEFT PANEL — FULL BODY','RIGHT PANEL — FACE CLOSE-UP',
         'SUBJECT & POSE','FACE & HAIR','OUTFIT — OVERALL DIRECTION','BASE LAYER',
         'COLLAR & SHOULDERS','BODICE & SLEEVES','DRAPE & SASH','WAIST & ACCESSORIES',
         'SKIRT / LOWER GARMENT','GLOVES & FOOTWEAR','MATERIAL DETAIL',
         'CAMERA & LIGHTING','PALETTE & MOOD','FINAL CONSTRAINTS')
OPTIONAL = {'BASE LAYER','COLLAR & SHOULDERS','BODICE & SLEEVES','DRAPE & SASH',
            'WAIST & ACCESSORIES','SKIRT / LOWER GARMENT','GLOVES & FOOTWEAR'}


def build_character_prompt(fields, selection, ratio='3:2'):
    """Return prompt and matching image ratio; caller supplies actual character details.
    Checks structure; the host must inspect crop, identity, costume and lighting.
    """
    if ratio != '3:2':
        raise ValueError('人物双联图总画幅必须与工具3:2保持一致')
    validate_selection(selection)
    if set(fields) - set(ORDER):
        raise ValueError('人物模块名称不在标准模板内')
    for name in ORDER:
        text = fields.get(name, '')
        if name not in OPTIONAL and (not isinstance(text, str) or not text.strip()):
            raise ValueError('缺少人物提示词模块：' + name)
        if text and (not isinstance(text, str) or re.search(r'\[[^\]\n]+\]|\{\{.*?\}\}', text)):
            raise ValueError('人物模块仍有未替换占位符：' + name)
    if not any(fields.get(name, '').strip() for name in OPTIONAL):
        raise ValueError('须按实际穿搭填写至少一个服装分区，不可只有风格词')
    mode = validate_selection(selection)['mode']
    constraints = ('人物资产构图与布光优先：横向总画幅3:2，左右并排两个等宽面板，每个面板3:4。'
        '同一人物、同一面部身份、发型与妆容，无缝浅中性灰影棚背景和地面。'
        '左侧正面全身，相机水平，头顶至鞋尖完整入镜，上下留白；右侧纯面部特写，'
        '从发际线至下巴下缘，仅脸、妆发及脸侧发丝，无肩膀、躯干、手或服装。'
        '均匀柔光、低反差，无硬阴影，脚下保留轻微接触软阴影。无文字、标签、UI或数字伪影。'
        '预设中的故事环境、运镜和戏剧灯光不用于本人物设定图。')
    if mode == 'animation':
        constraints += '独立动画人物版本：保留双联结构与服装分区，材质遵循A01，不混入真人摄影皮肤。'
    else:
        constraints += '人物采用自然手机主摄记录照观感，保留真实皮肤和服装纹理、清晰低噪点细节。'
    sections = [name+'\n'+fields[name].strip() for name in ORDER if fields.get(name, '').strip()]
    prompt = asset_prompt('\n\n'.join(sections)+'\n\n'+constraints, selection)
    return {'prompt': prompt, 'ratio': ratio}
