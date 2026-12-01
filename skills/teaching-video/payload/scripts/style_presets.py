"""User-owned immutable style blocks; host matches script scope, never authors styles.
This module checks identity and recorded decisions, not the truth of host analysis.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'assets/style-presets'


def catalog():
    return json.loads((ROOT / 'catalog.json').read_text(encoding='utf-8'))


def preset(preset_id):
    entry = next((p for p in catalog()['presets'] if p['id'] == preset_id), None)
    if entry is None:
        raise ValueError('仅允许用户提供的风格预设：' + str(preset_id))
    return entry


def style_block(preset_id):
    entry = preset(preset_id)
    block = (ROOT / entry['block_path']).read_text(encoding='utf-8').strip()
    if hashlib.sha256(block.encode()).hexdigest() != entry['block_sha256']:
        raise ValueError('预设风格正文被修改，不能自写或缩写风格')
    return block


def validate_selection(selection):
    if not isinstance(selection, dict):
        raise ValueError('镜头缺少基于脚本的style_selection')
    entry = preset(selection.get('preset_id'))
    for field in ('script_basis', 'matched_scope'):
        if not isinstance(selection.get(field), str) or not selection[field].strip():
            raise ValueError('风格选择须记录脚本依据与适用范围：' + field)
    fallback = selection.get('fallback')
    if entry['mode'] == 'animation':
        if not isinstance(fallback, dict) or fallback.get('reason') != 'physical_accuracy':
            raise ValueError('动画仅允许因具体物理真实性困难降级')
        if preset(fallback.get('live_action_preset_id'))['mode'] != 'live_action':
            raise ValueError('动画降级前须先匹配真人预设')
        for field in ('physical_requirement', 'failure_risk', 'assessment_basis'):
            if not isinstance(fallback.get(field), str) or not fallback[field].strip():
                raise ValueError('动画降级须记录具体物理关系、失败风险与判断依据：' + field)
    elif fallback:
        raise ValueError('真人预设不混入动画降级记录')
    return entry


def group_style(group):
    shots = group.get('shots', [])
    if not shots:
        raise ValueError('风格分组不能为空')
    entries = [validate_selection(s.get('style_selection')) for s in shots]
    ids = {e['id'] for e in entries}
    if len(ids) != 1:
        raise ValueError('不同风格必须拆组；真人与动画风格块不能混合')
    return entries[0]['id'], style_block(entries[0]['id'])


def wrap_block(preset_id):
    return f'【预设风格块开始：{preset_id}】\n{style_block(preset_id)}\n【预设风格块结束】'


def validate_prompt_style(prompt, preset_id):
    expected = wrap_block(preset_id)
    if (prompt.count('【预设风格块开始：') != 1 or
            prompt.count('【预设风格块结束】') != 1 or expected not in prompt):
        raise ValueError('提示词必须完整原样包含一个已选预设风格块，不能删改、混合或追加第二套')
    outside = prompt.replace(expected, '', 1)
    # Other complete blocks and alternate preset wrappers are never permitted.
    for entry in catalog()['presets']:
        if style_block(entry['id']) in outside:
            raise ValueError('提示词在指定区域外重复或混入预设风格')
    return outside


def asset_prompt(description, selection):
    entry = validate_selection(selection)
    result = str(description).strip() + '\n' + wrap_block(entry['id'])
    validate_prompt_style(result, entry['id'])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['list', 'block', 'verify'])
    parser.add_argument('--id')
    args = parser.parse_args()
    if args.command == 'list':
        print(json.dumps(catalog()['presets'], ensure_ascii=False, indent=2))
    elif args.command == 'block':
        print(style_block(args.id))
    else:
        data = catalog()
        for entry in data['presets']:
            style_block(entry['id'])
        print(json.dumps({'ok': True, 'presets': len(data['presets'])}))


if __name__ == '__main__':
    main()
