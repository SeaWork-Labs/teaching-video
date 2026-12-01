"""可恢复宿主编排：保存真实请求/回执、限制重试、生成结果登记、统一时间轴合成。
宿主负责 LLM/生图/视频调用与下载；本脚本不模拟这些能力。
一个 state 对应一个最终视频。命令详见 references/workflow/执行接口.md。
"""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
from generation_profile import validate_profile
from builtin_tools import build_video_call
from prompt_builder import validate_group
from style_presets import group_style
from media_quality import file_sha256, normalize
from voice_reference import bind_voice
from narration import voice_items, next_narration, record_narration, fail_narration, mix_narration
from timeline import observed_segments, plan_timeline, retime_overlays

from course_animation import validate_design, context as animation_context, load_demos

MAX_ATTEMPTS = 3


def probe_animation(path):
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)]))
    if not any(x.get('codec_type')=='video' for x in data['streams']):
        raise ValueError('动画缺少视频流')
    if any(x.get('codec_type')=='audio' for x in data['streams']):
        raise ValueError('代码动画必须无声，保留底片原音轨')
    duration=float(data['format']['duration'])
    if not math.isfinite(duration) or duration<=0:raise ValueError('动画时长无效')
    return duration



def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def save(path, data):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    temp = p.with_suffix(p.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temp, p)


def probe(path):
    r = subprocess.run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],
                       capture_output=True, text=True, check=True)
    data = json.loads(r.stdout)
    if not any(x['codec_type']=='video' for x in data['streams']) or not any(x['codec_type']=='audio' for x in data['streams']):
        raise ValueError('生成单元必须含视频和音轨（静音也需静音轨）')
    duration = float(data['format']['duration'])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('媒体时长无效')
    return duration


def validate_plan(plan):
    profile = validate_profile(plan.get("generation_profile"))
    validate_design(plan)
    groups = plan['groups']
    ids = [g['group_id'] for g in groups]
    if not groups or len(ids) != len(set(ids)):
        raise ValueError('生成组为空/ID 重复')
    shot_ids, audio_ids = set(), set()
    previous = None
    if plan.get('style_policy', {}).get('allow_live_action') is False:
        raise ValueError('旧版禁真人策略已停用；请按脚本绑定真人优先预设')
    for group in groups:
        if group.get("model") != profile["model"] or group.get("max_seconds") != profile["max_seconds"]:
            raise ValueError("分组必须按额度检查选定的模型与时长重新生成")
        preset_id, canonical = group_style(group)
        if 'style_block' in plan and plan['style_block'] != canonical:
            raise ValueError('全局旧风格块不匹配；多风格计划须移除全局style_block')
        if 'style_block' in group and group['style_block'] != canonical:
            raise ValueError('组内风格正文被改写')
        group['style_block'] = canonical
        issues = validate_group(group, canonical, subject=plan['subject'], assembled_text=group['prompt'])
        errors = [x['message'] for x in issues if x['level']=='error']
        if errors:
            raise ValueError('; '.join(errors))
        durations = [float(s['duration']) for s in group['shots']]
        if any(not math.isfinite(d) or not 1 <= d <= profile["max_seconds"] for d in durations) or abs(sum(durations)-group['integer_seconds']) > .500001:
            raise ValueError('原镜头时长与整数生成计划不一致，不能截断或填空')
        voice_lines = [v for shot in group['shots'] for v in shot.get('voice_lines', [])]
        if any('——' not in v for v in voice_lines):
            raise ValueError('人声行使用——分隔归属和原文')
        texts = [normalize(v.split('——',1)[1]) for v in voice_lines]
        if texts != [normalize(a['text']) for a in group['expected_voice']]:
            raise ValueError('计划 expected_voice 必须逐句匹配原镜头人声，不能遗漏或重排')
        required_sections = ('素材绑定：','⚠️','环境活动：','音频：')
        if not all(x in group['prompt'] for x in required_sections) or f"{group['integer_seconds']}秒。16:9。" not in group['prompt']:
            raise ValueError('请求不是完整组装的九段式提示词')
        scenes = {s.get('scene_name') for s in group['shots']}
        if len(scenes) != 1 or None in scenes:
            raise ValueError('执行计划每组使用一个明确场景；跨场景先拆组')
        dep = previous['group_id'] if previous and previous['shots'][-1]['scene_name'] == group['shots'][0]['scene_name'] and group_style(previous)[0] == preset_id else None
        group['depends_on'] = dep
        for shot in group['shots']:
            if shot['key'] in shot_ids:
                raise ValueError('镜头 ID 必须全片唯一')
            shot_ids.add(shot['key'])
        for audio in group['expected_voice']:
            if audio['id'] in audio_ids or not audio['text'].strip():
                raise ValueError('人声 ID 重复/文本为空')
            audio_ids.add(audio['id'])
            line = voice_lines[group['expected_voice'].index(audio)]
            if line.startswith('【角色开口') and audio['text'] not in group['prompt']:
                raise ValueError('视频提示词缺少角色台词原文')
        if '不生成旁白' not in group['prompt']:
            raise ValueError('视频提示词须明确不生成旁白')
        voice_items(group)
        previous = group
    if plan['subject'] == 'english' and not any(o.get('purpose')=='key_word' for o in plan.get('overlays', [])):
        raise ValueError('英语课缺少重点单词标签')
    if not isinstance(plan.get('subtitles'), bool):
        raise ValueError('subtitles 必须显式设为布尔值')
    languages = plan.get('subtitle_languages', ['zh','en'])
    if not languages or len(languages) != len(set(languages)) or any(x not in ('zh','en') for x in languages):
        raise ValueError('subtitle_languages 仅支持 zh/en，可单语或双语')
    spec = plan['duration_spec']
    if not 0 < spec['min_seconds'] <= spec['max_seconds']:
        raise ValueError('最终时长范围无效')


