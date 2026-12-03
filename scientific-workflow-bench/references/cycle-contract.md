# 可执行的开发闭环契约

`scripts/run_cycle.py`运行一题的有界开发闭环：新上下文试解 → 实际评分和controls → 独立审阅 → 获准范围内修复 → 同一提交重评分 → 新上下文再试解 → 经验卡。先由主控冻结完整长题，再确定短题的截取边界；对每题分别启动闭环。脚本不重新设计题目，也不把任何题目的结果自动传播为全家族通过。

## 启动前的冻结材料

从[cycle.json](../assets/automation/cycle.json)复制配置并替换所有占位内容。模板中的hash为`null`，有意不能直接通过。它是通用执行协议，不是预先固定学科或难度的配置。

主控提供以下实际文件及SHA-256：

- `family`：`workflow-family.json`，必须通过指定`design`或`build`级别的`check_family.py`；当前任务必须是唯一成员，题目版本/hash/父题引用须有效。`design`允许先调试已实现的一题，但不等于整个家族已完成构建。
- `draft`：本题获准草案；长题包含完整科研问题，短题明确指向父题步骤和前序产物。
- `compliance`：按[draft-compliance.json](../assets/automation/draft-compliance.json)填好的主控审核矩阵，绑定草案hash和题目版本；逐项映射草案位置、操作ID、rubric ID与实际文件。必须覆盖所有必考操作和rubric。
- `authority`：主控的具体修复授权，写清可修改文件、允许修复的实现问题及保持不变的科学约束。不能只写“允许自动优化”。

配置中的路径相对campaign根目录；`snapshot_files`、`repair_allowlist`、`validate.locked_files`相对当前题目目录。快照必须包含`task.json`、当前split所有公开白名单文件、矩阵所指文件、评分程序及运行所需私有依赖。列出单个文件，不能把整个维护者目录交给solver。公开数据很大时，在实际运行环境准备精确白名单；不要为跑控制器下载整个大数据集到本机。

自动修复仅限`repair_allowlist`中已有且已快照的`private/`文件。公开题面、数据、`task.json`、草案、矩阵和冻结controls均不可修改；新增/删除文件也不可自动接受。需要增加依赖文件时由主控建立新配置并启动新run。

改变科学目标、数据范围、输入层级、必考步骤、可接受方法集合、评分权重、阈值、拆题边界或长短题关系，必须返回`needs_lead_decision`。即使某次修复能提高分数，也不能突破这些约束。

矩阵、hash与文件白名单检查能检测缺项、错绑和越界修改，**不能语义认证实现严格符合草案**。主控和审阅模型必须阅读草案与实现，并对每项给出可定位证据。未解决的科学偏离或不确定性不能自动通过。

## 命令与队列两种运行方式

```bash
python3 "<SKILL_DIR>/scripts/run_cycle.py" start --campaign "<CAMPAIGN>" --config "control/cycle.json" --run-dir "<NEW_RUN>"
python3 "<SKILL_DIR>/scripts/run_cycle.py" advance --run-dir "<NEW_RUN>"
python3 "<SKILL_DIR>/scripts/run_cycle.py" status --run-dir "<NEW_RUN>"
```

`start`创建全新目录，冻结配置/草案/家族/初始题包并检索经验；`advance`最多执行一个模型角色，期间可以执行多次实际评分/验收hook。返回`awaiting_response`时，读取`pending_job.request`，主控通过自己的新上下文子agent或模型工具执行该角色，然后导入响应：

```bash
python3 "<SKILL_DIR>/scripts/run_cycle.py" submit --run-dir "<NEW_RUN>" --job-id "<EXACT_JOB_ID>" --response "<ROLE_RESPONSE.json>"
python3 "<SKILL_DIR>/scripts/run_cycle.py" advance --run-dir "<NEW_RUN>"
```

