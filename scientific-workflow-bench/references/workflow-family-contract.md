# 长题先行的题组记录契约

先按[长流程先设计、再拆短流程](long-first-decomposition.md)完成科学设计，再填写本契约。`workflow-family.json`放在campaign根，可复制[模板](../assets/orchestration/workflow-family.json)。模板中的L01/S01、prepare/infer/interpret仅示意字段，不是固定科学步骤、数量或领域配置；空值不代表就绪。所有路径相对campaign根，禁止绝对路径、`..`和符号链接。

## 单题身份和初始化

新项目`task.json`含`task_kind: long_workflow|short_workflow`。长题`parent_workflow: null`；短题必须记录`{task_id, version, task_json_sha256}`，绑定设计完成时的长题。父题改动后，主控重新审查受影响短题，必要时改版和重跑；不能只刷新hash宣称旧证据继续有效。

```bash
python3 "<SKILL_DIR>/scripts/init_project.py" "<CAMPAIGN>/tasks/L01" --field "研究问题" --task-id L01
# 完成长题科学设计与task.json后，主控明确拆分范围，再初始化短题
python3 "<SKILL_DIR>/scripts/init_project.py" "<CAMPAIGN>/tasks/S01" --field "同一研究问题" --task-id S01 --task-kind short_workflow --parent-task "<CAMPAIGN>/tasks/L01/task.json"
```

`--parent-task`是实际父`task.json`文件，不是目录。短题缺父参数、父题未明确标为长题、父子ID相同均在创建目录前拒绝。初始化只读父身份并绑定hash，不执行拆分设计、科学运行或验收。原API的位置参数保持兼容。旧项目没有`task_kind`时，`check_project.py`保留原检查并输出`legacy_task_kind`警告，不把旧题悄悄归类；进入新题组前须主控明确分类和来源。

## workflow-family.json

| 字段 | 记录及检查 |
|---|---|
| `schema_version`, `family_id` | 版本1；本题组唯一ID。一个题组包含一长题及一组派生短题，尚未拆题时可保留设计中的模板，但不能称家族检查通过 |
| `parent.task_id`, `version`, `task_json` | 对应长题实际身份；`task_json`为`{path,sha256}`，所有阶段核对文件字节 |
| `parent.design_record` | 已完成的长流程设计记录`{path,sha256}`，包含科学目标、图、输入责任、评分目标及多解；检查器验证绑定，不理解科学内容 |
| `parent.edges` | `[{from,to,handoff}]`；端点必须属于父`task.json.operations[].id`。所有operation构成有向无环且弱连通的科学图；每条边写实际科学交接，不能将无关小问凑流程 |
| `children[]` | 每个条目对应独立短题工程；`task_id`、`version`、`task_json`绑定实际文件，不能共享或嵌套写目录 |
| `children[].parent_design_sha256` | 冻结父设计记录的hash；父设计变化后旧短题绑定失效 |
| `children[].operation_map` | `{子operation_id:父operation_id}`，覆盖该短题全部operation。选出的父节点须是非空、连通的真子集；允许两个短题覆盖同一能力，也允许多个子operation映射到一个父能力 |
| `children[].scope_record` | 主控拆分决定/派工边界的`{path,sha256}`，写已给定、需亲自判断、题外及拆分理由 |
| `children[].inputs` | 按下节声明两侧切入检查点或原始入口；不能只填一个无来源的矩阵路径 |
| `coverage[]` | 每个父operation恰一行：`parent_operation_id`、真实覆盖它的`child_task_ids`、未拆时非空`reason`。不要求全覆盖或互不重叠；有科学理由的未拆部分继续由长题考查 |
| `evaluation` | `independent_case_counting:false`、`score_reporting:"separate"`、非空`exposure_modes`及`exposure_record:{path,sha256}`。允许模式为`long_only`、`short_only`、`short_then_long`；只登记计划开展的模式，协议须说明短题答案/检查点/反馈的暴露及结果分组，不能混作未见题表现 |

长题/短题标签描述责任边界，不是难度等级。同题组及复用研究的结果按来源聚类；不能因有多个题目ID就增加独立样本数。短题分数不与长题简单加总，短题全过也不替代长题端到端验收。总任务数、题组数和独立研究/实体数分别报告。

## 自动推导拆分边界

检查器从父DAG和实际`operation_map`计算切入边：边的起点未选、终点已选。每条切入边的train和validation必须各有`kind:"checkpoint"`的输入。若短题包含父DAG的根节点，该根在两侧都必须声明`kind:"parent_input"`。不能靠自行填写`inputs`隐去真正切入边，也不能用父原始输入绕过需要的检查点。

所有输入共有字段：

- `from_operation_id`、`to_operation_id`：父operation ID；`parent_input`的from必须为`null`，to必须是所选父根节点。
- `split`：`train`或`validation`，两侧分别核验。
- `source_ids`：非空、继承父和子同一split的案例source ID；继承的study、lineage、entity和split身份必须一致。共享参考不能替代案例来源。
- `artifact:{path,sha256}`：短题的同split `public_files`中role为input的文件；对应source_id必须属于上述source_ids，hash保持一致。
- 检查点另有`generation_record:{path,sha256}`：保留生成命令、输入/代码/环境锁、实际输出、对象/单位映射、质检及谁核验。记录必须来自同侧原始来源或其已核实上游，不复制训练中间产物到验证。
- 父原始入口另有`parent_artifact:{path,sha256}`：指向父题同split公开input；与短题artifact的字节hash及source_id一致。需要变换的输入应据实际科学边界重新设计，并如实记录，不能伪装成原件复用。

可为一条边记录多个文件，检查器要求每条边两侧至少有一条合格输入记录。短题只接收作答所需检查点；生成记录、参考解及评分私有材料按原公开/私有契约保管，不向长题solver预先暴露短题答案。

## 检查命令与证据限度

```bash
python3 "<SKILL_DIR>/scripts/check_family.py" "<CAMPAIGN>" --level design
python3 "<SKILL_DIR>/scripts/check_family.py" "<CAMPAIGN>" --level build --json "<REPORT>"
```

`design`要求父、子task.json、父设计、拆分范围和暴露协议均有真实文件/hash；检查点/父输入及生成记录可使用安全的计划路径和`sha256:null`，返回`pending_artifacts`。这只表示拆分记录可继续实施，不表示输入已存在。

`build`要求上述输入、父原件和生成记录均存在且hash正确。它不执行文件中的代码，不认证检查点科学内容、生成先后顺序、记录真实性或强模型能力；不能用文件mtime证明先长后短。科学先后和关键决策由主控的设计/派工记录支持。

家族检查补充每题独立的`check_project.py --level draft/build/release`及适用的`check_difficulty.py`。前者仍核对来源独立性、参考/评分/控制、输出、隔离及发行复跑等；长题必须单独从其声明入口端到端实跑，不拼接短题通过记录。正常单题检查不要求已生成所有短题，题组验收则同时要求家族关系和各题实际验收证据。
