# SEAM 算子上下文信息源

**从任务规格确认计算要求，从评测记录定位失败用例，再结合运行条件和源码判断原因。** 核对候选版本、评测模式、用例 UUID 和执行顺序后再比较两份结果。

本文盘点 SEAM `f317f4f` 的[工作流](../src/workflow/npu_kernelbench_custom_op.yaml)、[自主版](../src/autonomous/run_operator_agent.sh)和[共享评测](../src/eval/kernel_eval.py)。先按阶段查信息最早何时出现，再看[两条路径实际交给模型的内容](#两条路径实际交给模型的内容不同)。Controlled 的证据流和交付条件见[运行说明](controlled-operator.md)。

## 从读题到验收，每一步多知道什么

一个算子有多条测试用例（workload），每条用例用 `uuid` 标识。一次提交的实现叫候选（candidate）。同一候选可以跑多次，同一用例在不同运行方式下也可能得到不同结果。

| 最早时点 | 当时能回答的问题 | 信息从哪来 | 还不能确定什么 |
| --- | --- | --- | --- |
| 拿到题目 | 输入输出是什么，哪些形状、类型、可选参数和特殊分支要支持？ | `definition.json`、`workload.jsonl`，静态生成的用例摘要或任务卡 | 随机输入的具体值、参考实现能否运行 |
| 选实现方法 | 目标硬件、可用库、API 签名、对齐与同步规则是什么？ | 运行时探测、API 策略、技能文档、SQLite 知识库 | 某段代码在本机能否编译、跑对 |
| 还没有候选 | 输入能生成吗？参考输出的形状、类型、值域正常吗？ | 自主版可在 NPU 上抽查参考实现 | 未抽到的用例、参考算法本身的正确性 |
| 写出候选 | 打包的是否就是刚改的源码？编译卡在哪一行？ | 工作流打包与预检；自主版静态审查、快速编译 | 通过编译的代码会不会越界或算错 |
| 能运行候选 | 是输入、参考、启动还是输出出错？错在什么位置？ | `fast_iter run`、`fast_probe`、按需自测或官方 `smoke` | 局部通过能否推广到整套用例 |
| 完成一次正式评测 | 实际跑了多少，哪个 UUID 首先失败，哪些以前能过，全题是否通过？ | `full` 的 `feedback.json`、`traces.jsonl`、日志、历史最佳 | 哪一行源码导致失败，多个失败是否同因 |
| 失败后 | 单例还错吗？只错大尺寸吗？有越界、同步、输入共用问题吗？ | 失败分组、隔离或重复运行、二分、设备日志、sanitizer | 改动有效与否，仍要对照同一用例及新一轮 `full` |
| 交接或续跑 | 上一版测了什么、还缺什么、为何停止、从哪版继续？ | 工作流阶段记录与会话；自主版诊断、回放清单、检查点和调度记录 | 旧结论是否还适用于现在的源码和设备 |

## Eval 把判分、逐例结果和执行日志分开保存

[共享入口](../src/eval/kernel_eval.py)调用外部 `uv run npu-kernelbench eval --runner persistent`。外部评测器负责编译、生成输入、运行参考与候选、判断单例状态；SEAM 读取记录并计算整题结果。仓库没有外部评测器的完整实现，因此不能从 SEAM 摘要反推所有类型的容差、性能测量或合规检查细则。

### 先确认评的是哪一版，跑到了哪一步

| 信息何时产生 | 在哪里找 | 读法和限制 |
| --- | --- | --- |
| 启动前 | `solution.json`、[任务配置](../src/eval/task_config.py)生成的 `config.json` | `candidate_id` 取提交文件 SHA-256 前 16 位，标识提交内容，不标识编译出的二进制。已有配置优先；缺省为测参考性能、预热 0 次、迭代 1 次、种子 200，可由环境覆盖。 |
| 等待与执行中 | 工作区锁、[设备池](../src/eval/npu_pool.py)、`stdout.log`、`stderr.log`、`work/`、`profile/` | `full` 先取工作区锁，`auto` 再租卡；指定卡直接用。日志和构建、性能文件可能先于最终反馈出现。中断时可只剩日志或不完整记录。 |
| 每条用例结束后 | `traces.jsonl` 的 `workload` 和 `evaluation` | 按 UUID 对回输入、参数与容差。可有设备、时戳、`status`、`log`、`correctness`（最大绝对/相对误差、NaN/Inf）和 `performance`（双方延时、加速比、各次耗时）。失败时后两项可能缺失，不默认保存完整输入输出张量。 |
| 进程结束或受控超时后 | `feedback.json`，格式 `kernelbench.feedback.v1` | 记录模式、候选、命令、卡、预算、等待与耗时、退出码、构建摘要、得分、失败列表及文件路径。`build` 依据状态和日志推断；缺任务或候选可直接 `blocked`，没有正常指标。 |
| 与历史比较时 | `diff_from_best`、`best/score.json`、`best/solution.json` | 与此前最佳比较通过数、比例和失败 UUID 差集。只有完整且成绩更好的 `full` 才更新最佳，首次全零不建最佳。`fixed` 仅表示退出失败集合，缺跑或子集也能造成这种现象。 |

独立 CLI 默认写 `workspace/evaluations/<模式>-<时间>-<短 ID>/`，也可指定输出根，`--feedback` 另追加 JSONL（`blocked` 除外）。工作流有自己的目录结构，见下文。[兼容入口](../src/scripts/run_kernelbench_operator.py)在指定输出旁另建 `.eval` 目录并复制逐例记录。[默认超时](pi-operator-runtime.md)为 `full` 总计 2,400 秒，外层另等 60 秒，单例 900 秒、编译 600 秒；实际以该次 `timeouts` 为准。

### 进程正常退出、用例通过率、整题通过是三个判断

- `status=completed`、`exit_code=0` 只说明评测进程正常退出。`metrics.valid_evaluation` 只要求有状态记录，编译失败记录也算。读 JSONL 时会跳过损坏行。
- `workload_pass_rate` 是通过条数除以实际记录条数，无记录时为 0。`trace_complete` 只比较记录条数和预期条数，要求预期大于 0。它不校验 UUID 唯一性，核对覆盖还要看 `tested_uuids` 和 `coverage.missing_workloads`。
- `smoke` 默认只取前 2 条，全部通过也只能得到 `smoke_passed`。**只有 `full` 条数完整且每条都是 `PASSED`，`metrics.operator_passed` 才为真。** 例如只跑完 4/10 且全对，用例通过率为 100%，整题仍未通过。速度不直接参与 SEAM 这一步的聚合。

`failures[]` 保存失败 UUID、状态、推测的阶段与来源、输入规格、误差及原始路径。`shape` 实际装的是 `workload.inputs`，不是实测输出形状。`phase` 对部分状态会给 `unknown`；`origin`、`attribution` 等结合状态、错误文本、出错内核名和 stderr 猜测来源。**原始状态优先于归因。** 汇总的 `max_abs`、`max_rel` 为零时会写成 `null`，不能据此断定未比较或完全相等。

### 失败摘要缺少错误文本时怎样查

[汇总代码](../src/eval/kernel_eval.py)读取 `evaluation.error` 和 `evaluation.message`。当 `failures[].message` 为空时，按 UUID 查 `traces.jsonl` 中的 `evaluation.log` 和 `correctness`，再核对对应进程的标准输出与错误日志。

[工作流](../src/workflow/operator_benchmark.py#L1531-L1550)另从原始 `log` 或 `error` 提取前 300 字符到 `failing_workloads[].error`。同一次评测，工作流提供给修复角色的文本和直接读 `feedback.json` 可能不同。

## 写代码前，规格、知识和实测各有边界

### 题面能列出分支，参考审计能观察真实输出

| 来源和触发条件 | 能提供的信息 | 容易漏掉的部分 |
| --- | --- | --- |
| 两版启动时复制原题 | `definition.json` 有描述、输入输出、维度定义、参考代码；`workload.jsonl` 逐行给 UUID、`axes`、随机/自定义输入、张量列表、标量属性，有时有容差和性能基线。 | 逐例核对 `tolerance`。缺省阈值取决于评测器配置。 |
| [工作流 P0](../src/workflow/operator_benchmark.py#L857-L1014) 自动验证 | `workload_summary` 给出类型、秩、规模范围、标量取值、极小/极大和特殊分支的行号索引；专门检查部分 TopK 和 Scatter 非法参数。 | 主要靠显式输入规格。索引从 0 开始，不能直接当作 UUID。通过格式校验不保证数据语义正确。 |
| 自主版启动时用 [make_task_card.py](../src/autonomous/make_task_card.py) 生成或更新 `task_card/` | `api_desc.md`、`reference.py`、可选的 `custom_inputs.py` 展开源码；`cases.csv/jsonl`、`shape_matrix.csv`、`boundary_profile.json` 分别给逐例、分组和风险；`checklist.md`、`invalid_rules.md`、`metadata.json` 给检查项与索引。 | 能用 `axes` 解析部分符号维度；32 字节尾块、非末维、32 位索引和片上缓冲区（UB）风险都是估计。`invalid_rules.md` 是通用提醒，不会从正式评测删题。 |
| 同一张任务卡 | `required_cases.csv` 按微小、边界与参数分支、中等、最大规模分层列出 UUID 和选取理由。`question/` 是工程骨架，`validation/` 包含逐例容差、准备输入等本地钩子。 | 代表集不等于全集。[validate_task_card.py](../src/autonomous/validate_task_card.py) 按需编译骨架，写 `skeleton_compile.json`，不运行算法。 |
| 自主版 [reference_audit.py](../src/autonomous/reference_audit.py) 在主会话前按条件运行 | 无需候选。默认最多抽 4 例，逐例隔离运行输入生成及参考实现，写 `task_card/reference_audit.json` 和 `.md`。可见阶段、异常、耗时、输出形状/类型/元素数、有限值范围及 NaN/Inf。 | 可跳过或复用旧结果，`--eval-only` 不新跑。超时、非有限值、部分失败、全部硬失败分开记录。默认供参考，严格模式才因抽样全部硬失败而提前停止。 |

自定义输入可能由 `reference` 中的 `custom_inputs_entrypoint` 生成。若 `inputs` 缺少显式 `shape`，还需结合生成代码与参考审计确认形状和类型。

### 设备探测和知识库回答不同的问题

[工作流 P1 和 P1.5](../src/workflow/operator_benchmark.py#L608-L830) 检查 Python、PyTorch、`torch_npu`、设备、依赖、KernelBench CLI、CANN 路径和少数版本相关 API，保存阻塞项、警告和 `runtime/` 下的 `runtime.env`、`api_compatibility.json`、`configuration.json`。检测失败仍可进入配置，配置为 `ready` 不能替代探测结果。

自主版固定卡调度可用 [device_probe.py](../src/autonomous/device_probe.py) 做小张量运算；`npu_pool.py status` 只报告池内空闲、占用者和冷却时间，`run` 负责租卡运行命令，`cooldown` 标记暂避。分流时 `auto` 没有具体卡号，健康度可为未知。[CPU 生成输入的说明](npu-kb-cpu-inputs.md)记录了外部补丁。调度器默认设置 `NPU_KB_INPUT_CPU=1`，能对输入生成失败尝试切换，实际效果取决于外部安装。

[Ascend C 知识库](../knowledge/ascendc_8.3rc1/README.md)支持按接口、示例和错误码检索。运行 `python3 src/scripts/query_kb.py` 查询。各机器的覆盖范围取决于本机 CANN、已同步的资料和建库时生成的 `index/manifest.json`。

| 想知道什么 | [查询方式](../src/scripts/query_kb.py)与返回内容 | 如何核实覆盖 |
| --- | --- | --- |
| 写法和硬件限制 | `cards` 列卡片；`search "DataCopyPad 32B" --kind docs` 返回分级、章节、正文片段、路径和行号。`raw-docs` 列原文件。 | 检查卡片、原始文档和文档切片的数量与来源。 |
| 该调用是否有对应声明 | `symbol SetHF32 --limit 8` 先查名称，再补前缀或全文结果，返回类型、头文件、行号、签名和版本。 | 结合头文件路径与参数类型核实具体重载。 |
| 主机端与计算核如何配合 | `example MatmulCustomMultiCore --role kernel` 可按仓库和角色检索，给出样例名、调用、源码路径和预览；同名还可查 `host`、`tiling` 和 `readme`。 | 检查是否已同步对应算子库，以及命中的文件角色。 |
| 错误码代表什么 | `error 507015` 返回相关卡片、可能原因和检查办法，能定位到 `06_error_codes_and_sanitizer.md`。 | 对照设备日志和目标环境中的错误码说明。 |

三张内容表都有 FTS5 全文索引。查询脚本通过 `--json` 返回结构化数据，通过 `--db` 或 `SEAM_ASCENDC_KB` 指定数据库。Controlled 另可用 `--controlled-kb` 指定索引。默认库首次使用时自动解压，随附索引按仓库和本机 CANN 位置解析路径。若索引不可用，部分查询可退回[七张卡片](../knowledge/ascendc_8.3rc1/cards/)，无法获得完整的符号和样例。

[同步脚本](../src/scripts/sync_ascendc_docs.py)准备原文和样例，[构建脚本](../src/scripts/build_ascendc_kb.py)建索引和 `manifest.json`。自主版启动器可在缺库或默认库卡片更新时尝试重建；任务卡按算子名、参考代码和边界挑选卡片，`kb_context.md` 给路径、清单摘要、最多 6 个样例入口和 4 段各不超过 220 字符的文档摘录。`kb_hints.md` 主要作指引；这两份文件不会把整库自动放入模型。

[自主版提示](../src/autonomous/run_operator_agent.sh#L456-L460)要求写主机端或计算核前查样例或声明，编译报错或出现 `507xxx` 时再看快测的 `kb_hints` 并查符号或错误码。审查工具只检查 `research.md` 或 `notes.md` 有没有查询记录，缺失时给警告，不能证明模型读过或用对了资料。

## 有了候选，哪些工具能提供新观测

### 打包、审查和编译分别检查什么

- 工作流用 [operator_solution.py](../src/core/operator_solution.py) 按 `solution_spec.json` 打包真实源码，检查缺失、重复、路径和内容一致性。[API 预检](../src/core/operator_constraints.py)按[策略](operator_constraints.example.json)扫描候选 Python 代码。打包失败、候选不合格或 API 违规时可以在正式评测前阻断，此时看阶段错误，不沿用上一轮成绩。详见[候选打包规则](operator-solution-packaging.md)。
- 自主版的 [review_solution.py](../src/autonomous/review_solution.py) 可主动调用，退出时有工作区候选也会自动执行。`review.json` 包含源码漂移、调试残留、边界与同步、Python API、原地修改风险、知识查询记录、同候选累计测试和缺失代表用例。测过不等于通过；审查返回码本身不阻断 `full`，最终选中的也可能是 `best/`。
- [fast_iter.py](../src/autonomous/fast_iter.py) 的 `bootstrap` 用 [fast_bootstrap.py](../src/autonomous/fast_bootstrap.py) 从提交包重建 `fast_build/`，留 `fast_bootstrap.log`、源码和 `kernel.so`；`build` 同步工作区源码做增量编译，留 `fast-build.log`，失败时可能附错误摘录、匹配签名与规则提示。找不到快编产物时会寻找旧评测或临时构建目录，不能只凭 `candidate_id` 断言加载了哪份二进制。

### 快速运行比正式摘要多给出错位置，也改变了运行条件

| 问题 | 工具和前提 | 新证据及限制 |
| --- | --- | --- |
| 哪些用例跑过？ | `fast_iter.py run`，需已构建。`first` 取开头，`gate` 用代表集，`matrix`、`edge` 按类型和边界选样，`auto` 优先回放失败和回归用例，`--workloads` 点名 UUID。 | `fast_eval/result.json` 有候选、卡、选集、实际/缺失 UUID、状态、逐例 `records` 和日志。默认 `--limit 2`，`--suite all` 也受限，`--limit 0` 才取全套。即便全跑也不是官方验收。 |
| 输入、参考还是候选出错？ | 在 `fast_build` 路径上运行 [fast_probe.py](../src/autonomous/fast_probe.py)，调用外部 `DefaultEvaluator`。 | 给 `stage`、异常、参考与候选输出形状/类型和耗时。失败时可有整数输入的范围、零值、相邻重复与样本。可用本地 `validation/checks.json`、`prepare_inputs.py`、`module.py` 覆盖容差、输入或参考；此探针关闭反作弊检查。回退到旧 `eval.py` 时不保证有这些字段。 |
| 具体错在哪些元素？ | 有可比较的候选和参考张量时看 `error_details`。 | 可见首错、最大误差和多个高误差坐标、双方数值、坏点比例、集中维度、分位数及全零、反号、NaN/Inf 模式。形状不同就先报形状差异。若探针阈值解释不了外部判定，`mismatch_basis` 可能只标热点，不能当作真正超差点数。 |
| 同一输入会反复错吗？ | `--repeat 2` 尝试分别复算参考和候选；发现输入输出共用存储且原比较通过时，满足条件才会用独立输入复核。 | `repeatability` 比较各自两次结果；`aliasing` 区分发现共享、完成复验和检出假过。未执行复验不能当作排除风险。 |
| 单例能否复现？ | 快编路径 `--isolate` 每例独立进程，设置 `ASCEND_LAUNCH_BLOCKING=1`。批跑遇运行、超时、启动错误或缺记录时默认可自动隔离首例。 | 查看 `isolated_repro`、`plog/` 设备日志和 `stdout.log`、`stderr.log`。阻塞可能改变时序。自动隔离也可能补回批跑未写出的记录。 |
| 到多大才会错？ | `fast_iter.py bisect` 将已有用例按规模排序，隔离测试。 | `fast_eval/bisect.json` 给测试步骤、通过与失败边界、参数差异。若失败随类型或参数跳变，二分不能保证找到最小反例。 |
| 是越界、未初始化还是同步问题？ | [run_sanitizer.py](../src/autonomous/run_sanitizer.py) 需要 `mssanitizer`、快编产物和 UUID，可选 `memcheck`、`synccheck`、`racecheck`、`initcheck`。 | 默认 `analysis/sanitizer.json` 和工具日志记录状态、错误数、首错、内存区域、可用的文件行号；可结合 `gm_map.json` 将全局内存地址映射到张量与偏移。跳过、超时、无调试信息或未插桩时不能据零错误排除问题。 |
| 题目没覆盖的构造能不能测？ | [selftest_eval.py](../src/autonomous/selftest_eval.py) 按需运行自行编写的 `selftest/run_selftest.py`。 | `evaluations/selftest-*/` 留退出码、日志和可选的用例、覆盖与失败明细。[selftest_guard.py](../src/autonomous/selftest_guard.py) 首次冻结计划、用例和脚本哈希，变更需申请与批准。仅作诊断。 |

`fast_eval/` 默认复用，`--eval-dir` 可分开保存。`--feedback` 可把快测以 `kind=local_smoke` 追加到 `feedback.jsonl`，它保留失败详情但不包含全部成功记录。该文件还可混有 `smoke`、`full`、`selftest`；比较结果前需核对 `kind` 和候选。自主版启动器的最终全测另写 `final-feedback.jsonl`。

比较快测与正式评测时，先核对候选、输入、选例、模式和同步方式。快测返回的误差坐标只说明本次运行，不能直接补作另一份正式记录的证据。

### 失败后，有的工具重跑，有的只是重新解释

| 工具 | 什么时候触发 | 保存和传递什么 |
| --- | --- | --- |
| [explain_failure.py](../src/autonomous/explain_failure.py) | 诊断时先运行；也可单独读现有结果。按更新时间在最终反馈、中途反馈和快测中选活动来源。 | `analysis/evidence.json`、`failure-card.md`、`questions.json`、`unknowns.json`：编译首错与源码上下文，故障核、错误码和设备日志，首个目标 UUID，按状态/类型/可选输入/属性分组，过与不过的差异、疑似连锁错误、已知与待查项。分类 E0 至 E6 依次为构建、运行、形状、数值、环境、参考、流程。 |
| 诊断中的 `--probe`、`--sanitize` | 有目标 UUID、非构建或参考错误、未明确是输入生成失败时可隔离复测。运行错误时还可能对照小用例或自动选择内存/同步检查。 | 单例结果写 `fast_eval_probe/`，诊断提取摘要。另一路是快测批跑自动隔离后遇 `507015` 等信号时可能触发 `memcheck`，写 `fast_eval/sanitizer.json`。两处都不代表已执行全部检查。 |
| [diagnose_agent.py](../src/autonomous/diagnose_agent.py) | 自主版最终未过时自动尝试；开发中也可手动调用。先做上面的规则分析，再尝试[只读 Pi](../src/autonomous/pi_readonly_agent.py)。 | `diagnosis.json/.md`、兼容的 `plan.json` 给故障阶段、证据、假设、置信度、下一项检查；`agent_used` 区分模型和规则回退。独立的 [failure_analyst.py](../src/autonomous/failure_analyst.py) 只看失败卡前 8,000 字符，也能写计划，当前启动器不调用它。 |
| [replay_full.py](../src/autonomous/replay_full.py) | 启动器检测到本次新增最终反馈时生成；未新增则清理旧回放清单。 | `replay.json` 含当前失败、历史失败、本次不再列为失败的回归保护集、停滞或反复及建议命令。默认不重测，显式 `--run` 才执行；`--print-next-action` 输出交接摘要。 |
| [checkpoint.py](../src/autonomous/checkpoint.py) | 已有候选时按需调用。 | `checkpoints/<标签>/` 保存提交包、源码、`notes.md`、`research.md`、`experiments.md` 和元数据。它不编译、不验分、不自动恢复。 |
| [triage_agent.py](../src/autonomous/triage_agent.py) 与[批量调度器](../src/autonomous/schedule_operator_runs.py) | 尝试结束后分流。综合 `run.json`、本次有效的最终反馈、局部与最佳成绩、参考审计、诊断、审查、轨迹和可用的单卡探测。 | `triage.json` 给规则基线、判断依据、`done/stop/resume/retry_api/retry_clean_card` 和续跑目标。是否实际追加预算、换卡或仅复评由调度器决定，查 `status.tsv`、`launcher-a*.log`、`summary.json`。 |

## 两条路径实际交给模型的内容不同

**直接提供**指进入本次提示的文字或结构化数据；**可读**指文件存在且角色能调用工具读取；**可生成**指还要执行命令才有新证据。模板要求看过、模型自述看过、会话里有对应工具返回，也要分开判断。

### 工作流按角色保留会话，阶段摘要只传一部分

按 [YAML](../src/workflow/npu_kernelbench_custom_op.yaml) 和[提示渲染器](../src/workflow/bridge.py#L285-L398)，P0、P1、P1.5 和打包、评测、规则分类由程序运行。四个角色共享工作区，各自保留会话；同一角色可看到自己的前文，不自动获得其他角色的聊天。

| 模型接手时点 | 直接提供 | 仍须另读或另做 |
| --- | --- | --- |
| P2 分析，`main_engineer` | 题目路径、类型与规模摘要、环境探测和配置、策略路径、技能入口。 | 题面和工作负载原文、技能正文、头文件等。输出描述数学语义、API 证据、如何分块和搬运、尚未确认的假设。 |
| P3 需要重建，`main_engineer` | 完整 P2 输出 `previous_outputs`、运行时信息、候选与源码路径。 | 读写真实源码和 `solution_spec.json`。已有候选可用时可跳过生成。 |
| P3 未通过，`error_analyzer` | 本轮评估对象、规则分类、运行时对象、进程摘录和诊断文件索引。 | 原始日志、逐例记录、分析或构建文件；短探针可选。它选择修环境、修代码或停止，分类中的 `timeout_analyzer` 不是另一个运行角色。 |
| P3 修复 | 环境修复拿环境、评估和分析对象；算子修复拿评估、分类、失败分析、题面与日志摘录、三份技能全文。 | 都需按路径读原件。改代码后重新打包，下一轮才有新评测。 |
| P4 报告，`main_engineer` | 复用主会话，新增算子名、输出目录和通用阶段摘要。 | 报告要求读取实际 `feedback.json`，不能假设全文已经注入。报告生成失败也可进入 `complete`，验收仍看 `operator_passed`。 |

三份[技能](../.skills/)分别覆盖迁移与工程骨架、数值与布局、事件同步。P2 和准备阶段仅给名称及来源；修复算子才注入入口全文。通用摘要会删去 `api_evidence`、`ascendc_design`、`documentation_sources` 等大字段，阶段单独映射的输入仍可能包含它们。[校验器](../src/workflow/validators/)能返回格式和部分领域字段错误，不验证设计论证或推导本身。

实际评测目录为 `输出根/evaluations/iteration-<轮>/eval-<ID>/`。除共享文件外，[工作流评测层](../src/workflow/operator_benchmark.py#L169-L342)还保留只读候选与 `candidate_manifest.json`、`process.json`、`summary.iteration-*.json`、`failure_manifest.json` 和 `diagnostic_artifacts.json`。可查来源哈希、设备与资源、运行顺序、首错、未执行数、超时候选和原件路径。

`failure_manifest.json` 按失败状态各列前 5 个代表 UUID；另附的 `trace_sequence` 取执行顺序前 200 条，每条留日志前 400 字符。`cascade_failure_count` 只统计首错之后的失败，不证明连锁因果。诊断文件索引列出已收录的路径和遗漏数量，不包含原件全文。

输出根的 `iteration_history.json` 记录评测轮次；`run-root/<run-id>/` 记录状态、阶段输入输出、事件及 `sessions/`。[外层 `seam_workflow`](../src/workflow/pi/src/plugin.ts) 可查状态、等待或重开已有聊天，恢复聊天不会重跑阶段。[批量入口](../src/workflow/run_operator_levels.sh)的报告和 `launcher.log` 反映启动结果。

### 自主版每次启动新会话，靠文件和交接摘要续跑

| 时点 | 启动器自动做什么 | 模型直接收到什么 |
| --- | --- | --- |
| 开发前 | 准备或复用工作区、任务卡、知识库索引和有条件的参考审计。 | 题目、路径、设备、截止时间、工具用法和读取指示。`task_card/`、参考审计、知识库正文要自己读。快测、额外 `full`、自测、检查点等命令列在提示里不等于执行过。 |
| 开发后 | 审查工作区候选，优先选满分 `best`，否则尝试当前包，缺失或编译失败时可回退到 `best`。所选包通过编译检查才跑最终 `full`。 | 这些动作可发生在开发会话结束后。`输出根/run.json` 记录 Agent、审查、编译、全测的退出与耗时等事实，不会自动变成上一会话的新消息。 |
| 诊断与预算内修复 | 未通过时尝试诊断；有候选且编译检查通过才加 `--probe`。非 `eval-only`、预算足够且未明确归因环境、输入或参考时可开修复会话，再做最终评测。 | 诊断 Pi 收到文件路径和输出要求，自行读证据。修复 Pi 直接拿[下一步摘要](../src/autonomous/replay_full.py#L148-L260)：编译未过时优先给编译错误，否则可有分数、目标 UUID、回归用例和诊断摘录。完整失败卡、原件与源码仍需读取。 |
| 分流与续跑 | 规则先分流，可选只读 Pi 复核。调度器决定是否重启。[自主版入口](../src/autonomous/pi/src/agent.ts)每次开发或修复新建会话。 | 分流 Pi 收到基线和公开证据 JSON 前 5,000 字符。续跑提示嵌入 `resume_goal` 与下一步摘要；旧聊天不自动恢复。可查 `输出根/sessions/`、提示文件、`agent.log` 和工作区笔记。 |

[续跑启动器](../src/autonomous/run_operator_agent.sh#L357-L374)先从上一轮 `triage.json` 提取目标，再删除旧文件，避免调度器误用上轮决定。因此提示虽然要求读 `triage.json`，新会话开始时能拿到的通常只有写入提示的目标，未必能读到上轮完整理由。

### 256K 的模型窗口不代表一次能读到 256K 的证据

- 目标环境为 Qwen3.8 27B Dense BF16，给定上下文 256K、thinking `xhigh`、`preserve_thinking=true`，思考与回答上限分别为 262,144 和 131,072 token。两份现有 Pi 入口（[工作流](../src/workflow/pi/src/pi-agent.ts)、[自主版](../src/autonomous/pi/src/pi-agent.ts)）声明 `contextWindow=262144`、`maxTokens=16384`、`reasoning=false`，未显式传上述思考配置。不能将几个上限相加，也不能仅据入口确定服务端实际保留多少历史。
- [角色工具表](../src/workflow/pi/src/operator.ts)中开发与修复角色有 `read/find/grep/write/edit/bash/subagent`。工作流错误分析可用 Bash 和查询子 Agent，没有 `write/edit`。自主版诊断、分流及查询子 Agent 只有读和搜索工具；子 Agent 只收到调用方给的提示，不继承父对话。脚本通常由启动器或 Bash 调用，不是每个角色都能直接运行。
- 两边安装的 Pi SDK 1.11.0（`pi-coding-agent/dist/core/tools/`）对一次文本 `read` 默认限制 2,000 行或 50 KiB，可分页。`find` 默认 1,000 项，`grep` 默认 100 个匹配、每行 500 字符，两者也受 50 KiB 限制。
- 两版 Pi 都按顺序执行工具。`bash` 等命令结束才返回结果，运行中写到磁盘的日志不会实时进入同一会话。工具只返回先 stdout 后 stderr 拼接的前 64 KiB，stdout 过长时 stderr 可能完全不可见。两版的本地执行器（[工作流](../src/workflow/pi/src/process.ts)、[自主版](../src/autonomous/pi/src/bash.ts)）默认在合计输出超过 8 MiB 时终止命令。[两版执行环境也不同](pi-operator-usage.md#工具与会话)。
- 工作流算子修复模板取题面前 6,000 **字符**、用例文件末 6,000 字符中的前 12 行、P2 分析末 9,000、评估摘要末 7,000、失败分析摘要末 5,000、stdout 末 3,500、stderr 末 7,000、进程信息前 4,000 字符。用例摘录可能从半行开始，也不按失败 UUID 选择。诊断索引提示限 10,000 **字节**。
- [工作流历史摘要](../src/workflow/pi/src/history-compactor.ts)最多留 5 轮。渲染的单条提示超过 262,144 **字节**时，先缩到最近 2 轮，再去掉上述 stdout、stderr 和评估摘要摘录，仍超限只告警。这不是整个角色会话的 token 上限。
