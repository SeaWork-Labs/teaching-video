# 中性下游合同 v1.2（text_only配置）

机器格式为`assets/templates/delivery.schema.json`。这是本Skill定义的交付合同，并非视频组既有接口的复刻。交付物需由AI无损转换到下游实际合同，并验证映射；当前未提供下游接口时仍可输出中性包。

## 文件

```text
<本次交付包>/
├── delivery.json
├── 脚本.md
├── 镜头表.csv
├── audit.json
├── evidence/          # 实际来源摘录，必要的作品原文
└── references/        # 实际使用的文字史实记录摘录
```

文件清单为delivery.files，包含所有实际文字证据、Markdown、CSV、audit的相对路径、字节数、SHA-256；为避免自引用，delivery.json不把自己纳入清单。传输制品整体另由运行环境计算SHA。

`ready`必须含非空videos、完成audit、零阻断问题及全部引用的真实文件。`blocked`仍使用同一顶层结构，含failures、恢复要求、已完成工作；不可把未完成的镜头当成可制作终稿。

## 顶层对象

| 字段 | 功能 |
|---|---|
| schema_version | 固定1.2；在保留下游兼容字段的前提下，脚本视频对象新增内容—时长规划字段 |
| subject | chinese / math / english / physics / chemistry / biology / science / geography，一个交付包一个主学科 |
| status | ready / blocked |
| course | course_id、title、text、teaching_goals、locked_fields；author对语文必填，数学可省略；grade/edition有依据才填 |
| decisions | input_resolutions、clarifications真实问答、type_reason、exceptions、research_scope、downstream_compatibility；详见输入合同 |
| sources | 原文摘录、定位、来源性质、snapshot_path、是否真正查阅 |
| claims | 命题类型、statement、scope、source_ids、证据支持说明、uncertainty |
| assets | characters、scenes、props |
| videos | 独立功能、节点、内容—时长规划、片段、镜头和验收要求 |
| audit | 审稿方式、轮次、结构检查与语义检查、剩余问题 |
| failures | 原因、自动恢复尝试与resume_requirements |
| files | 此包真实文件的路径/bytes/SHA |

## 镜头与时序

shot包含id、segment_id、duration_seconds、timing_status、visual、camera、atmosphere、character_ids、scene_id、prop_ids、claim_ids、reference_files、audio、sound_cues、actions、overlays、transition与acceptance。

- camera：framing（景别及变化）、angle（视角及观察主体）、movement（运镜方向、起止、静止也明确写出）。与visual分开填写，不用整段画面描述重复填充。关键运镜与人声的同步细节仍写入actions和anchor。
- atmosphere：该镜头的情绪与节奏要求，并说明可见/可听的实现方式。场景的客观空间描述留在scene；同一地点不同镜头可以有不同氛围。
- audio：id、channel（narration/dialogue/monologue/singing）、speaker_id、addressee_ids、text、performance、start/end、claim_ids。旁白speaker_id为narrator；人物声音与演唱须关联character。character_ids也可包含仅出声的角色，visual/performance须说明其不入画。text只含实际台词或歌词，performance放说唱方式、情绪、节奏、换气等提示。演唱必须有分句与估时依据，不能用五字/秒替代旋律规划；原话/演绎性质由claim标明。
- sound_cues：每项含id、kind（music/ambience/sfx）、description、start/end、anchor、mix、continuity、claim_ids。分别表示配乐、环境声、离散音效；不含台词或歌词，不派生字幕。mix写清前景/背景、与人声的强弱关系及淡入淡出；continuity写明本镜结束或与哪个相邻镜头的声音衔接。跨镜头声音按镜头拆分计时，不能越界。现代配乐设计claim_ids可为[]；宣称历史曲调、乐器或发声方式时关联证据。无非人声设计用[]。
- actions：id、description、start/end、mode（sequential/parallel）、anchor。关键动作绑定实际说到的短句或镜头时间。
- overlays：id、text、purpose、start/end、anchor、claim_ids。片名、课题和章节标题的purpose统一为title，供后期采用居中大字；英语重点词为key_word，普通说明保持其原用途。它是额外贴片；普通跟读字幕由audio.text派生，不制造两套台词。
- anchor：audio_id、quote、edge（start/end）、occurrence；没有声音时audio_id为空、quote为空，以时间锚点为准。重复短语必须指定第几次出现。
- transition：from_shot_id、time_change、spatial_continuity、character_state、prop_state。首镜头from_shot_id为空。跨时空时写清变化。
- acceptance：must_achieve、unacceptable、flexible；不可只写“唯美、大气”。