导入solver响应前，文件须已实际写到该job的`workspace/submission/`；reviser须修改该job的候选目录。模型仅声称写完不算成功。每个角色请求独立，solver不得继续使用作者、judge或之前solver的聊天上下文；队列文件本身不创建或证明新上下文，主控须用实际工具保证并留下调用证据。

命令模式将每个adapter改成：

```json
{
  "mode": "command",
  "model_id": "actual-provider/model-and-version",
  "argv": ["python3", "/absolute/path/to/adapter.py", "--request", "{request}", "--response", "{response}", "--timeout", "{timeout}"]
}
```

然后一次运行到终态或队列等待：

```bash
python3 "<SKILL_DIR>/scripts/run_cycle.py" run --campaign "<CAMPAIGN>" --config "control/cycle.json" --run-dir "<NEW_RUN>"
```

adapter可使用任何已可达模型后端；本skill不硬依赖某家供应商，不把不可达后端替换成假模型并声称完成。无实际adapter时保留queue和明确pending状态。

所有命令均为argv数组、`shell=False`，cwd为当前job/hook工作目录。支持`{request}`、`{response}`、`{workspace}`、`{project}`、`{submission}`、`{timeout}`。solver的`{project}`仅为公开复制目录；作者角色指向指定快照或候选。`{timeout}`为执行时角色超时与剩余总时间中的较小值；adapter内部子进程须继承进程组，不得脱离后继续收费。

环境默认保留系统路径/用户主目录/临时目录/区域设置；所需模型后端环境变量须通过`env_allowlist`显式列名。不要把凭据写入配置或输出日志。Python hook默认禁写字节码，避免污染冻结快照。

这是受信任adapter协议，**不是操作系统沙箱**。只复制公开材料、给出受限提示、拒绝非法输出，不能阻止恶意进程读取同机其他目录或网络。真实隔离需容器、远程受控工作区或宿主工具的文件/网络限制；报告应写明实际隔离级别。外部adapter/hook程序亦须由维护者版本固定和审阅；仅锁定argv不会冻结未列入快照的程序源码。

## 角色请求和响应

每个请求带`schema_version`、`job_id`、`role`、题目版本、split、round、workspace、model_id、limits和`response_contract`。所有响应必须包含匹配`job_id`与`status:"ok"`；基础设施故障返回`status:"infrastructure_error"`，不能伪造科学失败或成功。

### Solver

只获得当前split公开白名单副本、文件manifest和输出说明；不获得草案、私有答案、以前提交、评分反馈或经验库。`submission/`由引擎预建为空目录，adapter应允许空目录存在，并拒绝覆盖已产生的非空提交。

```json
{"job_id":"<job>","status":"ok","submission_dir":"submission","summary":"实际完成情况与限制"}
```

提交必须非空，不能含符号链接或越过体积上限。引擎将文件冻结为独立trial后评分；不能靠修改公开输入取得通过。

### Judge

获得实际score/controls路径、冻结提交、快照、草案矩阵、家族记录及实际家族检查报告、修复授权和作者专用经验摘要。须分别判断实现缺陷、solver科学错误、基础设施错误与科学契约变更。

```json
{
  "job_id":"<job>", "status":"ok",
  "decision":"repair_recipe", "repair_kind":"implementation_only",
  "repair_files":["private/scorer.py"], "proposed_repair_conformant":true,
  "reason":"引用真实失败及冻结要求说明修复理由", "issues":["已有实现缺陷"],
  "draft_compliance":{
    "status":"implementation_defect", "summary":"实现未满足原有要求；拟修复保持科学契约",
    "requirements":[{"id":"D1","status":"implementation_defect","evidence":["contract/draft.md#原有要求","hooks/r000-validate/response.json"]}]
  }
}
```

实际响应须逐一覆盖所有冻结需求ID，不能只审一项。status可为`conformant`、`implementation_defect`、`deviation`、`uncertain`；证据文件须真实存在于run中，可带`#定位`。程序验证文件存在与ID覆盖，不验证证据的科学含义或段落定位是否正确。

