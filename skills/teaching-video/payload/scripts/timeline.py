"""脚本时间 → 实际单元时间 → 剪辑成片时间。按脚本估时映射文件实长，保留原音轨。"""
import math
from media_quality import anchor_time
from prompt_builder import count_internal_shots


def observed_segments(groups, units):
    """将脚本时轴等比例映射到文件实长；这些位置是计划估时，不是画面检测。"""
    if len(groups) != len(units):
        raise ValueError('生成组/实际单元数量不一致')
    result, source_cursor = [], 0.0
    for group, unit in zip(groups, units):
        if unit['group_id'] != group['group_id']:
            raise ValueError('生成组不匹配')
        total = sum(float(s['duration']) for s in group['shots'])
        scale = float(unit['duration']) / total
        cursor = 0.0
        aligned = []
        voice_index = 0
        for shot in group['shots']:
            length = float(shot['duration'])
            n = len(shot.get('voice_lines', []))
            windows = shot.get('voice_windows') or [[cursor+length*i/n,cursor+length*(i+1)/n] for i in range(n)]
            for left,right in windows:
                item = group['expected_voice'][voice_index]; voice_index += 1
                text = item.get('spoken_text') or item['text']
                a,b = float(left)*scale,float(right)*scale
                words = [{'word':c,'start':a+(b-a)*i/len(text),'end':a+(b-a)*(i+1)/len(text)} for i,c in enumerate(text)]
                aligned.append({**item,'start':a,'end':b,'words':words,'timing_origin':'script_estimate'})
            cursor += length
        cursor = 0.0
        for shot in group['shots']:
            length = float(shot['duration']); a,b=cursor*scale,(cursor+length)*scale
            segment = {'path':unit['path'],'start':a,'end':b,
                'scene':shot.get('scene_name',shot.get('scene')),'group_id':group['group_id'],'key':shot['key'],
                'source_start':source_cursor,'source_end':source_cursor+length,
                'aligned':unit.get('aligned',aligned),'timing_origin':'script_estimate'}
            if 'speech_windows' in unit:
                segment['speech_windows']=[[max(x,a)-a,min(y,b)-a] for x,y in unit['speech_windows'] if x<b and y>a]
            result.append(segment)
            cursor += length; source_cursor += length
    return result


def plan_timeline(segments, dissolve=.8):
    if not segments or not math.isfinite(float(dissolve)) or dissolve < 0:
        raise ValueError('空时间轴或叠化时长无效')
    blocks = []
    for i, seg in enumerate(segments):
        duration = float(seg['end']) - float(seg['start'])
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError('片段时长无效')
        if not blocks or blocks[-1]['scene'] != seg.get('scene'):
            blocks.append({'scene': seg.get('scene'), 'seg_indexes': [], 'duration': 0., 'speech': [], 'known': True})
        block = blocks[-1]
        block['known'] &= 'speech_windows' in seg
        block['speech'].extend([[block['duration']+a, block['duration']+b] for a,b in seg.get('speech_windows', [])])
        block['seg_indexes'].append(i)
        block['duration'] += duration
    transitions = []
    for left, right in zip(blocks, blocks[1:]):
        d = min(float(dissolve), left['duration']/2, right['duration']/2)
        # 不具备人声边界时使用硬切，不假称“自动避开人声”。
        if not left['known'] or not right['known']:
            d = 0.
        else:
            tail = left['duration'] - max([e for _,e in left['speech']], default=0.)
            head = min([s for s,_ in right['speech']], default=right['duration'])
            d = max(0., min(d, tail-.1, head-.1))
            if d < .08:
                d = 0.
        transitions.append(round(d, 6))
    offsets, cursor, mapped = [], 0., []
    for i, block in enumerate(blocks):
        block['output_start'] = cursor
        local = 0.
        for idx in block['seg_indexes']:
            seg = dict(segments[idx])
            seg['output_start'] = cursor+local
            seg['output_end'] = seg['output_start']+seg['end']-seg['start']
            mapped.append(seg)
            local += seg['end']-seg['start']
        cursor += block['duration']
        if i < len(transitions):
            cursor -= transitions[i]
            offsets.append(cursor)
    return {'blocks': blocks, 'transitions': transitions, 'video_offsets': offsets,
            'total_duration': cursor, 'segments': mapped}


def retime_overlays(overlays, plan):
    by_shot = {s['key']: s for s in plan['segments']}
    result = []
    for overlay in overlays:
        s = by_shot[overlay['shot_id']]
        a, b = float(overlay['global_start']), float(overlay['global_end'])
        if not s['source_start'] <= a < b <= s['source_end'] + 1e-6:
            raise ValueError('贴片原始时间窗越界')
        scale = (s['end']-s['start'])/(s['source_end']-s['source_start'])
        start = s['output_start'] + (a-s['source_start'])*scale
        end = s['output_start'] + (b-s['source_start'])*scale
        anchor = overlay.get('anchor', {})
        if anchor.get('audio_id'):
            actual = anchor_time(anchor, s['aligned'])
            if not s['start'] <= actual <= s['end']:
                raise ValueError('声音锚点落在对应时间窗之外；请调整贴片定位')
            delta = s['output_start'] + actual - s['start'] - start
            start += delta; end += delta
        # 不允许跨进下一画面或默默截断标签。
        if start < s['output_start']-1e-6 or end > s['output_end']+1e-6:
            raise ValueError('实际锚点导致贴片越界；须调整显示窗口后再渲染')
        result.append({**overlay, 'start': start, 'end': end})
    return result
