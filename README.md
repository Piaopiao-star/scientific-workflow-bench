# scientific-workflow-bench

将任意自然科学问题转成可执行、可评分、可复核的科学流程题，并以真实试解评估强模型之间的科研能力差异。

**科学问题 → 论文与数据调查 → 完整长流程题 → 拆出若干短流程题 → 严格按草案实现 → 自动试解、反馈修复与经验复用 → 各题验收及独立模型确认。**

默认由主agent调研并先设计一道完整长流程题，再从其中的科学子流程拆出短题，维护父子图、版本和检查点。每个子agent负责一个长题或短题，完成详细设计、参考解、评分器、真实运行及交付验证，再交回主agent核验。长题保持独立端到端验收，短题分别从核验后的上游检查点或声明原始入口作答；每题都有训练和独立来源验证。用户指定远程大数据环境时，该约束传递到每张派工单。

Git 主分支要求每道新题交付完整的 Harbor 任务目录，并在目标环境完成格式检查与 Oracle、Nop 实跑。既有 Release 附件以各自版本为准。详见[Harbor 交付与验收](scientific-workflow-bench/references/harbor-task.md)。

## 安装与使用

从 [Releases](https://github.com/Piaopiao-star/scientific-workflow-bench/releases) 下载 `scientific-workflow-bench.zip`。解压后，将整个 `scientific-workflow-bench` 文件夹放入你的 Codex skills 目录（通常为 `~/.codex/skills/`；已有同名安装时先保留备份）。入口文件是 [SKILL.md](scientific-workflow-bench/SKILL.md)。

调用示例：

> 使用 $scientific-workflow-bench，先调研并设计完整长题，再拆短题。主agent冻结草案与派工，每个子agent严格逐项对照草案实现。运行自动试解、评分、反馈修复、控制、重评和新试解；将有证据的经验卡存入指定维护者库并在下一轮出题中检索复用。科学目标、范围和评分政策变化先由主agent改草案决定。长短题分别验收，大数据在指定环境处理，强模型区分度单独报告。

不需要预先选择学科配置。agent 根据本题论文和数据生成领域说明；基因组、蛋白质组、单细胞和材料文件是可选历史示例。

## 内容

- [长题先行与短题拆分](scientific-workflow-bench/references/long-first-decomposition.md)：完整长题先生成，再形成可独立作答的短题及父子映射。
- [题组机器契约](scientific-workflow-bench/references/workflow-family-contract.md)与[题组模板](scientific-workflow-bench/assets/orchestration/workflow-family.json)：版本、图、检查点和暴露记录核验。
- [可执行自动循环](scientific-workflow-bench/references/cycle-contract.md)、[草案遵循](scientific-workflow-bench/references/draft-fidelity.md)、[经验库](scientific-workflow-bench/references/experience-library.md)：实际角色调用、有限修复与可审计的知识复用。
- [详细 pipeline](scientific-workflow-bench/references/pipeline.md)：从调查到实现、验收与归档。
- [主控与逐题交接](scientific-workflow-bench/references/orchestration.md)、[四份派工模板](scientific-workflow-bench/assets/orchestration/)与[ST01交付案例](scientific-workflow-bench/references/examples/st01-task-delivery.md)：主agent统筹，一题一个负责子agent。
- [领域说明生成](scientific-workflow-bench/references/domain-adaptation.md)：任意自然科学问题的调查与适配。
- [原题能力锚](scientific-workflow-bench/references/difficulty-anchors.md)：证据链、歧义、混杂、不可辨识性与选路。
- [空间组学完整草案导读](scientific-workflow-bench/references/spatial-draft-guide.md)与[全文](scientific-workflow-bench/references/examples/spatial-omics-draft.md)：20类单步题＋5类流程题，供出题agent/model参考；包含来源与状态限定。
- [强模型标定](scientific-workflow-bench/references/strong-model-calibration.md)：共同预算、科研主终点、开发面板与独立确认。
- [项目契约](scientific-workflow-bench/references/contract.md)和[难度审计契约](scientific-workflow-bench/references/difficulty-contract.md)。
- [模板](scientific-workflow-bench/assets/templates/)与[标准库脚本](scientific-workflow-bench/scripts/)。

初始化和检查：

```bash
python3 scientific-workflow-bench/scripts/init_project.py ./my-task \
  --field "你的自然科学问题" --task-id "pilot-01"

# 调查、recipe及交付/评分定义完成后检查；初始化空框架会报告缺项。
python3 scientific-workflow-bench/scripts/check_project.py ./my-task --level draft
python3 scientific-workflow-bench/scripts/check_difficulty.py --project ./my-task --level design
```

新项目默认 `long_workflow`。父设计完成后，短题初始化使用 `--task-kind short_workflow --parent-task /path/to/parent/task.json`，随后填写科学操作映射和输入边界。主控填写题组清单后检查：

```bash
python3 scientific-workflow-bench/scripts/check_family.py /path/to/campaign --level design
python3 scientific-workflow-bench/scripts/check_family.py /path/to/campaign --level build
```

以上路径为示意；检查器不生成科学答案。题组检查与逐题 draft/build/release、难度检查分别执行。旧项目保持兼容，但不会按旧编号自动补题型或追认父子关系。

Python 脚本使用标准库，已在 Python 3.9.6 上验证。科学题目的具体软件和数据依赖由各题单独定义。

## 自动试解与反馈修复

主agent先按循环契约填写 `cycle.json`，绑定草案、逐项对照矩阵、题组和公开输入；提供实际评分/控制命令，并限制调用次数、超时和可改文件。命令adapter可以自动完成角色调用，queue模式供主agent使用平台提供的新上下文agent工具。

填写[循环配置](scientific-workflow-bench/assets/automation/cycle.json)和[草案对照矩阵](scientific-workflow-bench/assets/automation/draft-compliance.json)后执行；模板中的待填值不能直接运行：

```bash
python3 scientific-workflow-bench/scripts/run_cycle.py run \
  --campaign /path/to/campaign --config cycle.json --run-dir /path/to/new-cycle
python3 scientific-workflow-bench/scripts/run_cycle.py status --run-dir /path/to/new-cycle
```

命令模式自动推进；queue模式在角色请求处暂停，由主控调用新上下文agent、用`submit`导入响应，再`advance`。具体协议、预算和中断处理见[循环契约](scientific-workflow-bench/references/cycle-contract.md)。

自动流程：solver → 评分和控制 → judge → 需要时在候选副本中修实现 → 控制验证 → 原提交重评 → 新solver/judge → 蒸馏经验卡。只有符合冻结草案的实现修复可自动推进；需改变科学契约时返回主控。原题与原提交保持冻结，候选交主控接收后再更新题版本和父子关系。

内置Codex CLI文本adapter适合有界文本/小JSON任务：调用新上下文、内联对应角色材料、保存实际事件和用量，并拒绝含工具调用的响应。它不是大型数据分析执行器或对抗性保密沙箱；真实科学工具任务应使用提供实际隔离/资源限制的adapter或queue执行器。不得把维护者经验或私有答案提供solver。

经验库使用显式维护者目录，卡和证据追加保存并绑定hash。下一轮judge/reviser自动检索相关摘要、保存卡ID/hash和注入回执；主控设计新concept/recipe时使用同一检索入口。最终确认数据不入开发经验，不修改Codex系统记忆。

## 验证范围

本轮增加可执行自动循环、Codex角色adapter、经验库及草案对照约束，并进行回归、边界检查和真实模型参与的合成集成验证。准确测试数与发布范围见 [RELEASE.json](RELEASE.json)，实际调用、修复、经验复用及局限见 [实测摘要](INTEGRATION_RESULTS.json)。这些证据不构成真实自然科学benchmark或强模型区分度认证。可自行执行：

```bash
python3 -m unittest discover -s scientific-workflow-bench/scripts/tests -v
```

这些结果验证工具和记录检查行为，不构成新的科学实验、专家评审或强模型排名。`check_project.py` 检查计算发行记录；`check_difficulty.py` 检查难度证据记录，并在明确支持的聚合范围内复算点估计，不认证科学或统计真实性。

先前材料试点保留为设计经验，尚未证明强模型区分度。实际区分度需要指定模型版本、资源预算、科研终点和独立确认数据后实测。

## 发布包核对

Release 附件包含 ZIP、[SHA256SUMS](SHA256SUMS)、[逐文件清单](skill-files.sha256.json)和[实测摘要](INTEGRATION_RESULTS.json)。在下载目录可运行：

```bash
shasum -a 256 -c SHA256SUMS
```

当前GitHub发布版本为`v0.4.0`，保留先完整长题、再派生短题，并增加严格草案约束下的自动试解、反馈修复和经验复用。skill打包版本与示例科学题包版本分别管理，旧发布保留。发布摘要见 [RELEASE.json](RELEASE.json)。

## 方法来源

流程设计参考 [AutoSciBench](https://arxiv.org/abs/2610.05140)，并结合已有组学及材料任务实践。具体借鉴、修改与证据边界见[来源说明](scientific-workflow-bench/references/provenance.md)。
