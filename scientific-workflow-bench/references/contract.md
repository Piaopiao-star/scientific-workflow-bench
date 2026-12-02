# 项目契约与机器检查（schema_version = 1）

一个项目目录是一道长流程题或派生短流程题及其 train / validation 两个实例。先有完整长题，再从其科学子流程拆短题；各题独立项目，由campaign根的workflow-family.json关联，见[题组机器契约](workflow-family-contract.md)。所有路径相对项目根；JSON 使用 UTF-8。脚本只做结构、绑定和交付检查，不计算科学分数，不执行参考解，不证明来源独立性或科学正确。

## 文件布局

```text
project/
  config.json                 本次预算、模式及重试上限
  task.json                   本契约的唯一机器清单
  domain-profile.json         由本题论文/数据调查生成的领域说明
  authoring/concept.md         研究问题及能力概念
  authoring/recipe.md          数据、题面、答案和验收设计
  authoring/source-ledger.md   文献/数据身份与证据
  authoring/coverage.md        训练验证双向能力映射
  authoring/review.md          独立科学审阅量表与状态
  authoring/acceptance.md      实际验收及局限
  authoring/experience.md      本项目经验卡，不修改全局记忆
  public/instruction.md       题面及可见评分契约
  public/input/train/         训练实例材料
  public/input/validation/    开发验证材料，使用时只挂载当前分区
  private/                   reference、评分器、私有标签和控制提交
  evidence/                  输入锁、执行记录、评分及复跑证据
```

`public_files` 表示允许进入 agent 发行包的文件池，**不表示同一试次能看到全部文件**。执行器按 instance 只提供对应输入；维护者包不得挂给 solver。最终盲测不是这份公开开发验证包，另建受保护项目并记录生命周期。

## config.json

`schema_version: 1`；`mode: full|draft|build|validate|resume`；`budget` 下为 `cpu_threads,memory_gb,wall_hours,download_gb,storage_gb,model_calls`，均为正数或 null。null 表示未决定，不等于无限授权；零 model_calls 可显式禁用模型试解，零 download_gb 可声明禁止下载。`solver` 包含 `enabled: auto|true|false`、`trials_per_version:3`、`max_revision_rounds:3`。后者是初版之后最多修订三轮，不包括初版。预算通过会话已有约束、可用环境和用户提供信息填入；缺失时可调研和设计，重计算前解决具体缺项。`max_candidate_attempts:5` 是连续候选不可行的默认上限，可配置；达到上限保存失败与下一步，不循环烧预算。

新模板的`benchmark_goal: strong_model_discrimination`是设计目标，不是已验证状态；`solver.purpose: development_smoke_test`说明默认3次只供排错。强模型面板、预算、科研主终点、协议和独立确认放在`authoring/difficulty.json`，遵循[独立难度契约](difficulty-contract.md)。这些新增字段不破坏旧schema_version 1计算发行，也不自动启动收费调用。

## task.json 核心字段

