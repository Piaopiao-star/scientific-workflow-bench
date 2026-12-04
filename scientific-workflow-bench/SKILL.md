---
name: scientific-workflow-bench
description: Generate a complete long scientific workflow benchmark first, then derive shorter workflow tasks from it. Every new task must ship in the official Harbor task format. A lead agent owns research, parent design, decomposition, delegation and decisions; each task owner delivers one runnable, scored, verified task. Includes executable solver-feedback-repair cycles and evidence-bound authoring experience reuse, with strict frozen-draft conformance. Works across natural sciences with valid alternatives and separate strong-model calibration. Not for merely solving an existing benchmark or summarizing literature.
---

# 科学流程题自动生成

**任意自然科学问题 → 调研论文与数据 → 本题领域说明 → 完整长流程题 → 拆出若干短流程题 → 各题实现、评分与实跑验收。** 默认以区分强模型的科研能力为设计目标，但只有真实模型比较与独立确认支持时，才称区分度已验证。主流程不要求先选学科配置，不假定某种数据、平台或模型。

默认按**主agent统筹＋一题一个负责子agent**组织：主agent负责调研、总体草案、派工与关键决策；单题负责人将该题细化并做到可运行、可评分、有实跑验收证据，交回主agent复核。先读[分工与逐题交接](references/orchestration.md)，使用其中的派工/决策/回报模板；[ST01交付案例](references/examples/st01-task-delivery.md)说明这种责任范围。

先读[长题先行与短题拆分](references/long-first-decomposition.md)：主控先形成完整长题及科学依赖图，再从其子流程拆题，分别标注`long_workflow`和`short_workflow`。短题记录父版本、操作映射、分区检查点及独立评分；长题仍端到端验收。旧草案标签不改变此生成顺序。

每道新题必须按[Harbor 任务格式与验收](references/harbor-task.md)实现并交付完整、可直接用 Harbor 加载的任务目录。立项时核对 Harbor 版本、目标后端和隔离环境，派工时写入交付契约。

每个owner必须[严格对照冻结草案](references/draft-fidelity.md)：逐项映射科学目标、入口/范围、必考操作、父子关系和评分，绑定草案版本/hash；不能因试解反馈自行改目标。

先识别当前角色：直接承接用户套题需求的是主控；收到指定task_id和派工单的是`task_owner`，只执行本题，不重新建立全局计划或再次把本题交给另一个owner。独立审查/solver按其限定任务执行，不进入主控循环。

## 开始与路由

1. 读取当前请求、项目状态、可用环境和预算。已有授权与边界持续有效，不逐阶段重复审批。无既定领域时，从用户目标提出候选，以科学意义、可得证据、可验证性和预算筛选。
2. 读 [详细 pipeline](references/pipeline.md)，从最早未完成且前置满足的阶段继续；已有草案先核对证据和可行性，不重写已确认目标。
3. 读[从研究生成领域说明](references/domain-adaptation.md)。由本题论文、数据与研究目标确定对象、单位、输入层级、判据和限制，写入 `domain-profile.json`。这是研究产物，不是领域注册表。
4. 以[原题能力锚](references/difficulty-anchors.md)对照输入粒度、证据依赖、歧义、混杂、不可辨识性和自由决策，填 `authoring/difficulty.md`。用户要求普通教学题时可改目标；不能用原题的旧低分替代强模型难度证据。
5. 需要完整草案示范时，先读[空间组学草案导读](references/spatial-draft-guide.md)，再按相关条目读取所附20类单步题与5类流程题全文。供出题/审稿agent学习结构、证据与难度设计；原文含未复核的后续实施备注，不作新题答案或验收证明。只有能帮助当前调查时才读其他示例：[基因组](references/domains/genomics.md)、[蛋白质组](references/domains/proteomics.md)、[单细胞](references/domains/single-cell.md)、[材料拉伸](references/domains/materials-tensile.md)。它们不是支持领域清单，引用的对象与参数都须对本题重新核验。
6. 新项目可用标准库脚本；`<SKILL_DIR>` 是本文件所在目录，路径含空格时加引号：

```bash
python3 "<SKILL_DIR>/scripts/init_project.py" "<OUTPUT_DIR>" --field "任意自然科学问题" --task-id "pilot-01"
# 完成调查、recipe及交付/评分定义后再检查；空框架会报告缺项
python3 "<SKILL_DIR>/scripts/check_project.py" "<OUTPUT_DIR>" --level draft
```

