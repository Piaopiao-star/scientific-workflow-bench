# 强模型难度记录契约

`authoring/difficulty.json` 是可选强模型区分目标的机器记录，`authoring/difficulty.md` 解释选择与限制。旧题包和旧 `check_project.py` 不因缺少这份记录失效；只有声称达到 `strong_model_discrimination` 时才使用本门槛。

```bash
python3 "<SKILL_DIR>/scripts/check_difficulty.py" --project "<PROJECT>" --level design
python3 "<SKILL_DIR>/scripts/check_difficulty.py" --project "<PROJECT>" --level admission --output "<NEW_REPORT_OUTSIDE_PROJECT>"
```

返回 JSON：`record_gate_passed`、`missing[{code,message}]`、`scope` 和 `scientific_statistical_validity`。退出码 0 表示记录门槛通过，1 表示记录缺失或不一致，2 表示不能安全写出报告。`--output` 只能是项目外尚不存在的文件，防止覆盖输入或证据。空模板含 null/空数组，不能通过 design；缺项可以继续作为草案保留。

**这个检查器只审计结构、声明和文件哈希一致性。** 它不调用模型、不重算统计推断、不认证评审身份，也不能仅靠哈希证明历史上确已预注册、确认集未被查看或研究事实真实。`record_gate_passed: true` 不能替代科学／统计评审，也不能写成“已证明强模型区分”。确认结果的效应区间必须来自真实分析，不能仿照测试夹具填写。

## 评估单位

一个 project 可以代表单题、题族或一个 benchmark 集合。区别模型的证据通常在集合层聚合，不要求每道题单独显著。集合使用全局唯一的 `task-id::case-id` 作为 entity ID，冻结任务成员、题目版本、数据范围、共同科研评分终点和聚合权重；`task.json` 的实例／来源记录与分析证据保留每个 case 的 task/source group 映射。`source_groups` 登记完整来源谱系的并集，跨题共享来源也必须纳入聚类与隔离审计。单一项目的分区列表不足以证明集合层独立性，需要来源台账与评审核查。

至少两个不同精确模型和每模型每 case 的重复，是本记录格式的最低可识别条件。它们不是样本量充分、统计功效足够或稳定成功率的证明。case 数、重复数、来源聚类、预算和停止规则由问题与预注册分析决定；脚本不提供通用 N 或通过率。

## 基础类型与本题领域研究

`Ref = {"path": "项目相对文件路径", "sha256": "实际文件SHA-256"}`。引用须为非空普通文件，禁止绝对路径、越界路径和符号链接。文本字段须有实际内容；字符串非空只代表记录存在，语义由评审核查。

design 首先读取 `domain-profile.json`。`definition_basis` 必须包含本题 `scientific_question`、实际 `evidence_checked_at`、已完成调查的 `literature_status` / `data_status`，以及至少各一条 literature/data 来源。状态名称不强制用某个“通过”值，`draft_researched` 也不等于科学确认。来源条目为：

```json
{"kind": "literature或data", "uri": "来源地址或标识", "locator": "图表/数据版本/文件定位", "checked_at": "实际核查日期", "claim": "支持的本题具体主张", "limitations": "未知与限制", "evidence": {"path": "本地调查记录", "sha256": "实际哈希"}}
```

同一资料同时支持论文与数据判断时可分别说明其用途；不能把一个未阅读网页分别改标签充数。脚本核查条目／哈希，不认证外部来源内容。完整来源登记和科学含义仍须独立审阅。

## design 对象

根对象为 `{schema_version:1, goal:"strong_model_discrimination", design:{...}, admission:{...}}`。未知值保留 null；数组无记录时保持空。结构字段如下：