- 新项目`task_kind: long_workflow|short_workflow`；短题`parent_workflow`绑定父task_id、version和task_json_sha256，长题该项为null。旧项目缺字段时仍可按旧契约检查，但题型/父子关系未登记，不因旧检查通过获得题组验收。
- `task_id` 非空，`version` 非空，`scientific_field` 非空；`stage: draft|built|computationally_verified`。stage 只记录进度，检查器不会自动提升状态。
- `sources[]`: `{id, uri, study_id, lineage_group, entity_ids:[], split:"train"|"validation"|"shared_reference", kind:"real"|"semi_synthetic"|"synthetic"|"reference", identity_verified:bool, evidence:[path]}`。独立实验案例使用不同研究和来源谱系；同一来源实体与派生物不能跨分区。shared_reference 仅用于公开工具参考库/仪器规范等非评测案例，不是共享研究样本的豁免。脚本检查标识冲突，真实身份核验需 evidence 支持。
- `operations[]`: `{id, capability, input_type, required:bool, allowed_methods:[]}`。不强制两个分区算法/版本相同；比较能力和输入类型，另在 coverage.md 解释方法兼容性。
- `instances.train` 和 `.validation`: `{source_ids:[], operation_ids:[], input_layer, scope}`。引用实际来源；两侧 required operation 集合均覆盖任务所有必考操作。可选分支在 recipe / coverage 声明对应和最低交付。
- `public_files[]`: `{path, sha256, role:"instruction"|"input"|"reference", split:"both"|"train"|"validation", source_id:null|string}`。路径必须在 public/；input 必须有 source_id、分区一致；运行时提供对应分区。shared_reference 数据使用 role=reference。sha256 是本地文件实际 SHA-256，不写预期值。
- `private_files[]`: `{path, sha256, role}`。路径限 private/、authoring/、evidence/，不存在于 public/。metadata 三文件 `config.json,task.json,domain-profile.json` 由维护者发行自动加入；其他文件全部须列入白名单。不要包含密钥、凭据或宿主机配置。
- 私有控制环境可以原样复用公开输入：对应 `private_files[]` 条目须设 `role:"public_input_copy"`、`public_origin` 为当前 `public_files` 中 `role:"input"` 条目的确切 `path`，并填写非空 `copy_reason`。build/release 核对副本与来源的声明哈希及实际文件哈希全部相同；合法条目才逐条豁免公开/私有内容重叠。变换后内容不同的文件不是此类原样副本。未标记副本、错误来源/角色/哈希仍拒绝；同哈希的其他私有条目不会连带豁免。此规则不豁免参考实现、评分器或答案泄漏，路径和分区规则照常适用。
- `deliverables[]`: `{id, path, format, required:bool, fields:[], semantics, tolerance, equivalence}`。path 是提交根内的相对路径，允许声明目录（format=directory）；必需输出是包含关系，除非有科学理由并公开声明，不能禁止合法额外产物。
- `rubric[]`: `{id, requirement, deliverable_ids:[], max_points, evidence_basis, acceptance, equivalent_answers}`。max_points 非负；不限定总分 100 或自动/科学比例；科学审阅与自动分分别记账。evidence_basis 明确独立真值、可重算事实、交叉实现、模拟标签或主观审阅。
- `critical_requirements[]`: `{id, description, verification, rubric_ids:[]}`。标明全量处理、身份、单位、独立性、必需证据等硬要求；不能靠总体高分掩盖关键违约。硬要求必须在题面公开，不准隐藏评分政策。
- `runs[]`: `{id, kind:"reference"|"replay"|"solver", split:"train"|"validation", exit_code, evidence:[path], input_sha256:{path:hash}, code_sha256:{path:hash}, output_root, output_sha256:{path:hash}, output_paths:[], required_output_paths:[]}`。output_paths / required_output_paths / output_sha256 的键是该次 fresh 输出根内的相对文件路径，必须包含全部必需产物及可复跑源码（若题面要求）。`output_root` 是项目内保存实际产物的目录，位于 `evidence/` 或 `private/`，建议 `evidence/outputs/<run-id>/`；不能指向宿主临时目录、public/、符号链接或目录外路径。成功运行在 build/release 时必须有实际目录和非空 output_sha256，output_paths 中每项均有哈希并匹配保存的实际文件。源码可映射在 code/ 下；全量输入与代码锁绑定当前项目文件。额外中间文件合法，列出的额外产物同样绑定哈希。每次证据须包含实际日志/可信回执；静态重评分不是新 run。
- `controls[]`: `{id, type:"empty"|"targeted_error"|"equivalent"|"stale_copy", critical_requirement_ids:[], expected, observed, passed:bool|null, detected:bool|null, rejected:bool|null, evidence:[path]}`。预期在运行前写；observed 填真实结果。关键错答必须同时被 detected 和 rejected（通过对应关键项失败/公开封顶/未通过实现，不要求总分零）。equivalent 应被接受；空答和旧答案不能被放行为有效流程。不能只看总分略降。
- `evidence`: 以下每键是 `{status:"pending"|"passed"|"failed"|"not_applicable", records:[path], reason:null|string}`：`data_audit,reference_runs,independent_check,controls,isolation,package_replay,source_independent_validation,agent_calibration,scientific_review,formal_acceptance`。passed 需非空、实际存在的记录；not_applicable 需具体理由。release 计算验收要求前七项 passed；后三项允许 pending（清楚报告），不能把待审自动变为通过。人类未审阅时机器/LLM意见只记辅助记录，科学审阅不可冒称已完成。正式通过线无标定证据时为 null。

## 检查分级

`draft`：校验 JSON 类型、标识、引用、train/validation 来源冲突与必考操作覆盖、交付与评分的映射、题面与草案文件存在。允许 hash 和运行状态待定；空占位清单不能过草案就绪。