优先引用精确run-relative路径。请求的`evidence_aliases`将当前冻结project manifest内的项目相对路径逐项映射到run-relative路径；例如`private/scorer.py#score`只映射到本轮的`snapshots/r001/project/private/scorer.py#score`。不按文件名猜测、不搜其他轮次或源码目录。引擎另存并锁定`resolved-audit.json`，包含原始定位符、解析后定位符及来源响应hash；原模型响应保持原样。旧请求没有显式映射时，同一规则仅从对应冻结manifest构造别名。

`implementation_defect`可进入限定实现修复；不要为了使修复自动继续而把已存在缺陷虚报为`conformant`。修复还须明确`proposed_repair_conformant:true`、`implementation_only`及具体允许文件。`deviation`、`uncertain`、科学政策变更交主控决策。

`decision`还可为`accept`、`needs_lead_decision`、`infrastructure_error`。accept须全部逐项conformant且实际controls通过；它表示题包审阅结论，并不要求solver必须满分。若solver仍失败，经验卡不能声称其fresh复测通过。

### Reviser

仅修改独立`project`候选目录；`source_project`为原快照，`allowed_files`与`repair_allowlist`是同一批准列表。不得改动草案、task identity、科学政策或controls。

```json
{"job_id":"<job>","status":"ok","summary":"精确修复内容及限制","changed_files":["private/scorer.py"],"draft_compliant":true}
```

引擎核对真实前后hash与声明文件。原快照不覆写；候选先运行冻结controls，不通过即拒绝。通过后保存新快照，重新评分上一轮**同一份冻结提交**，再执行fresh solver。重评分不得当成新solver试次；修复后的新结果不得覆盖原分数。修复hash manifest、失败controls和每轮judge响应均成为蒸馏证据。

### Distiller

按[experience-card.json](../assets/automation/experience-card.json)返回`candidate`，不要增加未知字段。`evidence_options`提供真实文件hash；卡内每项只有`id/path/sha256`，不复制其中的`bytes`字段。必须包含冻结草案证据。findings/actions引用实际证据，不把待实施建议写成已执行动作。

`retest_performed`特指已接受实现修复后的fresh solver，`actual_retest_outcome`为该实际记录的`passed/failed/not_run`，所有卡均须照实填写。仅修改了代码、仅重评分旧提交、或候选controls失败，都不是fresh solver通过。verified还须实际修复、controls通过、fresh trial全部通过、judge允许候选提交且有actions；它只证明这次开发记录，不证明科学有效性。

请求给出`eligible_verified`。只有该值为true且`outcome=promotion_pending`才可填写verified；其他终态一律unverified。fresh solver取得满分但judge继续发现评分缺陷、修复次数耗尽时，正确记录是`status=unverified`与`retest.outcome=passed`并存，不能抹去实际通过，也不能把整包说成已验收。

卡身份必须与当前task/family/draft完全相符，固定`development`和`authoring_only`。引擎核验后调用`experience_library.add_card`，保存真实入库回执。下轮`start`重新检索，固定检索hash并仅向judge/reviser/distiller注入`authoring_context`；solver永远不接收卡。主控可用同一库支持前期调研/草案写作，但经验仍须服从当前草案。

## 实际评分与验收hook

score、validate均为可执行argv，通过request/response JSON交换。request包含当前project、冻结submission（validate为null）、split、任务版本、草案hash及workspace。hook应明确按split执行，读取被传入的快照，不隐式使用原项目目录。

```json
{"status":"ok","score":7,"max_score":10,"passed":false,"issues":["具体评分证据"]}
```

```json
{"status":"ok","passed":true,"checks":[{"name":"等价方法接受","passed":true},{"name":"目标错误拒绝","passed":true}],"issues":[]}
```