| 字段 | 内容与检查 |
|---|---|
| `domain_profile_sha256` | 实际本题领域说明的哈希，将调查依据绑定到设计 |
| `capability_anchor`, `anchor_mapping`, `anchor_evidence: Ref` | 原题／原问题真正考察的科研能力，改题保留或提升该能力的映射及证据 |
| `public_contract: Ref` | 必须对应 `task.json.public_files` 中 role=instruction 的实际公开契约 |
| `leakage_review` | `{reveals_full_decision:false,rationale,evidence:Ref}`；核查公开要求是否已把被测科学选择的完整答案直接给出 |
| `multiple_solutions` | `{routes:[实际可接受路线],acceptance_rule,evidence:Ref,restriction_rationale?}`；一般至少两条合理路线。若科学上只有一个结论／路线，须写具体唯一性依据，仍接受合理等价方法与实现；不能把“不复制参考即错误”当唯一性 |
| `decisions[]` | `{id,scientific_choice,scored_consequence,endpoint_id,branches:[{id,condition,consequence,witness:Ref}]}`；每个真实科学决策至少两种已见证分支，并影响科研评分终点。不能仅以文件格式或无下游影响的参数选择充数 |
| `endpoints[]` | `{id,kind:"scientific",definition,scoring_rule,bounds:[低,高],direction:"higher"或"lower"}`；这里登记有界科研评分，原始物理量和如何映射分数写入评分依据。格式完整性不能单独作为区分终点 |
| `baselines[]` | 至少登记 `kind:"cheap"` 与 `kind:"all_abstain"`，各含 `{id,kind,procedure,applicability,applicability_rationale}`。`applicability` 为 applicable 或 not_applicable；后者额外提供 `exclusion_evidence:Ref`。至少保留一种实际适用廉价策略，不能用不适用声明绕过被测能力 |
| `models[]` | `{id,provider,resolved_model_id,revision,identity_evidence:Ref}`；provider 是原模型提供方，不能以部署代理／API别名改变身份；记录核实后的精确模型与固定版本。两种标签指向相同解析身份只算一个模型；latest/current 等动态 revision 被拒绝 |
| `harness` | `{protocol:Ref,budget_plan:Ref,fairness_rationale}`；说明工具、上下文、重试、费用／时长／token等预算及一致比较政策。架构必要差异和资源上限需要预先解释 |
| `sample_plan` | `{case_count,repeats_per_model_case,rationale,independent_unit,cluster_unit,interval_method,interval_level,multiplicity,stopping_rule,infrastructure_policy}`；case 数为本次确认 entity 数，重复数至少 2；其余依据必须实写。`interval_level` 在 0 与 1 之间，聚类、比较族和故障／重试处理不得事后择优 |
| `comparisons[]` | `{id,kind,aggregation:"equal_weight_paired_mean",endpoint_id,model_ids:[A,B],minimum_effect,contrast_definition,domain_ids?,domain_entities?}`；kind 为 model_difference 或 domain_interaction，minimum_effect 是事前确定的严格正最小实用差异；交互登记两个有顺序的 domain ID，以及 `{domain_id:[entity_id]}` 的具体分组 |
| `split_plan` | 开发用于何种修订，确认如何冻结、隔离及避免选题／调参的具体计划 |

all-abstain 是检测“全放弃是否便宜地得高分”的策略，不要求造出科学上正确的空结果。基线不适用须与本题输入和所声称能力相符，并由科学评审核查。合理多解同样不要求人为制造多个互相冲突的科学结论。

## admission 的不可变证据

`admission` 含五个 Ref：`preregistration`、`results`、`report`、`scientific_review`、`statistical_review`。对应文件均为 JSON，不能只写 `passed:true`。它们及递归引用、`authoring/difficulty.json` 和 `authoring/difficulty.md` 都要列入发行白名单；脚本还要求原有 `check_project(...,"release")` 实际通过。

预注册文件包括：

- `design`：上述 design 的完整冻结副本。
- `registered_at`：带时区 ISO 时间；`registration_receipt:Ref`：外部登记或其他可审查的时间证据。自写日期不能证明事前登记。
- `confirmation`：`{frozen_at,entity_ids:[...],source_groups:[...],used_for_selection:false}`。冻结时间不得晚于登记时间，所有实际面板运行晚于登记。
- `project_lock` 与 `project_lock_sha256`：冻结题包投影与其 canonical JSON 哈希。投影包含 task_id/version/scientific_field、sources、operations、instances、deliverables、rubric、critical_requirements、public_files、当前实际 scorer/scorer_dependency 文件哈希和领域说明哈希。新增私有运行证据不改变投影，不能因此改动数据、题面、评分或能力范围。

可以从脚本导出的 `project_lock(Path(project))` 生成投影，`digest(projection)` 计算哈希：UTF-8 编码 `json.dumps(...,sort_keys=True,separators=(",",":"),ensure_ascii=True)` 后 SHA-256。改题、评分器修复、换数据或改预注册对比都必须新版本重新冻结；不能更新当前哈希掩盖历史改动。哈希一致性仍不代替不可篡改的外部登记历史。