`build`：包含 draft；所有列出的文件存在，路径安全、无符号链接，SHA-256 匹配；至少有每侧输入。检查每个 passed 状态的 evidence，run 的输入/代码/实际输出绑定与 required_output_paths ⊆ output_paths。空运行清单允许构建先于执行；一旦记录成功运行，就不能仅靠文件名清单声称产物存在。允许执行证据尚未齐备，不称计算验收完成。

`release`：包含 build；所有来源 identity_verified 且有证据；前七项验收 passed；两个分区各至少一个成功 reference 和一个 fresh replay；input/code hashes 非空；每次 run 需证据；四类控制齐全并通过；每条 critical requirement 至少一个 targeted_error 控制且 detected/rejected 都为 true；等价控制不能 rejected=true。public/ 下不能有未列文件；public/private 不得同内容，除上面已逐条核验的公开输入原样副本（检查哈希重叠，不能充分证明无泄露）。private_files 至少包含评分器和参考入口，role 分别 `scorer` 与 `reference`。未完成科学审阅、agent标定或正式验收打印明确警告。

报告 `{ok, level, errors:[], warnings:[], checks:[]}`，退出码 0=该级检查通过，1=不通过，2=调用/读取失败（可合并为1但不能 traceback 代替用户诊断）。无论通过哪一级，都提示“结构和记录一致性检查，不等于科学有效性”。

## 脚本边界

### 版本绑定与可见性细则

- 固定主入口 `public/instruction.md` 必须存在并列入 public_files，且是 role=instruction、split=both。允许其他 role=instruction 的附属说明或许可署名文件；纯署名文档可用 source_id=null，不必伪造 shared_reference 来源。无论文件标为 input、reference 或其他公开角色，只要 source_id 指向某个评测分区，其可见 split 就必须一致，且来源属于该实例。role=reference 也必须引用已知来源；不可把训练材料改名参考资料或附属说明并共享给验证。
- `runs[].entrypoint` 是实际执行源码入口的项目相对路径；成功 reference/replay 对应 private_files 中 role=reference，solver对应role=solver_code。该入口必须出现在 code_sha256，不能以日志的hash充当代码绑定。
- `runs[].replay_of` 在 replay 中引用本分区 reference 的 id；两次 entrypoint、input_sha256、code_sha256 必须相同。不同算法可以各自建立 reference/replay 对，不要求所有方法使用同一代码。
- `runs[].scorer_sha256` 和 `controls[].scorer_sha256` 是 `{path:hash}`。release 时必须覆盖当前 private_files 中所有role=scorer或scorer_dependency的文件，核对实际hash；build若已有记录则核验已填锁。评分器/依赖改变后，旧评分和控制不能继续沿用，须封存输出重评并生成新记录；科学执行是否需重跑由改变影响决定。
- draft允许尚未执行的空锁；状态和日志不能伪造。入口、scorer锁和回放关系增强记录一致性，仍不自动证明记录真实。

init_project只创建新目录，不覆盖已有项目；默认接受任意field并复制空领域框架，status为unresearched。--example显式引用历史示例，旧--profile保留兼容且互斥；示例副本也需重新调查。check_project不执行提交内容，不修改project；--json报告只写调用者指定位置。package_release必须先执行release检查，然后通过public_files与private_files白名单生成agent.tar.gz和maintainer.tar.gz，并输出release-manifest.json（文件列表、hash及未完成状态）；任何绝对路径、..、符号链接、重名成员均拒绝。归档输出放在项目外，避免自包含。脚本只在其已授权执行主机上生成包，不push、不发布。

发行闭包：sources、evidence、runs 中引用的证据文件和输入/代码hash对应文件，均须列入 public_files 或 private_files 白名单；每个 `output_root/output_sha256键` 对应的实际产物须列入 private_files；七份必需 authoring 文档也须列入。自动收入维护者包的 config.json、task.json、domain-profile.json 无须重复列入，允许作为证据引用，保证解包后的维护者仍可找到所声明的证据及实际输出。不能只在宿主项目中存在而漏出发行包。输出哈希能发现丢失、篡改和版本错配，但不单独证明运行发生或目录在启动时为空；后两项仍由外部执行器回执与实际隔离复跑提供。

采用难题准入时，额外把difficulty.md、difficulty.json及所引用的协议/结果/分析/评审证据列入private_files。旧计算包不强制新增材料；但计算检查通过不能作为难题准入通过。请同时运行独立的check_difficulty.py。

这些检查信任记录是维护者提供的：不防恶意伪造 receipts，不做真正沙箱，也不做来源身份推断。必须另用运行时隔离和科学独立核验落实证据。
