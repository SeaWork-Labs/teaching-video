"""独立旁白生成与定点混音。音频工具字段由宿主真实工具定义绑定，不猜测API。"""
import math
import json
import subprocess
from pathlib import Path
from media_quality import file_sha256
from voice_reference import upload_request, validate_receipt

TOOL = 'audio_to_audio_plus'
MAX_ATTEMPTS = 3


def voice_items(group):
    expected = group.get('expected_voice', [])
    result, index = [], 0
    for i, shot in enumerate(group['shots']):
        a, b = group['boundaries'][i:i+2]
        lines = shot.get('voice_lines', [])
        windows = shot.get('voice_windows') or [[a+(b-a)*j/len(lines), a+(b-a)*(j+1)/len(lines)] for j in range(len(lines))]
        if len(windows) != len(lines):
            raise ValueError('人声数量与时间窗不一致')
        previous = a
        for line, window in zip(lines, windows):
            if index >= len(expected):
                raise ValueError('缺少脚本人声条目')
            item = expected[index]; index += 1
            kind = 'narration' if line.startswith('【旁白') else 'dialogue'
            start, end = map(float, window)
            if not all(math.isfinite(x) for x in (start,end)) or not previous <= start < end <= b:
                raise ValueError('旁白和角色台词须有序且不重叠地安排在镜头内')
            previous = end
            result.append({**item, 'kind':kind, 'shot_id':shot['key'],
                           'group_id':group['group_id'], 'start':start, 'end':end})
    if index != len(expected):
        raise ValueError('人声清单多于镜头人声行')
    return result


def narration_slots(plan, timeline):
    segments = {x['key']: x for x in timeline['segments']}
    slots = []
    for group in plan['groups']:
        bounds = {s['key']:group['boundaries'][i:i+2] for i,s in enumerate(group['shots'])}
        for item in voice_items(group):
            if item['kind'] != 'narration':
                continue
            seg = segments[item['shot_id']]
            left,right = bounds[item['shot_id']]
            scale = (seg['output_end']-seg['output_start'])/(right-left)
            slots.append({**item,
                'start':seg['output_start']+(item['start']-left)*scale,
                'end':seg['output_start']+(item['end']-left)*scale})
    slots.sort(key=lambda x:x['start'])
    if any(a['end']>b['start']+1e-6 for a,b in zip(slots,slots[1:])):
        raise ValueError('旁白位置重叠，请调整后期时间窗')
    return slots


def validate_binding(binding):
    """字段名来自宿主当前工具schema，内部映射不是远端参数定义。"""
    if not isinstance(binding,dict) or binding.get('tool') != TOOL or not binding.get('schema_source'):
        raise ValueError('须读取audio_to_audio_plus实际工具定义并记录来源')
    names = [binding.get('text_field'),binding.get('reference_field')]
    if any(not isinstance(x,str) or not x.strip() for x in names) or names[0]==names[1]:
        raise ValueError('须绑定工具实际文本与参考音频字段')
    if not isinstance(binding.get('reference_is_list'),bool):
        raise ValueError('根据真实工具定义注明参考音频字段是否数组')
    if not isinstance(binding.get('fixed_arguments',{}),dict):
        raise ValueError('固定参数须为对象')
    if any(x in binding.get('fixed_arguments',{}) for x in names):
        raise ValueError('固定参数不能覆盖正文或音色样本')
    if binding.get('text_mode','text') not in ('text','prompt'):
        raise ValueError('文本字段语义须为text或prompt')
    if binding.get('target_duration_field') in names:
        raise ValueError('时长字段不能覆盖正文或音色样本')
    return binding


def build_narration_call(slot, reference_url, binding):
    validate_binding(binding)
    args = dict(binding.get('fixed_arguments',{}))
    text = slot.get('spoken_text') or slot['text']
    if binding.get('text_mode','text') == 'prompt':
        text = ('使用本次上传参考音频的同一音色，以自然清晰的教学画外旁白朗读。'
                '仅输出单人干声，无音乐、环境声或角色表演；只读以下正文，不念说明，不增删字句。'
                f"目标可用时间约{slot['end']-slot['start']:.2f}秒，保持自然语速。\n正文：\n" + text)
    args[binding['text_field']] = text
    args[binding['reference_field']] = [reference_url] if binding['reference_is_list'] else reference_url
    # 仅当实际工具提供目标秒数字段时才传入；不得凭空添加工具参数。
    if binding.get('target_duration_field'):
        args[binding['target_duration_field']] = slot['end']-slot['start']
    return {'tool':TOOL, 'arguments':args}