秒数都是镜头内相对值，duration累计成视频时长；声音/动作/贴片必须落在镜头范围内。背景配乐和环境声可以与人声并行；本合同人声按顺序编排，不支持未经说明的多轨合唱或重叠对白。下游按narration/角色台词分流，旁白独立生成后按位置加入，角色台词随视频生成；估时不能冒充实测。sound_cues也可以作为coverage的可听元素，但配乐气氛不能替代本应讲清的事实和核心知识。

segment包含description、teaching_focus、coverage。coverage将每条重点原文映射到具体shot_id和声音/动作/贴片ID，说明可观察判断标准，不能仅标“已覆盖”。

video额外包含content_scope、text_selection、`duration_spec` 和 `capacity_plan`。语文演绎标full_text、excerpt_preview或knowledge_scenario并给出实际选用文本；生平/背景标not_applicable。数学标knowledge_scenario并附[math_design](math-contract.md)，不套语文60字规则。英语及科学/地理使用 lesson_intro / lesson_explanation / lesson_problem / lesson_review，对应 lesson_opening / concept_instruction / problem_solving / review_transfer；content_scope=knowledge_scenario，不填写math_design，详见[多学科编剧与审核](multisubject-teaching-script.md)。

`duration_spec` 保存 query 的 `raw_request`、上下限、规划值、精确/区间/近似/Agent设计模式和来源。`target_duration_seconds` 保留为兼容字段，等于规划值；下游可以据此累计镜头，但不得据此推断用户没有提出的精确时长。

`capacity_plan` 必须说明本视频的学习负荷、必须覆盖的要点及深度、要点所属片段、被延后/省略的内容、节奏策略和每段时间预算。时间预算至少拆出 `speech_seconds`、`observation_seconds`、`action_pause_seconds` 并说明理由；它表达内容容量和教学节奏的设计依据，不是为了把秒数机械占满。`fit_status` 为 `duration_mismatch` 时必须返回 `blocked` 或继续修订，不能标记 `ready`。

镜头总时长既要落在用户时长区间（若有），也要与片段预算和学习负荷相符。超出时先收窄范围、合并要点或降低非核心深度；偏短时补充有教学功能的解释、典型例子、演示或观察。重复背景、空泛总结、无关对白和拖慢镜头不构成合格补足；五字/秒只作口播结构估算。

## 物料

所有物料有id、description、claim_ids、rule_ids、reference_files。角色额外含person_id、name、dynasty、period、identity、age、appearance、wardrobe、voice；场景含dynasty、period、region、interior_exterior、season、time_of_day、lighting、architecture、landscape、flora_fauna、spatial_layout；道具含category、form、scale、use。

年龄等不能核定时用“成年，精确年龄未采用”，不虚构数字。无关类别用明确的“不入镜/无”，不得让必需字段空白。reference_files只允许文字史实摘录，未采用时为[]，不等待图片资产补齐。files.kind不允许reference_image。必要形制仍须文字依据或缩小表达范围。本版本不接收图片交付，不执行图片核对。

## 审核与下游回执

audit记录number、severity（blocking/major/minor）、location、issue、evidence、fix、status。ready时所有blocking/major必须解决；minor若不影响制作和认知可明确接受，不能偷改严重度。

每个视频的审核记录必须包含`<video_id>_capacity_pacing`：核对内容要点、详略深度、片段时间预算、口播/观察/操作留白与目标时长是否相称，并给出具体定位和证据。

下游回执记录package_id、schema_version、工具任务标识、文件路径及实际时长；生成成功后按主流程登记并合成。脚本自审记录与工具执行结果分别保存。

## 版本迁移

v1.2保留v1.1所有镜头/声音维度；新增必填subject、decisions.clarifications、数学类型/数学设计，以及每视频必填的`duration_spec`和`capacity_plan`。语文v1.1迁移时明确subject=chinese，按真实记录补clarifications（无询问时[]），补齐内容—时长规划并重导出；数学按本版合同编写。v1.0还须补camera、atmosphere、sound_cues与singing映射，不能只改版本号。

CSV保留原57列顺序，追加学科、教学环节、讲解边界、数学命题、数学画面规格、观察窗口，总计63列；语文不适用的数学列为空。旧包保留原版本；没有真实v1.2下游联调时不得标tested。
