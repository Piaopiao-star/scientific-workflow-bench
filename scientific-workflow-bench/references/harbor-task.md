# Harbor 任务格式与验收

本技能生成的每道长题或短题都必须交付一个可直接交给 Harbor 的任务目录。主控在立项和派工时锁定 Harbor CLI 版本、该版本接受的 `task.toml` schema、代理与验证器后端、目标平台及资源上限。按选定版本的官方初始化命令生成骨架并填入实际内容。已发行题包按原版本解释。

## 任务目录

以单个任务目录为单位交付。常规 Docker 布局如下。

```text
<task-dir>/
├── instruction.md
├── task.toml
├── environment/
│   └── Dockerfile
├── solution/
│   └── solve.sh
└── tests/
    ├── test.sh
    └── Dockerfile
```

- `instruction.md` 是代理实际收到的题面。明确容器内输入位置、可用工具、必交产物路径、结果格式和影响通过的条件。题面、配置、参考解和评分器使用同一契约。
- `task.toml` 使用目标 Harbor 版本的真实字段，配置 agent、verifier、环境和适用的资源、超时、网络与 `artifacts`。科研编目继续保存在作者侧项目记录。环境优先使用可重建的 Dockerfile 和固定依赖，其他后端可使用该版本官方支持且实际验收的环境定义。登记镜像和数据的固定版本或摘要。
- `solution/solve.sh` 是本技能要求交付的 Oracle 参考入口，从冻结输入真正生成产物。保持脚本可执行。长科研流程可在一次 Harbor 作答中端到端完成，仍按题面的科学交接和证据要求验收。
- `tests/test.sh` 调用实际科学评分器，并按 Harbor 协议在 `/logs/verifier/reward.txt` 或 `/logs/verifier/reward.json` 写入有效奖励。只选一种作为权威结果，分项成绩、证据和待审条目另存报告。若目标明确是 Terminal-Bench Science，遵守其当前投稿规则，包括二值奖励、Oracle 为 1 和 Nop 为 0。二值决策按事前冻结的自动评分契约执行，不能把待审科研分计入自动结果。
- 使用独立 verifier（`[verifier]` 的 `environment_mode = "separate"`）。为有独立依赖的验证器在 `tests/Dockerfile` 或固定 verifier 镜像预装依赖及评分文件。显式收集评分需要的代理产物和源码，核对 `artifacts` 的容器路径及实际传递结果。代理环境只装本实例允许的公开材料。参考实现、私有标签及其他分区输入留在各自边界内。若核验需要执行代理提交的代码，将其放进另一个隔离环境，不把答案、评分文件或可写奖励目录暴露给该代码。

按科学分区分别物化对应实例，或用目标 Harbor 版本明确支持的实例配置实现同等边界。验证实例的 agent 环境只提供允许的验证输入，训练包与维护者归档由调度方分别保管。两侧科学验收、等价解、关键错答及防止复制旧输出的控制仍按项目契约执行。

## 发行门槛

对每个拟交付实例，用最终拟发布内容在已授权主机上完成以下检查。运行目录与任务目录分开，保证后续拿到相同文件可以重跑。

```bash
harbor --version
harbor lint --json "$TASK_DIR"
harbor run -p "$TASK_DIR" -a oracle -e "$BACKEND"
harbor run -p "$TASK_DIR" -a nop -e "$BACKEND"
```

1. 使用提供官方 lint 的目标 Harbor 版本，修复配置、任务文件、隔离与产物契约的检查发现。核对最终目录包含可执行的参考和评分入口、真实数据或可核验的数据取用方式及完整依赖。
2. Oracle 在新环境完成题面要求并得到事前定义的通过奖励。保留记录中的分项科学得分，按独立证据判断科学有效性。Nop 在新环境得到零奖励并触发空交付拒绝。检查实际奖励文件及试次结果，区分正常拒绝与构建、运行、产物传递或评分基础设施故障。
3. 实测代理不可见私有材料，确认独立 verifier 收到规定的产物，记录允许访问的输入、实际输出及评分代码哈希。登记 Harbor 版本、后端、命令、退出码、试次 ID、奖励和证据路径。以最终任务目录的文件哈希清单绑定这些记录。改动环境、评分、输入或入口后重跑受影响的检查。

主控逐题确认后才能标记 Harbor 验收通过。工具、环境或证据缺失时记为待验收。本技能的 `check_project.py` 和白名单归档用于科研项目记录与原生复现，Harbor 检查及实跑证据另行交付。

官方文档见 [任务格式](https://docs.harborframework.com/tasks/overview)、[Lint](https://docs.harborframework.com/tasks/lint)、[独立 verifier](https://docs.harborframework.com/tasks/separate-verifier)、[Artifacts](https://docs.harborframework.com/tasks/artifacts) 和 [Terminal-Bench Science 投稿说明](https://github.com/harbor-framework/terminal-bench-science/blob/main/CONTRIBUTING.md)。