结果文件包括：

| 字段 | 记录 |
|---|---|
| `preregistration_sha256` | 绑定预注册文件 |
| `confirmation` | 与预注册完全相同的确认清单 |
| `development` | `{entity_ids,source_groups}`，两类 ID 均不得与确认交叉；切片、派生与重命名不能制造独立来源 |
| `runs[]` | `{model_id,entity_id,repeat,status,outcome,started_at,harness_sha256,budget_sha256,project_lock_sha256,preregistration_sha256,scores,evidence:Ref}`。每个实际试次须有独立执行回执；每模型×确认 case 完成计划规定的所有重复，不把同一回执改 ID 重复计数 |
| `baseline_runs[]` | 每个适用基线×确认 case 的 `{baseline_id,entity_id,started_at,harness_sha256,budget_sha256,project_lock_sha256,preregistration_sha256,scores,evidence:Ref}`；模型与基线回执的路径及哈希均不得复用，不适用项不伪造运行 |
| `comparisons[]` | `{id,estimate,interval:[低,高],evidence:Ref,domain_ids?,interaction_evidence?:Ref}`，必须报告所有预注册比较。区间须有穷、排序正确并包含估计值；交互额外提供登记的 domains 与可复核分层分析证据 |
| `saturation_explanations` | 按 endpoint ID 索引 `{explanation,evidence:Ref}`。所有模型都达到同一上／下界的终点必须解释，且该终点不能支持区分准入 |

`scores` 是 `{endpoint_id:有限数值}`，须覆盖所有科研评分终点且位于声明边界内。`status:"completed"` 的 `outcome` 分为 valid_solution 或 scientific_error。`status:"infrastructure_error"` 必须另记 `failure_reason`，科学 scores 只能为空/null；基础设施故障不计成科研零分，也不填补完成的重复配额。按事前规则保留故障及替代试次。

脚本复算本接口的点估计以发现直接记录矛盾：先在每 entity 内平均预注册重复，再计算 A−B，最后对 entity 等权平均。领域交互为上述模型差异在第一个登记 domain 的均值，减去第二个 domain 的均值；分组须互不重叠且都属于冻结确认集。报告估计与复算结果的绝对／相对容差均为 `1e-9`。本接口只支持这一明确聚合和两个域的差中差。研究目标需要预注册权重、非线性统计或其他估计量时，保留原科学目标，扩展对应核验或标为待审；不得为了通过脚本把目标换成等权均值。区间计算、聚类正确性和推断有效性仍不由此脚本证明。

最低记录准入条件是：至少一项预注册科研差异或领域交互的效应区间严格超出 `+minimum_effect` 或严格低于 `-minimum_effect`。跨越阈值或刚好等于阈值都不能准入。领域交互不能只贴一个标签，必须是预注册、有分层证据且受同一实用差异／区间规则约束的可复核对比。不允许用格式分、单次成功、未经计划的子组挑选或无解释的全满分／全失败代替。若任一适用廉价基线在某个科研终点的全部确认 case 达到最优，该终点不能支持准入；不能增加无关低分终点稀释这项检查。

报告文件含 `preregistration_sha256`、`results_sha256`、`analysis_evidence:Ref`、`infrastructure_summary`、`scientific_summary`、`limitations`。分析证据应足以从原始回执重建分母、聚类、估计和区间；当前脚本不执行这一步。

两类评审文件各含 `reviewer`、`assessment`、`independence`、`limitations`、`decision`，并绑定 `preregistration_sha256`、`results_sha256`、`report_sha256`。只有 decision=support 的记录可通过门槛；实质科学有效性、样本充分性、方法／多重比较适配、假设、分支与基线适用性、运行真实性仍由评审承担。缺少实际评审时保持待定，不能用自动 checker 或合成 fixture 替代。

## 验证边界

测试中的正例明确标为 synthetic fixtures：它们只检查门槛代码是否接受一致记录，并不代表真实论文、真实模型调用、真实盲测或真实评审。拒绝测试覆盖同模型别名、全满分、效应不确定、无科研终点、确认泄漏、身份版本缺失、证据变动、基础设施混分、缺少合理替代、改评分器／rubric、发行证据丢失和输出覆盖。通过这些测试不能宣称已有实际强模型标定结果。
