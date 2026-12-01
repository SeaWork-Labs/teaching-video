# 数学交付合同 v1.2

使用共同delivery.schema.json；顶层subject=math。course.text保存题面或明确的知识范围，author可省略。未指定教材时edition可省略；不能虚构教材页码。用户明确的条件由locked_fields或input_resolutions保存。

每个数学video必须有math_design；语文video不携带此字段。四种type的placement依次是lesson_opening、concept_instruction、problem_solving、review_transfer；content_scope统一knowledge_scenario，text_selection可为空或保存实际采用题面，不受语文60字限制。

| math_design字段 | 内容 |
|---|---|
| learning_stage | introduction / explanation / problem_solving / review，与type一致 |
| curriculum_basis | positioning课程定位、prerequisites前置知识列表、source_ids实际来源、basis_note说明证据范围及受众设计 |
| core_question / learning_outcome | 有条件可思考的问题、可观察的学习结果 |
| entry_route / route_reason | observation / manipulation / counterexample / modeling / history / representation / retrieval及选择理由 |
| disclosure | show列表、withhold列表（可为空）、next_class_step；只有确实需要保留才填写withhold |
| math_claim_ids | 至少一项mathematical_fact或mathematical_derivation命题；所有数学真值与推导集中在claims，不复制两套 |
| representations | 所有承担数学关系的画面规格；至少一项，纯背景不用登记 |
| observation_windows | 需要观察、操作、比较或思考的镜头内区间；可为空，但须在timing审稿中解释当前脚本为何无需专门窗口 |

representation字段：id、shot_id、element_ids、kind、specification、invariants、rendering、verification。kind取objects/number/geometry/coordinate/data/model；element_ids只引用同镜头actions或overlays。specification含具体初态、过程、终态和必要参数，invariants明确哪些关系不可变。rendering取controlled_overlay/controlled_animation/verified_scene。verification写生成前的可执行制作约束，不声称实际看过画面。公式、精确数值和坐标用受控方式。

observation_window字段：shot_id、start、end、purpose、mode。秒数相对镜头，mode取silent（独立观察思考，不叠人声）或guided（可跟随操作引导，须在审稿中确认认知负荷）。窗口不越镜；模型只检查时间，是否留足仍须语义审核。

共同segment.coverage把教学重点关联到实际audio/actions/overlays/sound_cues。math_design给制作约束，不能替代实际入片元素。片段重点、命题、数学规格和验收必须一致。

Markdown增加数学教学设计与逐镜头规格，CSV保留原57列并追加学科、教学环节、讲解边界、数学命题、数学画面规格、观察窗口共6列。原有景别、视角、运镜、氛围、演唱、配乐、环境声、音效均保留。

ready需要六类语义审稿记录，ID按math-teaching-script命名。结构校验核对学科/类型/节点、数学引用、画面关联、窗口和审稿记录存在；它不验证定理、图形正确性或教学效果。下游能力适配按主Skill的工具参数和文件要求执行。