初始化只产生 `unresearched` 框架。agent 随后完成研究与填写，不让用户自己编领域配置。`--example` 显式复用历史示例，旧 `--profile` 只保留兼容。按[项目契约](references/contract.md)填配置与清单；脚本均使用标准库。

## 默认执行策略

- 主agent先调查并形成完整长题草案和任务板，再冻结拆分方案，给长题及派生短题逐题派工。未指定数量时默认一个长题及其有科学意义的短题构成的题组试点；用户明确限定范围时遵守该范围，不把“题数”静默换算成题组数。每个owner只负责一个task_id与版本，满足检查点前置的题可按共享配额并行。默认真实数据为主体；模拟/半合成控制标明其支持范围。
- 默认端到端：研究问题 → 论文与数据调查 → 本题领域说明及能力锚 → 长题concept与数据配对 → 完整长题recipe → 短题拆分及检查点契约 → 独立批评 → 各题实现 → 参考与评分 → 控制与隔离复跑 → 开发试解 → 冻结独立确认 → 归档与经验卡。确认预算或模型未定时继续前置工作，区分度保持待验证。
- 约束确定后自动推进。主控决定不合格数据候选的替换；owner 可按派工单预先批准的候选与来源角色选择，超出该范围先报主控。默认最多连续 5 个候选，保存淘汰理由。用户已授权实跑但未给数字预算时，主控按实际数据大小和指定执行环境记录保守上限并分配；明显超出已有授权的资源或收费调用才解决具体缺项。null 不是无限预算，不因缺少一个预算数字阻止已授权的小规模工作。
- 模型接口和预算可用时，每版本默认 3 次新上下文试解，只作运行与评分排错；初版后最多 3 轮修订，可配置。使用[自动循环](references/cycle-contract.md)执行solver、评分、judge、受限候选修复、控制、封存提交重评、fresh solver和经验蒸馏；命令adapter可自动推进，queue模式交给主控调用新上下文agent。这不是强模型标定面板。真正的比较按[强模型标定](references/strong-model-calibration.md)登记不同精确模型版本、共同预算、科研主终点、实用差异及独立确认设计；不自动启动大批收费调用。
- 用户要求提高难度或需分析满分现象时，读[科研决策深度与多解](references/decision-difficulty.md)。让关键科研决定进入有证据支持的评分，核验真实案例是否触发其后果。全满分、全失败、仅接口差异均不能证明所需区分度；允许合理多解与有依据的暂缓。
- 超预算由主控决定候选或预算调整；范围冻结前可明确重设计。冻结后改变输入层级、删步骤或下采样，必须新版本重新验收，不能保留“全量完成”声明。
- 主agent用可用子agent工具派发完整单题任务；owner可用临时助手，但保留该题从设计、实现到实跑交付的责任。主控处理跨题来源、范围/评分政策和资源决策并接收验收。独立复核与solver另外分离，不向solver提供私有答案或历史试解。无多agent工具时按角色串行；本规则不自动创建用户侧新聊天。
- 遵守用户指定执行位置；本用户指定lab-dev时，大数据下载、处理和科学实跑在核实的远程目录进行，本地仅留代码和轻量证据。主agent分配总资源与每题份额，连接或配额未核实不自动改在本机处理。

## 不变量

- 从论文具体图表或结果追到问题、方法、输入及观测单位，登记改编。论文结论不是本题硬编码答案。允许负结果、未知、不可辨识性和有依据的不同路线。
- 长题保留相互依赖的科学判断和真实交接；短题是该长题可独立评价的科学子流程，可以有多个操作。题型不由命令数或固定步数决定。给定检查点明确列为已提供能力；长题本次上游不得由短题标准答案代替，短题成绩不拼成长题成绩。
- train/validation 按原研究、实体及派生谱系隔离；切片、改名、下采样不产生独立来源。共用参考库可声明，评测案例不可共享。单位、测量通道和表示分支也要双向覆盖；必要的可逆单位重表达须保留真实物理量和原来源，不能算新增试件。开发验证不充当最终盲测。
- 公开对象键、单位、缺失值、容差、等价答案、必交材料与硬要求。评分器使用同一契约；字段布局不能成为未公开考点。必需输出通常是包含关系，合法额外文件不能引起失分。
- 参考解一致性、交叉实现、模拟标签、独立实验真值、专家审阅分别记账。自动检查通过不等于科学审阅完成。
- 至少实测空交付、针对关键错误、等价正确、复制旧答案四类控制；补充领域特有错误。关键错答必须触发公开关键条件失败或有效拒绝，仅略降总分不算验收通过。
- fresh replay 核对输入、代码、实际输出文件及源码交付；成功run填写output_root和output_sha256，不能只给自报文件名。exit 0 不证明交付完整。资源限制和隔离要实际探测，区分地址空间、RSS及整进程树口径；提示“不要读答案”不构成沙箱。详见 [运行证据与故障处理](references/runtime-evidence.md)。
- 试解基础设施故障和科学错误分开。评分器修复后封存原提交重评，保留新旧版本；不冒充新作答。改题增加有意义的证据依赖，不以答错率为唯一目标。
- 开发反馈可改下一版本；最终盲测不得用于挑题、调阈值或改答案。被查看结果的材料降为开发数据。