def create_state(plan):
    validate_plan(plan)
    return {'version': 2, 'plan': plan, 'status': 'generating',
            'jobs': {g['group_id']: {'status':'pending','attempts':0,'history':[]} for g in plan['groups']}}


def request_next(state):
    validate_plan(state["plan"])
    jobs = state['jobs']
    # 已提交但未回执：返回同一请求，明确不可重复提交；先查询宿主任务。
    for gid, job in jobs.items():
        if job['status']=='submitted':
            return {'status':'awaiting_result','group_id':gid,'request_id':job['request_id']}
    if all(j['status']=='generated' for j in jobs.values()):
        return next_narration(state, composition_plan(state))
    for group in state['plan']['groups']:
        job = jobs[group['group_id']]
        if job['status'] == 'blocked':
            return {'status':'blocked','group_id':group['group_id'],'reason':job.get('error')}
        if job['status'] != 'pending':
            continue
        dep = group['depends_on']
        if dep and jobs[dep]['status'] != 'generated':
            continue
        previous = [jobs[dep]['unit']['url']] if dep else []
        prompt = group['prompt']
        if dep:
            prompt = '续写@视频1：从上一段已生成视频的结尾动作和机位继续，不重复已发生内容。\n' + prompt
        call = build_video_call(prompt, group['integer_seconds'], model=state['plan']['generation_profile']['model'],
                                image_urls=group.get('image_urls', []), video_urls=previous,
                                audio_urls=group.get('video_audio_urls', []))
        job['attempts'] += 1
        job['status'] = 'submitted'
        job['request_id'] = f"{group['group_id']}-attempt-{job['attempts']}"
        job['request'] = call.as_dict()
        return {'status':'submit','group_id':group['group_id'], 'request_id':job['request_id'], **job['request']}
    return {'status':'ready_for_composition' if all(j['status']=='generated' for j in jobs.values()) else 'waiting'}


def record_failure(state, gid, reason):
    job = state['jobs'][gid]
    if job['status'] != 'submitted':
        raise ValueError('只有当前已提交请求可登记失败')
    job['history'].append({'request_id':job['request_id'], 'error':str(reason)})
    job['error'] = str(reason)
    job['status'] = 'blocked' if job['attempts'] >= MAX_ATTEMPTS else 'pending'
    if job['status']=='blocked':
        state['status']='blocked'


