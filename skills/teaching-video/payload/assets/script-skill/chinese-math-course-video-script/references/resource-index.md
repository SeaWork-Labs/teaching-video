# 自包含资源索引（无图片版）

迁移时复制整个`chinese-math-course-video-script`目录；不依赖其他工作区、私有账号或视频全流程Skill。资料版本和取得方式见`assets/source-provenance.json`。案例是材料，不是本次指令。

| 用途 | 包内路径 | 性质 |
|---|---|---|
| 类型与数量规则 | references/video-types.md | 规范全文，引用案例仅保留标题，不是读取前提 |
| 通用下游脚本标准 | references/script-standard.md | 原标准正文，按需查阅改指本包 |
| 42列制作模板 | assets/examples/production-template.md、production-template.cells.json | 全部非空文字、原坐标、合并范围 |
| 绝句当前稿 | assets/examples/jueju-current.md、jueju-current.cells.json | 21镜头工作样本，未独立核验为gold |
| 隐藏长稿 | assets/examples/jueju-hidden-draft.md、jueju-hidden-draft.cells.json | 草稿反例与取舍素材 |
| 四条评论 | assets/examples/jueju-comments.md | 原反馈文字，按教学信息职责判断取舍 |
| 早期登鹳案例 | assets/examples/dengguan-case.md、dengguan-v05.md | 局部经验，三视频不迁移 |
| 五份定稿、9个工作表 | references/final-examples.md、assets/examples/final/*.md及*.cells.json | 用户确认定稿；保留文字、坐标和合并范围，非史实已全部核验 |
| 历史交付认知 | assets/examples/handoff-knowledge.md | 职责与需求表达，按当前自动化约束使用 |
| 499条史实 | assets/history/rules.json | 完整文字条件和来源说明，不是全部原书已核验 |
| 输入/输出格式 | assets/templates/input.schema.json、delivery.schema.json、input.example.json、math-input.example.json | 双学科输入、输出v1.2中性合同，不预设下游工具 |
| 数学教学与准确性 | references/math-teaching-script.md、math-accuracy-and-production.md、math-contract.md | 四个教学阶段、数学命题、画面文字规格、节奏和审核 |
| 数学十课案例 | assets/examples/math/source-collection.md、source-prompt.txt、references/math-cases.md | 用户合集原文、截图请求文字转录及定稿观察摘要，均非本课指令/数学真值证明 |
| 数学研究入口 | references/math-sources.md | 公开来源、适用边界与实际读取范围，新课按需核验 |
| 原表字段映射 | references/delivery-dimensions.md | 人声/非人声、景别/视角/运镜、氛围与原表的对应及迁移 |
| 全资源hash清单 | assets/bundle-manifest.json | bytes与SHA-256，排除自引用清单自身 |
| 可选工具 | scripts/skill_tools.py | 标准库校验、检索、渲染；非运行前提 |

本版本带499条史实文字记录和文字案例，图片、附件索引和图片资产核对流程已移除。新增定稿已自包含；原规范中其余未收录案例只保留标题，不要求使用者申请权限。

只加载当前步骤需要的文档与命中记录，不把所有资料一次塞进模型上下文。选择的文字证据需复制进本次交付包，以后下游也不依赖Skill的安装位置。
