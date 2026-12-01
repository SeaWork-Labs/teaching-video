# 交付维度与原表映射（v1.2）

交付主层级为课程→视频→片段→镜头，人物/场景/道具、证据和审核独立关联。教学重点通过coverage落到具体可见/可听元素。以下列坐标适用于本次新增定稿的共同模板；遇到新增列以实际表头为准，不能按固定列号盲拷。

| 原表维度 | v1.2字段 | 迁移要求 |
|---|---|---|
| A视频名称、B片段、C内容描述 | videos、segments | 合并格按范围解读，重复内容去重；语文每课1—2个，数学按任务组织 |
| D教学重点 | segment.teaching_focus / coverage | 每条重点关联shot_id及元素ID，说明观察标准；不能只写在备注里 |
| 时长与内容容量 | video.duration_spec / video.capacity_plan | 保存query的时长原值、区间、规划值和来源；按学习落点决定要点深度、片段预算、口播/观察/操作停顿和留白，不用重复内容或加速口播占时 |
| E分镜序号 | shot.id | 原序号可留在研究定位中，交付ID须全包唯一 |
| F分镜图 | 不交付图片 | 由下游生成，本版提供文字需求 |
| G画面 | shot.visual / camera / actions / atmosphere | 画面主体与事件、景别/视角/运镜、关键动作和氛围分开，保持互相一致 |
| H旁白、I独白、J对白 | audio，按channel区分 | text只留入片原字；说话者、受话者、表演提示独立；旁白为narrator |
| 原声栏中的演唱 | audio.channel=singing | 歌词留在text，画外/入画、分句、节奏、拖腔和换气放performance；关联角色ID |
| 原画面/声栏中的配乐、环境声、音效 | sound_cues | kind=music/ambience/sfx；起止、锚点、混音、衔接独立；无设计时[] |
| K贴片文案 | overlays | 额外信息标签；跟读字幕由人声原文派生，避免两套文字 |
| L:Q人物身份、年龄、服饰及依据 | assets.characters | 按人物和时期建版本；“同上”解析后引用明确ID；图片依据改为可支持的文字依据 |
| R神态、S体态 | actions / audio.performance / character.appearance | 本镜的表情姿势写动作，声音表演写performance；长期体貌写appearance |
| T景别 | camera.framing / angle / movement | 景别、视角、运动分别明确；静止也写明；关键运动在actions中绑定时序 |
| U光线、V内外、W季节、X氛围 | scene.lighting / interior_exterior / season，shot.atmosphere | 客观场景与本镜情绪分离；光线和时段不互相替代 |
| Y:AD建筑、山水、动植物及依据 | assets.scenes | 描述形制、地域、物种、空间关系，关联文字证据 |
| AE:AP六类道具及依据 | assets.props | category为transport/daily/stationery/production/decoration/other；含形制、比例、用途 |
| 新增机器交接信息 | start/end、anchor、transition、claims、acceptance | 明确镜头内时间、锚点、连续性、来源支持和允许变化范围 |

## 声音填写示例

下面仅展示镜头局部字段，不是完整课程或史实证明。两项时间均为本镜相对秒数；角色、证据及相应audio必须在完整包中存在。

```json
{
  "camera": {"framing": "近景", "angle": "贴近水面的平视", "movement": "沿既定方向缓慢横移，末尾停稳"},
  "atmosphere": "轻快但从容；用缓慢游动和稀疏伴奏保留观察时间",
  "audio": [{
    "id": "v1-s1-vocal", "channel": "singing", "speaker_id": "singer-1",
    "addressee_ids": [], "text": "鱼戏莲叶间",
    "performance": "画外独唱，不入画；约60拍/分钟，五字分两小节，末字延长并留换气",
    "start": 1, "end": 9, "claim_ids": ["claim-text"]
  }],
  "sound_cues": [{
    "id": "v1-s1-music", "kind": "music", "description": "稀疏、轻柔的拨弦伴奏，不附加歌词",
    "start": 0, "end": 10,
    "anchor": {"audio_id": "", "quote": "", "edge": "start", "occurrence": 1},
    "mix": "背景低于歌声；开头淡入，句间不突然增响",
    "continuity": "本镜结束淡出，不跨镜头", "claim_ids": []
  }]
}
```

不要把“古琴音乐起”“只出现声音”“语气激昂”等指令放入人声text。不自动添加合唱或对白重叠；需要复杂混音时先明确下游能力与合同扩展。引用曲名或写“汉代乐曲”时仍要说明来源与可用性；本Skill不提供音频资产，也不验证实际旋律和录音。

## v1.0迁移与导出

从旧稿的visual、动作和场景中提取camera与atmosphere；从画面/声栏提取sound_cues，把演唱改为singing。原稿没有说明的字段由AI作明确设计并记录为默认值，不能声称原稿已规定。sound_cues=[]只表示确认不设计非人声，不表示忽略旧稿的音乐说明。

v1.1的57列完整保留：演唱/配乐/环境声/音效独立，景别、视角、运镜独立，氛围读取shot.atmosphere。v1.2再加学科、教学环节、讲解边界、数学命题、数学画面规格、观察窗口6列，共63列。

迁移时明确subject，补真实clarifications和输入决定依据；数学补math_design；每个视频补`duration_spec`和`capacity_plan`，其中`target_duration_seconds`保持与规划值一致。设置schema_version=1.2，重生成Markdown/CSV/audit和文件清单，再运行validate及内容审稿。CSV不是原表的列序号副本，下游按字段含义映射并验证。数学规范见[数学数据合同](math-contract.md)。