程序要求有限合法分数、bool型passed、非空validate checks和issues列表。具体科学检查必须由题包实际执行，不能仅填写示例JSON。至少验证参考解、合理多解、目标错误、边界/异常输入，并保存运行证据；哪些检查属于当前题包由冻结草案决定。hook不能改写project或冻结提交。

初始validate失败可以作为修题证据；修复候选validate失败不可接受。`validate.locked_files`中列出的实际控制程序/数据必须进入快照，且不能列入修复文件。外部hook包装器受信任；为控制版本，优先使用已快照的包装器。

## 预算、重启与终态

调用预算在准备job时即持久预留，队列尚未执行也占用一次保守预算。单trial、一次修复的完整路径通常需要6次角色调用：solver → judge → reviser → fresh solver → judge → distiller。hooks另受时间预算约束。无修复通常需3次；多trial应增加预算并在启动前确定。预算耗尽可能没有剩余distiller调用，应如实保留未完成经验归档状态。

状态文件写入使用原子替换；写进程先持锁再读最新状态。调度前先写`dispatched`，hook/响应处理也有持久进行中标记。崩溃、未知调用、超时后不会静默重新收费：返回`needs_reconciliation`或`infrastructure_error`，由主控核对已运行进程和真实响应。不能仅删除锁或重置调用数继续；如需重新执行，留下原因并启动新run。

一个明确的窄例外是旧版judge证据标签问题：模型已经完成、响应已消费且hash封存，旧路径规则拒绝了当前项目的相对路径，且尚未应用任何judge决定、下游hook或新job。主控可运行：

```bash
python3 "<SKILL_DIR>/scripts/run_cycle.py" reconcile --run-dir "<RUN>" --job-id "<SEALED_JUDGE_JOB>" --reason "主控核对后允许仅按冻结manifest重验定位符"
```

reconcile须重现原响应在旧规则下的同一定位符错误，再用上述精确别名完整通过审阅结构/路径检查。其他结构错误、未知调用、未封存响应、已有下游动作、猜测路径或已完成的恢复都拒绝。先保存逐字原state副本与恢复请求，再写结果回执；均记录hash和engine版本。它只重验已封存的同一judge并执行本地状态转换，不重调模型、不重跑hook、不改原响应、不增预算或修复上限。恢复中途失败不会自动再次执行。恢复成功若转到distiller，仍需随后单独advance执行原预算中下一角色。

子进程超时会杀死本runner建立的进程组；这依赖adapter不逃离进程组。保存实际argv/cwd、退出码、超时、时长和stdout/stderr hash。不要把基础设施超时计为科研能力得分。

完成的请求、响应、hook结果、检索、manifest、修复记录均在state保存hash并在下轮核验。这个防误写机制不是签名审计，也不能防有权限者同时篡改state和证据。原始项目、全部轮次与旧分数保留，不跨run覆写。

`complete`仅表示该闭环完成了结果和经验记录；还须读`outcome`：

- `promotion_pending`：修复候选待主控审查和版本提升，原题包未修改。
- `reviewed_no_change`：本轮未修订，开发审阅完成。
- `needs_lead_decision`、`revision_limit`、`revision_rejected`、`infrastructure_error`：记录了问题，不等于题目通过。
- 预算/时间耗尽、queue待响应、重启待核对：工作未完成，不声称自动闭环成功。

主控要采用候选时，先审实际diff和逐项草案审阅，再在新题包版本应用具体文件，更新task版本与hash；如果改的是父长题，所有短题的`parent_workflow`版本/hash必须同步重新绑定，各短题task hash与家族记录也要重算，最后重新跑`check_family.py --level build`及相关验收。草案内容不变时保留原草案hash，合规矩阵须绑定新task版本；若科学设计变了，重新走主控草案决策。下一轮使用新config和新run，禁止在运行中的源文件上直接promotion。

开发split的反复调试、同家族短题、采用了同题经验的模型都不是独立确认。正式强模型区分度、独立数据/种子、盲测与科学审阅仍按skill的独立验收门槛执行。