def next_narration(state, timeline):
    slots = narration_slots(state['plan'],timeline)
    jobs = state.setdefault('narration_jobs',{})
    for slot in slots:
        jobs.setdefault(slot['id'],{'status':'pending','attempts':0,'slot':slot,'history':[]})
    for key,job in jobs.items():
        if job['status']=='submitted':
            return {'status':'awaiting_narration_result','audio_id':key,'request_id':job['request_id']}
        if job['status']=='blocked':
            return {'status':'blocked','audio_id':key,'reason':job['error']}
    if all(j['status']=='generated' for j in jobs.values()):
        return {'status':'ready_for_composition'}
    binding = state['plan'].get('narration_tool_binding')
    if not binding:
        return {'status':'configure_narration_tool','tool':TOOL,
                'instruction':'宿主读取实际工具定义，确认支持参考音频加指定文本生成旁白，使用bind-audio-tool登记真实字段映射。'}
    validate_binding(binding)
    try:
        reference = validate_receipt(state['plan'].get('voice_reference'))
    except ValueError:
        return upload_request()
    for key,job in jobs.items():
        if job['status']!='pending':continue
        call=build_narration_call(job['slot'],reference,binding)
        job['attempts']+=1
        job.update(status='submitted',request_id=f"narration-{key}-attempt-{job['attempts']}",request=call)
        return {'status':'submit_narration','audio_id':key,'request_id':job['request_id'],
                'placement':{'start':job['slot']['start'],'end':job['slot']['end']},**call}


def audio_duration(path):
    data=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)]))
    if not any(x.get('codec_type')=='audio' for x in data['streams']):raise ValueError('旁白文件缺少音轨')
    duration=float(data['format']['duration'])
    if not math.isfinite(duration) or duration<=0:raise ValueError('旁白时长无效')
    return duration


def record_narration(state,key,report):
    job=state['narration_jobs'][key]
    if job['status']!='submitted' or report.get('request_id')!=job['request_id']:
        raise ValueError('旁白回执不是当前请求')
    path=str(Path(report['path']).resolve())
    unit={'path':path,'duration':audio_duration(path),'sha256':file_sha256(path)}
    job.update(status='generated',unit=unit,report=report)
    job['history'].append({'request_id':job['request_id'],'generated':True,**unit})
    return {'status':'generated','audio_id':key}


def fail_narration(state,key,reason):
    job=state['narration_jobs'][key]
    if job['status']!='submitted':raise ValueError('仅当前已提交请求能登记失败')
    job['error']=str(reason)
    job['history'].append({'request_id':job['request_id'],'error':str(reason)})
    job['status']='blocked' if job['attempts']>=MAX_ATTEMPTS else 'pending'
    return {'status':job['status'],'audio_id':key}


def checked_narration(state,slots):
    result=[]
    for slot in slots:
        job=state.get('narration_jobs',{}).get(slot['id'],{})
        if job.get('status')!='generated':raise ValueError('尚有未生成旁白，请先继续next')
        if job['slot']!=slot:raise ValueError('旁白位置或文本已改变，请重新映射当前素材')
        unit=job['unit']
        if file_sha256(unit['path'])!=unit['sha256']:raise ValueError('旁白文件已变化，请重新登记')
        window=slot['end']-slot['start']
        tempo=max(1.0,unit['duration']/window)
        if tempo>1.25:
            raise ValueError('旁白超出可用时间窗；请扩展未占用的旁白位置或重新安排剪辑，不截字、不覆盖角色台词、不自动重生成视频')
        result.append({**slot,**unit,'tempo':tempo})
    return result


def mix_narration(state,timeline,source,out):
    """保留原视频台词音轨，仅在旁白窗口压低环境声并叠加独立旁白。"""
    slots=checked_narration(state,narration_slots(state['plan'],timeline))
    if not slots:raise ValueError('没有旁白需要混音')
    cmd=['ffmpeg','-y','-v','error','-i',str(source)]
    for slot in slots:cmd+=['-i',slot['path']]
    windows='+'.join(f"between(t,{s['start']},{s['start']+s['duration']/s['tempo']})" for s in slots)
    filters=[f"[0:a]volume='if({windows},0.35,1)':eval=frame[original]"]
    for i,slot in enumerate(slots,1):
        delay=round(slot['start']*48000)
        filters.append(f"[{i}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                       f"asetpts=PTS-STARTPTS,atempo={slot['tempo']},adelay={delay}S:all=1[n{i}]")
    inputs='[original]'+''.join(f'[n{i}]' for i in range(1,len(slots)+1))
    filters.append(f"{inputs}amix=inputs={len(slots)+1}:duration=longest:normalize=0:dropout_transition=0,alimiter=limit=0.96:latency=1[mix]")
    cmd+=['-filter_complex',';'.join(filters),'-map','0:v:0','-map','[mix]',
          '-c:v','copy','-c:a','aac','-ar','48000','-t',str(timeline['total_duration']),'-movflags','+faststart',str(out)]
    subprocess.run(cmd,check=True,capture_output=True)
    return out