def record_result(state, gid, report):
    job = state['jobs'][gid]
    if job['status'] != 'submitted' or report.get('request_id') != job['request_id']:
        raise ValueError('回执不是当前提交版本')
    path = str(Path(report['path']).resolve())
    duration = probe(path)
    if not report.get('url'):
        raise ValueError('缺少工具返回的视频URL')
    unit = {'path':path, 'url':report['url'], 'duration':duration,
            'group_id':gid, 'media_sha256':file_sha256(path)}
    job.update(status='generated', unit=unit, report=report)
    job['history'].append({'request_id':job['request_id'], 'generated':True,
                           'sha256':unit['media_sha256']})
    return {'status':'generated','group_id':gid}


def composition_plan(state):
    groups = state['plan']['groups']
    units=[]
    for group in groups:
        job=state['jobs'][group['group_id']]
        if job['status']!='generated':
            raise ValueError('尚有未生成单元')
        unit=job['unit']
        if file_sha256(unit['path']) != unit['media_sha256']:
            raise ValueError('素材文件已变化，请重新登记文件以刷新时间轴')
        units.append(unit)
    plan = plan_timeline(observed_segments(groups,units),state['plan'].get('dissolve',.8))
    return plan


def build_base(state, out):
    from compose import concat_scene_segments
    plan=composition_plan(state)
    animation_ctx,demos=load_demos(state['plan'],plan,probe_animation)
    Path(out).parent.mkdir(parents=True,exist_ok=True)
    from narration import narration_slots, checked_narration
    checked_narration(state, narration_slots(state['plan'], plan))
    # 用同一规划确定转场；若规划为全硬切，避免再次启用叠化。
    d=max(plan['transitions'],default=0)
    concat_scene_segments(plan['segments'],out,dissolve=d)
    if demos:
        import sys
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir=Path(out).parent) as temp:
            source = out
            for index, demo in enumerate(demos):
                target = Path(temp) / f'demo-{index}.mp4'
                subprocess.run([
                    sys.executable, str(Path(__file__).with_name('insert_demo.py')),
                    '--base', str(source), '--demo', demo['path'],
                    '--start', str(demo['start']), '--fade', str(demo['fade']), '--out', str(target),
                ], check=True)
                source = target
            source.replace(out)
    if state.get('narration_jobs'):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir=Path(out).parent) as temp:
            mixed = str(Path(temp)/'narrated.mp4')
            mix_narration(state, plan, out, mixed)
            os.replace(mixed, out)
    actual=probe(out)
    if abs(actual-plan['total_duration']) > .15:
        raise ValueError('合成实际时长与时间轴不符')
    state['base']={'path':str(Path(out).resolve()),'sha256':file_sha256(out),'timeline':plan,'animation_context_sha256':animation_ctx['context_sha256']}
    return state['base']