## 执行自动闭环

题目已有公共材料、评分/控制入口及已冻结草案后，主控按[循环契约](references/cycle-contract.md)填写每题cycle配置、草案对照矩阵、family绑定、角色adapter、修复文件白名单和有限预算。`run_cycle.py`保存各轮提交、score、judge、修复差异、控制、重评、经验检索及模型回执；调用超时/中断不冒充模型答错，也不自动重复未知调用。

自动修复只在候选副本中落实原草案；改科学目标、范围、输入层级、阈值或长短切分时返回主控决策并先改草案版本。源题、草案、family和验收控制保持冻结。候选通过控制和试解后仍交主控接收、更新题版本及重新验收，不把循环终态当正式科学通过。长题和短题各自执行，题组顺序及数据独立性规则不变。

## 交付

先完成[Harbor 发行门槛](references/harbor-task.md#发行门槛)，在最终待交付目录上运行官方 lint、Oracle 和 Nop，并把日志与任务内容锁交回主控。缺项时标记 Harbor 验收未完成，保留草案或开发产物。

按 [评分、验收与试解规范](references/evaluation.md) 实跑，然后检查记录一致性：

```bash
python3 "<SKILL_DIR>/scripts/check_project.py" "<OUTPUT_DIR>" --level build
python3 "<SKILL_DIR>/scripts/check_project.py" "<OUTPUT_DIR>" --level release --json "<CHECK_REPORT>"
python3 "<SKILL_DIR>/scripts/package_release.py" "<OUTPUT_DIR>" --output "<RELEASE_DIR>"
```

上述项目检查和归档用于科研证据。最终交付还必须包含已验收的 Harbor 目录。release 要有两侧数据审计、参考、独立核对、控制、隔离、发行解包复跑证据。先按白名单制作临时 staging 并解包验证，写证据后再正式打包。脚本不执行科学实验，出题 agent 必须提供真实运行记录。

题组另运行`check_family.py <CAMPAIGN_DIR> --level design`及`--level build`，核对父子绑定、图映射、切入检查点和家族暴露记录，见[题组机器契约](references/workflow-family-contract.md)。同源父子题不算新增独立科学样本，模型的仅长题、仅短题、先短后长条件分别报告。

难题目标另按[难度记录契约](references/difficulty-contract.md)填 `authoring/difficulty.json`，执行：

```bash
python3 "<SKILL_DIR>/scripts/check_difficulty.py" --project "<OUTPUT_DIR>" --level design
python3 "<SKILL_DIR>/scripts/check_difficulty.py" --project "<OUTPUT_DIR>" --level admission --output "<DIFFICULTY_REPORT>"
```

该脚本核对记录、文件及判定条件，输出 `record_gate_passed`，不认证科学或统计真实性。旧项目仍能计算发行；缺少真实面板、科学审阅或独立确认时，不能进入“区分度已确认”的难题集。单题候选与整套benchmark的确认分开，不能要求每题都产生显著差距。

交付领域覆盖、详细草案、数据与操作配对、公开题包、维护者参考/评分、环境、验收及局限。计算验收、独立来源验证、agent 标定、科学审阅、正式通过分别报告；未做保持 pending，不杜撰综合分或通过线。安装或结构检查不代表该领域已经科学验证。

在已授权执行位置生成归档；对外发布、仓库操作、远程资源和收费调用不由skill扩大授权。项目经验写authoring/experience.md；自动循环将有证据的经验卡追加到明确的维护者库，后续出题阶段按关键词/能力检索并保存注入回执，见[经验库](references/experience-library.md)。经验不进入solver或最终盲测，不自动改Codex全局记忆、原草案或skill。背景见 [来源及方法映射](references/provenance.md)。
