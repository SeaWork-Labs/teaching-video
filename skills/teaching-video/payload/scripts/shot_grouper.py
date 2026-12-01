# -*- coding: utf-8 -*-
"""按顺序分组，单组5–M秒，M读取任务profile（30或15）。默认按场景分界，避免生成片内跨场景剪裁。
不截断超长镜头，不静默填充短尾，不压缩教学观察窗口。
"""
import math
from generation_profile import validate_profile, LIMITS
GROUP_CAP_SECONDS = 15

def _integer_boundaries(group, total_int):
    # 每个镜头至少一秒；剩余秒数按原时长比例分配，保持边界严格递增。
    n = len(group)
    if total_int < n:
        raise ValueError("镜头密度过高：整数秒不能容纳每镜至少一秒，请合并或重写")
    durations = [float(s["duration"]) for s in group]
    target = [d / sum(durations) * total_int for d in durations]
    allocated = [max(1, int(x)) for x in target]
    while sum(allocated) > total_int:
        eligible = [i for i in range(n) if allocated[i] > 1]
        i = max(eligible, key=lambda i: allocated[i] - target[i])
        allocated[i] -= 1
    while sum(allocated) < total_int:
        i = max(range(n), key=lambda i: target[i] - allocated[i])
        allocated[i] += 1
    bounds = [0]
    for d in allocated:
        bounds.append(bounds[-1] + d)
    return bounds

def group_shots(shots, cap=None, respect_scenes=True, profile=None):
    if profile is not None:
        validate_profile(profile)
        if cap is not None and cap != profile["max_seconds"]:
            raise ValueError("分组上限与已选模型不一致")
        cap = profile["max_seconds"]
    elif cap is None:
        cap = GROUP_CAP_SECONDS  # Offline utility default; production requires a quota profile.
    if cap not in (15, 30):
        raise ValueError("分组上限只能来自15秒或30秒档")
    if not shots:
        raise ValueError("镜头不能为空")
    seen = set()
    for s in shots:
        d = float(s["duration"])
        if not s.get("key") or s["key"] in seen:
            raise ValueError("镜头 key 必须非空且唯一")
        seen.add(s["key"])
        if not math.isfinite(d) or not 1 <= d <= cap:
            raise ValueError(f"镜头 {s['key']} 时长须为 1–{cap} 秒；先按语义合并或拆镜")
    # 动态规划找覆盖全部镜头的合法分组；优先减少调用数，再尽量填满前组。
    n = len(shots)
    best = {n: []}
    for i in range(n - 1, -1, -1):
        total = 0
        candidates = []
        for j in range(i, n):
            if respect_scenes and j > i and shots[j].get("scene_name", shots[j].get("scene")) != shots[i].get("scene_name", shots[i].get("scene")):
                break
            if j > i and shots[j].get("style_selection", {}).get("preset_id") != shots[i].get("style_selection", {}).get("preset_id"):
                break
            total += float(shots[j]["duration"])
            if total > cap + 1e-9:
                break
            if total >= 5 and j + 1 in best:
                candidates.append([shots[i:j+1]] + best[j+1])
        if candidates:
            best[i] = min(candidates, key=lambda gs: (len(gs), -sum(float(s['duration']) for s in gs[0])))
    if 0 not in best:
        raise ValueError(f"无法无损分为 5–{cap} 秒组：请重写短尾/场景衔接，禁止截断、凑空镜或换模型")
    result = []
    for i, group in enumerate(best[0], 1):
        total = sum(float(s["duration"]) for s in group)
        integer = int(math.floor(total + .5))
        result.append({"group_id": f"g{i}", "shots": group,
                       "total_duration": round(total, 6), "integer_seconds": integer,
                       "model": profile["model"] if profile else ("seedance_2.5" if cap == 30 else "seedance_2.0_fast"),
                       "max_seconds": cap, "boundaries": _integer_boundaries(group, integer)})
    return result
