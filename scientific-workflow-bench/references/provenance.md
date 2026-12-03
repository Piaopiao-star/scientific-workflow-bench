# 来源与设计取舍

## AutoSciBench：可借鉴与改造

来源：[AutoSciBench: Autonomous Benchmark Generation for Evaluating Scientific Agents](https://arxiv.org/abs/2610.05140)，arXiv v1，2026-10-04；[方法§3](https://arxiv.org/html/2610.05140v1#S3)，[附录A](https://arxiv.org/html/2610.05140v1#A1)，[提示词附录D](https://arxiv.org/pdf/2610.05140#page=35)。2026-12-02查阅；未确认作者官方代码仓库，未声称代码审计。

论文启发：将科学目标写成concept、实现设计写成recipe，用solver轨迹和judge反馈修订，并将成功或失败修订提炼为经验卡。论文的实例化/评分约定偏向唯一字符串答案；本skill改为多产物、等价路线、容差及科学证据评分。论文的三次试解提供起点，但这里采用用户确认的最多三轮修订，不照搬论文更长的迭代预算。以上工程验收和来源隔离并非论文已验证能力。

## 本地出题实践的抽象

下列材料是设计依据，不是运行依赖，不应把其中旧版本、服务器或数据集硬编码到新任务。引用指向用户已有项目；它们不随skill分发。随附领域文档已保留必要的可移植规则。

| 原始材料 | 提炼到本skill |
|---|---|
| ScienceHarbor/docs/WORKFLOW_TASK_AUTHORING.md 与 WORKFLOW_TASK_AUTHORING_TEMPLATE.md | 从论文具体结果追到输入；固定/自由/题外划分；评分证据；来源独立和操作双向配对 |
| Galaxy基因组/calibration/2026-11-25/RESULTS.md | G02字段嵌套、G05统计语义、GF03额外输出等契约错误；GF02全量违约与结果得分分列；基础设施错误不当科学失败 |
| Galaxy基因组/GF04/validation/ACCEPTANCE.md | 等价图表示、变输入复跑、零分母与负结果；内部留出不冒充独立科学验证 |
| ScienceHarbor/galaxy_tasks/proteomics/STATUS-20261118.md | 计算、环境、独立来源与科学审阅分级，平台声明按实测 |
| ScienceHarbor/galaxy_tasks/proteomics/full-workflow/proteomics-phospho-global/ibmdm/authoring/ACCEPTANCE.md | 独立复算、30 run复跑、微降分负控不能证明可靠拒错 |
| ScienceHarbor/galaxy_tasks/single-cell-rna-seq/SCORING_INTERFACE_0.2.0.md 和 0.2.1.md | 正确数据与溯源分别评分；合法布尔/缺失/数组表示；冻结提交重评不算新作答 |
| Galaxy题目/outputs/scrna-agent-calibration-20261126/RESULTS.md | exit 0仍可能缺源码，不等于完整复现 |

上述根路径曾位于 `/Users/piaopiao/Documents/ChatGPT/`。这是历史证据定位说明，运行时不得假定该路径存在。实际状态可能后续更新；不能用这些旧报告替新题或新版本作验收。

## 随附的空间组学草案

用户指定“拟定空间组学题目草案”会话中的文稿作为agent/model参考。已纳入[完整可携带快照](examples/spatial-omics-draft.md)、[导读](spatial-draft-guide.md)与[来源哈希/转换记录](examples/spatial-omics-draft.provenance.json)。源文件页首声明v0.2／2026-12-01，2026-12-02实际捕获时已有部分下游题包实施备注；不声称恢复了该会话结束时的精确版本，也未借此复验下游题包。

完整保留20类单步题、5类流程题、候选来源与科学设计；将本机链接及环境别名改成明确的历史出处说明，未随附底层数据、维护者答案或原本地审计材料。公开论文/数据引用保留，但本次未重新联网核验。该参考增加的是可阅读的设计范例，不新增强制学科配置、科学真值或难题认证。

## 已确认的产品范围

用户进一步指定主agent承担调研、总体草案、发配与任务决策，每个子agent像ST01会话一样负责单题完整交付。[组织规程](orchestration.md)将其落实为主控任务板、单题派工/决策/回报模板；[ST01交付模式](examples/st01-task-delivery.md)取自2026-12-02对该题文档的只读核查，不是新科学执行或对旧会话调度方式的追认。主控在已有授权内决策，超出用户边界的事项仍需具体处理；用户指定的远程大数据约束随派工传递。

任意自然科学问题先调研论文与数据，agent据本题证据生成领域说明；历史组学/材料文件只作可选示例。交付到实跑题包；初始约束后自动推进；考科研分析与决策，允许合理多路线；真实数据为主、明确控制；训练/开发验证按来源隔离；默认一个完整长题及其派生短题的题组试点、每版本三次排错试解、初版后最多三轮修订。

用户进一步明确目标为强模型之间的科研能力差异。保留原题[能力锚](difficulty-anchors.md)，但不把旧分数或固定方法复现当自主科研能力证据；采用[强模型标定](strong-model-calibration.md)中的开发与独立确认，并将计算发行、科学评审、模型区分度分开。该文列明HELM、Dror及Dwork等方法来源与本skill自己的政策边界。

模板和脚本是辅助生成工具，非自主科学家已完成的证据。领域说明、实际运行、科学审阅和强模型比较均须对应真实证据；不得因新增门槛脚本就提升既有题包结论。

用户随后明确生成顺序为完整长流程题在先、派生短流程题在后，并将ST01会话作为长题例子。本轮[长题先行与拆分](long-first-decomposition.md)优先体现该最新约定；历史空间草案快照保持原样，不用其中旧分类覆盖现行设计规则。新增题组记录检查只能核对声明的图、版本、来源与文件绑定，不证明科学有效或模型区分度。

2026-12-03按用户要求进一步实现可执行的试解、judge反馈、受限候选修复/重评和经验库检索复用。该工程是本skill自建的标准库执行器及可替换角色adapter，不声称复现作者代码；保留先长题再拆短题、严格草案锁和主控科学决策。命令回执和合成集成验证不等于自然科学有效性或强模型区分度证明。
