"""Select the task profile from real host quota evidence before script authoring."""
import argparse
import json
import math
from pathlib import Path
LIMITS = {'seedance_2.5': 30, 'seedance_2.0_fast': 15}

def select_profile(quota):
    if not isinstance(quota, dict):
        raise ValueError('先获取真实额度回执，不能猜测额度')
    for field in ('checked_at','source','estimate_basis'):
        if not isinstance(quota.get(field),str) or not quota[field].strip():
            raise ValueError('额度回执缺少时间、来源或本任务预算依据：'+field)
    for model, cap in LIMITS.items():
        row=quota.get('models',{}).get(model)
        if not isinstance(row,dict) or not row.get('unit'):
            raise ValueError('缺少模型的真实额度及预算：'+model)
        for key in ('available','required'):
            value=row.get(key)
            if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:
                raise ValueError('额度和需求必须为非负有限数值')
        if row['required']<=0:raise ValueError('不能以零预算通过')
        if row['available']>=row['required']:
            return {'model':model,'min_seconds':5,'max_seconds':cap,'quota':quota}
    raise ValueError('两个模型额度均不足；停止制作并报告恢复条件')

def validate_profile(profile):
    if not isinstance(profile,dict):raise ValueError('必须先检查额度并锁定generation_profile')
    if profile!=select_profile(profile.get('quota')):raise ValueError('模型或上限与额度优先级决策不一致')
    return profile

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--quota',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    result=select_profile(json.loads(Path(a.quota).read_text()))
    Path(a.out).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'model':result['model'],'max_seconds':result['max_seconds']}))
if __name__=='__main__':main()