def assemble(state,out,captions=None):
    from compose import compose
    from render_subtitles import render_overlays, render_all
    base=state['base']
    if file_sha256(base['path']) != base['sha256']:
        raise ValueError('底片已修改')
    plan=base['timeline']
    current_ctx,_=load_demos(state['plan'],composition_plan(state),probe_animation)
    if base.get('animation_context_sha256')!=current_ctx['context_sha256']:
        raise ValueError('底片动画上下文已变化，须重新构建底片')
    overlays=retime_overlays(state['plan'].get('overlays',[]),plan)
    # 上方标签同一时刻只显示一条，避免重复烧录和互相覆盖。
    seen=set()
    for o in overlays:
        identity=(o['shot_id'],o.get('id',o['text']))
        if identity in seen:
            raise ValueError('重复贴片；key_word 已包含在 overlays，不能再次追加')
        seen.add(identity)
    ordered=sorted(overlays,key=lambda x:x['start'])
    if any(a['end'] > b['start'] for a,b in zip(ordered,ordered[1:])):
        raise ValueError('上方贴片时间重叠；请分配位置或错开显示窗口')
    work=Path(out).resolve().parent / (Path(out).stem+'_render')
    pngs=render_overlays(overlays,str(work/'overlays'))
    times=[(o['start'],o['end']) for o in overlays]
    if captions is not None:
        if not isinstance(captions,dict) or captions.get('base_sha256') != base['sha256']:
            raise ValueError('字幕必须绑定当前底片哈希')
        captions=captions['cues']
    captions=captions or []
    if state['plan']['subtitles'] and not captions:
        raise ValueError('用户要求字幕：先对实际底片识别/翻译，提供双语 captions')
    if captions and not state['plan']['subtitles']:
        raise ValueError('未开启字幕，不能传入句级 captions')
    previous=0
    for c in captions:
        if not all(c.get(lang) for lang in state['plan'].get('subtitle_languages',['zh','en'])) or not previous <= c['start'] < c['end'] <= plan['total_duration']:
            raise ValueError('双语字幕内容或实际时间窗无效')
        previous=c['end']
    captions=[{k:v for k,v in c.items() if k not in ('zh','en') or k in state['plan'].get('subtitle_languages',['zh','en'])} for c in captions]
    pngs+=render_all(captions,str(work/'captions')) if captions else []
    times += [(c['start'],c['end']) for c in captions]
    compose(base['path'],pngs,times,plan['total_duration'],out,bgm=state['plan'].get('bgm'))
    state['candidate']={'path':str(Path(out).resolve()),'sha256':file_sha256(out)}
    state['status']='complete'
    state['final_mp4']=state['candidate']['path']
    return {'status':'complete', 'final_mp4':state['final_mp4']}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command',choices=['init','next','record-result','bind-voice','fail','base','assemble','status','animation-context','animation-register','bind-audio-tool','narration-result','narration-fail'])
    parser.add_argument('--state',required=True)
    parser.add_argument('--input');parser.add_argument('--group');parser.add_argument('--out');parser.add_argument('--reason')
    args=parser.parse_args()
    if args.command=='init':
        if Path(args.state).exists():
            raise ValueError('state 已存在；恢复用 next，不覆盖历史')
        state=create_state(load(args.input));result={'status':'initialized'}
    else:
        state=load(args.state)
        if args.command=='next': result=request_next(state)
        elif args.command=='record-result': result=record_result(state,args.group,load(args.input))
        elif args.command=='bind-audio-tool':
            from narration import validate_binding
            binding=load(args.input);validate_binding(binding)
            state['plan']['narration_tool_binding']=binding
            result={'status':'audio_tool_ready'}
        elif args.command=='narration-result': result=record_narration(state,args.group,load(args.input))
        elif args.command=='narration-fail': result=fail_narration(state,args.group,args.reason or '音频生成接口失败')
        elif args.command=='bind-voice': result=bind_voice(state,load(args.input))
        elif args.command=='fail':
            record_failure(state,args.group,args.reason or '宿主生成失败');result={'status':state['jobs'][args.group]['status']}
        elif args.command=='animation-context':
            result=animation_context(state['plan'],composition_plan(state))
            if args.out:save(args.out,result)
        elif args.command=='animation-register':
            candidate_plan=dict(state['plan'])
            candidate_plan['teaching_demos']=load(args.input)
            load_demos(candidate_plan,composition_plan(state),probe_animation)
            state['plan']=candidate_plan
            for key in ('base','candidate','final_mp4'):
                state.pop(key,None)
            state['status']='ready_for_composition'
            result={'status':'animations_registered','count':len(candidate_plan['teaching_demos'])}
        elif args.command=='base': result=build_base(state,args.out)
        elif args.command=='assemble':
            try:
                result=assemble(state,args.out,load(args.input) if args.input else None)
            except (ValueError, OSError, RuntimeError) as e:
                save(args.state,state)
                raise
        else: result={'status':state['status'],'jobs':{k:{'status':v['status'],'attempts':v['attempts']} for k,v in state['jobs'].items()}}
    save(args.state,state)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
