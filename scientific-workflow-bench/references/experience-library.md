# 自动积累并复用出题经验

经验库是显式指定的维护者工作目录，不是Codex全局记忆，也不会自动修改skill或原始草案。自动闭环在试解、反馈与有界修订结束后调用distiller，将实际记录蒸馏为候选卡；`experience_library.py`核验版本和证据，内容寻址追加；下一轮作者请求检索并引用卡。solver和最终确认试次不获得经验卡、答案、反馈或维护者证据。

## 卡片与证据

从[experience-card.json](../assets/automation/experience-card.json)填写候选，所有路径相对传入的`evidence_root`：

| 字段 | 要求 |
|---|---|
| `schema_version` | 1 |
| `task_id`, `task_version`, `family_id` | 实际题目与题组身份；拆题不创建独立科学样本 |
| `draft_sha256` | 本轮冻结草案hash；`evidence`中须包含同hash实际文件 |
| `source_scope`, `audience` | 固定`development`与`authoring_only`；最终确认/盲测记录拒绝进入开发经验 |
| `status` | `unverified`或`verified`；后者只表示本卡声明的修复具有成功再测记录，不是科学或强模型认证 |
| `tags` | 非空能力/故障类别；不写答案或样本标签 |
| `findings[]`, `actions[]` | `{summary,evidence_ids:[]}`；发现至少一项；没有实际修复时actions为空，不能把建议写成已执行 |
| `retest` | `{performed:bool,outcome:passed\|failed\|not_run,evidence_ids:[]}`；执行再测须引用证据，未执行不得填passed |
| `limitations[]` | 非空的适用范围、未知与不能支持的结论 |
| `evidence[]` | `{id,path,sha256}`；ID唯一，所有引用存在，禁止绝对路径、`..`和符号链接 |

`verified`还要求非空actions和`retest.performed=true,outcome=passed`。修订未成功、预算耗尽、需主控决策等结果同样以`unverified`卡积累，不能只保留成功案例。脚本检查记录一致性；它不理解科学内容，也不能认证日志来自真实执行。主控仍须将候选卡的task/draft/证据与本轮真实记录核对。

入库时保存实际证据字节至`evidence/<sha256>`，将卡中的路径重写为库内相对索引。卡正文规范化后的hash确定`cards/<sha256>.json`及`card_id=exp-<sha256>`；同卡重复添加幂等，内容变化产生新卡，旧卡不覆写。文件先完整写入临时文件再原子发布；现有对象若损坏或内容冲突会拒绝操作。

## 检索与实际注入

```bash
python3 "<SKILL_DIR>/scripts/experience_library.py" add --library "<LIBRARY>" --card "<CANDIDATE.json>" --evidence-root "<RUN_DIR>" --output "<ADD_RECEIPT.json>"
python3 "<SKILL_DIR>/scripts/experience_library.py" query --library "<LIBRARY>" --query "校准与单位" --tag "unit-consistency" --limit 5 --output "<RETRIEVAL.json>"
```

`query_cards`按标签与查询词匹配确定性排序，默认最多5张；相同分数按card_id排序。返回`manifest`固定卡ID/hash，`cards`保留匹配词与分数，`authoring_context`只含经验摘要、行动、再测结果、标签和局限，不包含证据路径或内容。库不存在时返回空结果，不虚构已有经验；卡或证据被篡改则拒绝检索。

主控把`authoring_context`注入下一轮作者/修订者请求，并保存完整检索回执。这些经验是需要对照当前数据核验的建议，不是新科学事实，不得覆盖冻结草案。作者需说明采用/不采用哪张卡及依据；若建议涉及目标、数据范围、必考步骤或评分政策改变，按当前主控决策规则处理。

自由文本摘要可能包含不该传播的信息，程序不能证明自动去除了所有答案或敏感信息。distiller只写可迁移方法经验，不复制输入表、样本值、正确答案、访问凭据或完整提交；库及证据始终保留于维护者侧，不进入solver公开白名单。即使摘要已经审查，也不将经历同题组反馈的长题表现当未见测试。

API：`add_card(library,candidate,evidence_root)`；`query_cards(library,query='',tags=(),limit=5,purpose='authoring',exclude_family_ids=())`。非authoring目的拒绝；可排除同题组检索但不能以此证明最终确认的独立性。新增概念的作者调用同一检索入口并保存注入回执，不自动创建额外研究或收费调用。
