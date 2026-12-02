# scientific-workflow-bench

将任意自然科学问题转成可执行、可评分、可复核的科学流程题，并以真实试解评估强模型之间的科研能力差异。

**科学问题 → 论文与数据调查 → 本题领域说明 → concept / recipe → 题目、参考与评分 → 实跑验收 → 模型比较与独立确认。**

默认由主agent做调研、总体草案、任务发配和关键决策；每个子agent负责一道题，完成详细设计、参考解、评分器、真实运行及交付验证，再交回主agent核验。先完成首题闭环，随后按依赖与共享资源推进其余题目；一题内包含训练和独立来源验证。用户指定远程大数据环境时，该约束传递到每张派工单。

## 安装与使用

从 [Releases](https://github.com/Piaopiao-star/scientific-workflow-bench/releases) 下载 `scientific-workflow-bench.zip`。解压后，将整个 `scientific-workflow-bench` 文件夹放入你的 Codex skills 目录（通常为 `~/.codex/skills/`；已有同名安装时先保留备份）。入口文件是 [SKILL.md](scientific-workflow-bench/SKILL.md)。

调用示例：

> 使用 $scientific-workflow-bench，由主agent调研论文和真实数据、设计总体草案、分配任务并作关键决策；每个子agent负责一道题，完成参考解、评分器和实跑验收，交回主agent核验。保留合理多解，单独报告强模型区分度证据；大数据遵守指定执行环境。

不需要预先选择学科配置。agent 根据本题论文和数据生成领域说明；基因组、蛋白质组、单细胞和材料文件是可选历史示例。

## 内容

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

Python 脚本使用标准库，已在 Python 3.9.6 上验证。科学题目的具体软件和数据依赖由各题单独定义。

## 验证范围

当前skill共49个文件。本轮增加主控/单题owner规程、四份交接模板和ST01交付模式；脚本与现有项目模板未改。代码此前已有106项回归测试及独立定向检查4/4通过，本轮检查组织规程、交接试用、内部链接和发布包，不重复科学运行或模型标定。可自行执行：

```bash
python3 -m unittest discover -s scientific-workflow-bench/scripts/tests -v
```

这些结果验证工具和记录检查行为，不构成新的科学实验、专家评审或强模型排名。`check_project.py` 检查计算发行记录；`check_difficulty.py` 检查难度证据记录，并在明确支持的聚合范围内复算点估计，不认证科学或统计真实性。

先前材料试点保留为设计经验，尚未证明强模型区分度。实际区分度需要指定模型版本、资源预算、科研终点和独立确认数据后实测。

## 发布包核对

Release 附件包含 ZIP、[SHA256SUMS](SHA256SUMS) 和[逐文件清单](skill-files.sha256.json)。在下载目录可运行：

```bash
shasum -a 256 -c SHA256SUMS
```

当前GitHub发布版本为`v0.2.0`，采用主agent统筹、单题子agent完整交付的工作方式。skill打包版本与示例科学题包版本分别管理，旧发布保留。发布摘要见 [RELEASE.json](RELEASE.json)。

## 方法来源

流程设计参考 [AutoSciBench](https://arxiv.org/abs/2610.05140)，并结合已有组学及材料任务实践。具体借鉴、修改与证据边界见[来源说明](scientific-workflow-bench/references/provenance.md)。
