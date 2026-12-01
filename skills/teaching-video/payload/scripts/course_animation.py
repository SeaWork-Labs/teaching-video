"""Per-course animation contracts and alignment. Host authors per-course code."""
import hashlib
import json
import math
from pathlib import Path
from media_quality import anchor_time, file_sha256
from style_presets import validate_selection, style_block

SUBJECTS = {'math','physics','chemistry','biology','science','geography'}


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def validate_design(plan):
    design=plan.get('animation_design')
    if plan['subject'] not in SUBJECTS:
        if plan.get('teaching_demos') or (design and design.get('animations')):
            raise ValueError('该学科不使用代码动画分支')
        return
    if not isinstance(design,dict):
        raise ValueError('理工/地理课程须提供animation_design，逐镜头判断是否需要精确演示')
    shots={s['key'] for g in plan['groups'] for s in g['shots']}
    decisions=design.get('decisions',[])
    if len(decisions)!=len(shots) or {d.get('shot_id') for d in decisions}!=shots:
        raise ValueError('动画判断必须覆盖每个镜头且不得重复')
    for d in decisions:
        if d.get('route') not in ('seedance','code') or not d.get('reason'):
            raise ValueError('每个镜头须给出seedance/code选择及具体教学理由')
    animations=design.get('animations',[])
    ids=[a['id'] for a in animations]
    if len(ids)!=len(set(ids)):
        raise ValueError('动画ID重复')
    required={d['shot_id'] for d in decisions if d['route']=='code'}
    if {a.get('shot_id') for a in animations}!=required or len(animations)!=len(required):
        raise ValueError('每个code镜头必须对应一份本课动画方案')
    for a in animations:
        selected = validate_selection(a.get('style_selection'))
        if selected['mode'] != 'animation':
            raise ValueError('代码动画须使用独立动画预设及物理真实性降级记录')
        for field in ('objective','objects','process','conclusion','invariants','assumptions','evidence','events'):
            if not a.get(field):raise ValueError('动画方案缺少 '+field)
        for edge in ('start_anchor','end_anchor'):
            if not isinstance(a.get(edge),dict) or not a[edge].get('audio_id') or not a[edge].get('quote'):
                raise ValueError('覆盖窗口须绑定实际旁白起止锚点')
        event_ids=[e['id'] for e in a['events']]
        if len(event_ids)!=len(set(event_ids)):raise ValueError('动画事件ID重复')
        for e in a['events']:
            if not e.get('description') or not e.get('anchor',{}).get('audio_id'):
                raise ValueError('关键事件须描述动作并绑定实际旁白')


def context(plan,timeline):
    validate_design(plan)
    segments={s['key']:s for s in timeline['segments']}
    slots=[]
    for a in plan.get('animation_design',{}).get('animations',[]):
        seg=segments[a['shot_id']]
        def resolve(anchor):
            local=anchor_time(anchor,seg['aligned'])+float(anchor.get('offset',0))
            if not math.isfinite(local) or not seg['start']<=local<=seg['end']:
                raise ValueError('动画锚点超出对应实际镜头')
            return seg['output_start']+local-seg['start']
        start,end=resolve(a['start_anchor']),resolve(a['end_anchor'])
        fade=float(a.get('fade',.4))
        if not math.isfinite(fade) or not 0<2*fade<end-start:
            raise ValueError('动画窗口必须容纳进出渐变与完整演示')
        events=[{'id':e['id'],'description':e['description'],'time':resolve(e['anchor'])-start} for e in a['events']]
        if any(not fade<=e['time']<=end-start-fade for e in events):
            raise ValueError('关键教学事件必须位于覆盖窗口渐变结束后、退出前')
        if any(x['time']>y['time'] for x,y in zip(events,events[1:])):
            raise ValueError('教学事件顺序与实际旁白冲突，须调整方案，不能改动旁白')
        slots.append({'id':a['id'],'shot_id':a['shot_id'],'start':start,'end':end,
                      'duration':end-start,'fade':fade,'events':events,'design':a,
                      'style_block':style_block(a['style_selection']['preset_id'])})
    ordered=sorted(slots,key=lambda s:s['start'])
    if any(a['end']>b['start'] for a,b in zip(ordered,ordered[1:])):
        raise ValueError('动画覆盖窗口相互重叠')
    binding={'timeline':timeline,'design':plan.get('animation_design'),
             'media':{s['path']:file_sha256(s['path']) for s in timeline['segments']}}
    return {'context_sha256':digest(binding),'slots':slots,'width':1280,'height':720,'fps':24}


def load_demos(plan,timeline,probe_video):
    ctx=context(plan,timeline)
    reports=plan.get('teaching_demos',[])
    if len(reports)!=len(ctx['slots']) or {r.get('id') for r in reports}!={s['id'] for s in ctx['slots']}:
        raise ValueError('需先为当前课程的全部动画窗口编写、渲染动画')
    by_id={r['id']:r for r in reports};result=[]
    for slot in ctx['slots']:
        r=by_id[slot['id']]
        if r.get('context_sha256')!=ctx['context_sha256']:
            raise ValueError('动画上下文已变化，须重新对齐')
        for path_key,hash_key in (('path','media_sha256'),('script_path','script_sha256')):
            if file_sha256(r[path_key])!=r.get(hash_key):raise ValueError('动画代码或媒体哈希不匹配')
        actual=probe_video(r['path'])
        if abs(actual-slot['duration'])>1/24+.01:
            raise ValueError('动画实际时长与旁白窗口不匹配，按窗口时长渲染，禁止拉伸底片')
        result.append({**slot,'path':r['path']})
    return ctx,result
