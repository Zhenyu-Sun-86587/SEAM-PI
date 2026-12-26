# Controlled 单题开发与无卡验收

Controlled 在 [Workflow 的 Pi](../src/workflow/pi/) 上运行。Controller 是确定性程序，负责准备工程、选择检查、管理写权限、预算和证据。主开发负责算法、Host、分块和 Kernel，先知独立调查具体问题。默认启动命令仍选用旧 Workflow，Autonomous 继续使用独立的 npm 依赖。

接手 Abs 试跑和真机适配，先读[真机交接](controlled-npu-handoff.md)。本次八卡实验和本地运行入口见[真机实验简报](controlled-npu-report-20261225.md)。本文说明当前行为与复现方式。

## 在设备机启动

准备 Linux、Node 24、npm、Python 3.10+、uv、NPU KernelBench 和可用的 CANN、PyTorch、torch_npu 环境。设备环境应支持 `uv run npu-kernelbench eval`。主开发和先知的工具不提供 Bash。构建器会执行源码，参考抽查也会运行题面中的 Python。应使用可信题面、独立低权限运行环境和受保护的运行目录。工具的路径检查只约束 Pi 工具调用，无法隔离本机原生代码。

主开发和先知使用同一服务，以部署的 Qwen3.8 27B Dense BF16 模型 ID 为准。服务需支持流式 Chat Completions、工具调用和同源的完整对话计数。将密钥留在环境变量中。回环地址可省略密钥。

### 先检查模型服务

从仓库根目录执行。检查命令无需 NPU 或算子题面。它通过正式 Pi 客户端发送一条合成消息和一个 `ping` 工具定义，最多生成 128 个 token，不执行工具。

```bash
npm --prefix src/workflow/pi ci --ignore-scripts
npm --prefix src/workflow/pi run build
export SEAM_BASE_URL=http://127.0.0.1:8002/v1 SEAM_MODEL=qwen3.8-27b
export SEAM_API_KEY_ENV=LOCAL_QWEN_KEY
npm --prefix src/workflow/pi run -s check:controlled-model
```

检查输出中的 `ok`、`counter`、`counted` 和 `prompt_tokens`。计数和服务端用量不一致、缺用量或请求被拒绝时，命令以非零状态退出。`thinking_received` 仅表示客户端是否收到思考块，模板是否按预期生效还需结合服务端检查。

| 环境变量 | 可选值与用途 |
| --- | --- |
| `SEAM_CONTROLLED_EFFORT_FIELD` | 默认 `top-level` 只在顶层发送 `reasoning_effort=xhigh`。`template` 只放进 `chat_template_kwargs`。`both` 恢复双写。三种配置均保留 `enable_thinking=true` 和 `preserve_thinking=true` |
| `SEAM_CONTROLLED_TOKENIZER` | 默认 `auto` 先请求 `POST /tokenize`。遇到 HTTP 400、404、405 或 422 时，尝试同一服务的 `POST /v1/chat/completions/render` 并按 `token_ids` 计数。成功后沿用该接口。可设为 `tokenize` 或 `render` 固定接口 |
| `SEAM_CONTROLLED_THINKING_TOKENS` | 仅供预检。填非负整数测试服务是否接受顶层 `thinking_token_budget`，输出中的 `thinking_token_budget_requested` 是实际请求值。正式运行改用预算文件的 `thinkingTokens` |

两条计数路径都带上消息、工具定义和思考模板参数。鉴权失败、限流、计数无效或服务无法完整计数时，宿主停止生成。若部署只支持模板内的 `reasoning_effort`，先 `export SEAM_CONTROLLED_EFFORT_FIELD=template` 再复跑检查。正式运行沿用相同的服务、模板和计数配置。

### 启动算子任务

```bash
bash src/workflow/run_operator.sh /path/to/level1/GELU /path/to/npu-kernelbench \
  --workflow controlled --target-soc Ascend910B3 --device auto \
  --python "$(command -v python)" --operator-output-dir "$PWD/operator_runs/gelu-ctrl-001" \
  --run-id gelu-ctrl-001 --provider local-qwen
```

每次用新的输出目录和 ID。从零开发只复制 `definition.json`、`workload.jsonl` 和可选的 `config.json`。每一行 workload 必须有唯一且非空的字符串 `uuid`。

## 运行小批次

`run_operator_levels.sh` 默认保留旧工作流。加 `--workflow controlled` 后，每题使用独立的 `trial-*` 目录。命令中的 `TASK_ROOT` 只应包含本批次允许评测的公开题目和 workload。按每个 level 中目录名排序，`--count` 限制题数，不截取每题的 workload。

```bash
bash src/workflow/run_operator_levels.sh "$KB_ROOT" \
  --workflow controlled --task-root "$TASK_ROOT" --levels level1 --count 2 \
  --target-soc "$TARGET_SOC" --device "$SEAM_ASCEND_DEVICE" --python "$PYTHON" \
  --controlled-budget "$LIMITS" --output-root "$BATCH_OUTPUT"
```

查看输出根目录的 `operator_batch.jsonl`、`operator_batch_report.md`，以及每题的 `launcher.log`。状态包括 `complete`、`failed`、`blocked` 和 `launcher_error`。单题未交付仍继续处理后续题，批次退出码非零。启动失败、状态缺失和发布文件不一致单独归到 `launcher_error`。已有报告目录拒绝覆盖。交付仍须逐题核对两份完整评测和必要的独立输入结果。

单次宿主超时在 JSONL 的 `timeouts` 字段单列，包含阶段、冻结版本、候选哈希和相对于该运行目录的原件路径。Markdown 在相应阶段显示超时次数。完整观测中的数值结果与没有判定的尝试分开统计。

批次表将服务端实报输出、预算扣费和缺失用量的请求数分列。JSONL 的 `generated` 沿用累计扣费口径，`reported_generation` 取各次请求的输出用量之和，`missing_usage` 为缺少完整用量的请求数。模型流因墙钟预留而中止时，Controller 将其归入预算耗尽。服务端未返回最终输出用量时，实际生成量未知。

## Prepare 直接交给可编辑的开发会话

Prepare 不调用模型。P0 校验输入，P1 并行探测环境、检索资料和抽查 CPU 参考，P1.5 配置运行环境。检查通过后，`controlled_init` 在新工作区创建骨架，直接进入 `controlled_develop`。缺设备时状态为 `blocked`，不会创建骨架或请求模型。

| 开发首轮收到的内容 | Controller 提供到哪里 |
| --- | --- |
| `specification`、`workloads`、`first_case` | 原始题面、参考、约束和评测配置；按全部用例统计输入类型、dtype、秩、各维范围、元素数极值及对应 UUID、末维非 32 字节对齐次数、标量、列表长度、缺省参数和容差。各维极值不一定出现在同一行。 |
| `reference_sample`、`environment` | 小型合成 CPU 输入上的输出形状、数值范围、别名和原地修改提示，仅供诊断。设备、编译器、CANN 版本和评测器默认容差以实际探测为准；读不到的字段留空，手册里的典型值不能当成实测值。 |
| `knowledge` | 按公开参考入口的操作、题面类别和通用技术主题选择 SDK 声明和技术卡。保留来源、行号、版本和缺项。 |
| `scaffold`、`sources` | `solution_spec.json`、Python 入口、PyTorch 注册和通用启动框架。参数顺序来自题面，保留缺省位置。类型不明、变长列表等列入 `unresolved_inputs`。模型核对传参和返回值，完成输出分配、启动参数、分块、搬运、计算、同步和精度处理。 |

主开发在同一个会话里规划、编辑、提交，不用先交一份只读 Plan。普通修复只补充新证据。换算法用 `replan` 说明原因，Controller 保留源码和本轮证据，用新的开发会话继续，不会重新生成骨架或解除暂停。

Host 先引入 CANN 的 `acl/acl.h`，避免部分 torch_npu 版本的内置头文件先定义同名 include guard。可查询本机公开的设备编号、设备信息接口和核心数属性。设备端 `TPosition`、`QuePosition`、`HardEvent`、`TEventID`、`pipe_t` 只显示对应类型声明。架构条件分支中的枚举项省略并标为 `partial`。矩阵类型 `MatmulType` 只显示模板参数和前置声明。未开放这些文件中的实现或其他符号。

### 知识库只提供接口和通用技术资料

在本机 Ascend910B2C、dav-c220-vec 上，可选用 `SEAM_CONTROLLED_SDK_CHECKS` 附加通用接口编译记录。从配置好评测环境的仓库根目录执行，输出目录需为新路径。

```bash
PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON" -m scripts.probe_ascendc_overloads "$PROBE_OUTPUT"
export SEAM_CONTROLLED_SDK_CHECKS="$PROBE_OUTPUT/summary.json"
```

探针对 SDK 的向量一元和二元公开接口做模板显式实例化，限同型 LocalTensor 和计数参数签名，不提供函数体、调用示例或算子实现。Prepare 校验 SoC、SDK 版本、接口头 SHA-256、符号及声明行，只把列举类型的 `compiled` 和 `rejected` 写入对应重载的 `type_check`。未测试组合和无法得出结论的编译器内部错误不列入两者。能实例化不代表语义或运行正确。未设置该变量时保持原检索流程。

资料默认取自 `knowledge/ascendc_8.3rc1/index/kb.sqlite`。首次运行若缺少默认库，P1 会在本地解压[仓库随附的知识库](../knowledge/ascendc_8.3rc1/README.md)。已有本地索引会保留。可传 `--controlled-kb /path/to/kb.sqlite` 指定其他索引。指定路径不存在或默认库与压缩包都缺失时，使用卡片并标明缺项。工作流包绑定检索代码、卡片和索引清单。

首轮、主开发和先知的 `lookup`、编译报错和运行错误码补查共用[同一套来源规则](../src/workflow/controlled/knowledge.py)。通用库的 `official_doc` 包含算子模板，同名符号也可能来自 `op_kernel`。Controlled 只选指定的 SDK 接口头和审阅过的卡片章节，不向模型提供任意文档正文、算子源码样例、历史答案、其他运行的笔记或成绩。此限制作用于模型的信息入口，不能隔离本机执行的代码。

- `symbol` 查接口和重载。索引负责定位头文件，能读取目标机对应头时优先从该头提取声明（`target_header`），其余标为 `index`。`partial` 标识不完整的类型摘要。索引可能缺少重载，应以目标机编译结果为准。
- 编译首错为头文件缺失时，`sdk_include_candidates` 只列编译日志中实际出现的 SDK `-I` 根下、符合公开接口白名单的同名文件相对路径。同一文件的多个入口保留目录层数最少的写法。该字段不给出头文件正文，也不保证所有编译目标都能包含该文件。
- `search` 查技术卡和接口；`example` 只查卡片里的通用 API 用法；`error` 查设备错误码。同一会话重复查询只返回原证据 ID，可用 `evidence` 分页重读。
- 接口和卡片各自按完整条目装入首轮。超出预览的条数记在 `declarations_omitted`、`cards_omitted`。用 `evidence` 的 `card`、`research`、`environment` 读取本次准备的完整资料。
- 设备标量别名从本机 CCE 指定的类型头读取。队列位置枚举按所属命名空间区分。设备属性取自选定的 torch_npu 进程。若设备名与目标 SoC 一致，平台配置中可查的 UB 容量另列为 `cann_platform_spec` 并标注文件来源。
- 编译观察用首错计算签名。单次构建中其他带位置的不同报错另存为 `additional_errors`，最多 15 条。首错指向的构造函数、枚举类型、缺失模板、缺少实参的类模板或编译器建议的符号也按相同的来源规则检索。
- Host 侧 ACL 查询返回的 `aclError` 和 `ACL_SUCCESS` 取自本机公开头 `acl_base.h` 或 `acl_base_rt.h`，只保留类型别名和常量声明。

## Controller 在工具轮结束时判断进度

一次模型回复中的一批工具算一轮。每次进入开发或调查阶段重新统计，Pi 在阶段内压缩、重建或重试格式时不清零。Controller 在工具返回后干预，无法在单次模型生成中途催促。[当前阈值](../src/workflow/pi/src/controlled/progress.ts)仍需在更多任务上检验。

| 观测 | 动作 |
| --- | --- |
| 可编辑时，连续 4 轮或累计生成 16,000 token 未实质编辑 | 若还没提醒过，提示优先形成可编译候选。持续读到新资料可以继续研究。 |
| 声明的源码都存在、非空且不含 `SEAM_TODO` | 在实质编辑后提示一次 `submit`，不自动提交，也不视为已编译。 |
| 文件已齐备，连续两轮原样重写且无新证据或实质编辑 | 本次回复暂时隐藏工具，请求主开发给出提交、求助或停止的决定。不会自动提交或跳过评测。 |
| 本步的首次提交提示后又生成至少 16,000 token，本轮有实质编辑且无新证据 | 再查一次文件是否齐备。若仍齐备，暂停一轮工具，请求主开发决策。中间编辑不清零这段计数，摘要消耗仅计入总预算，调查和暂停阶段不触发。见 `tool_turn` 的 `request_decision` 与 `decision_delay_tokens`。 |
| 可编辑时，连续 2、4 轮既无新信息也无实质编辑 | 先要求指出阻塞点，再提示即将交还控制权。第 6 轮触发独立调查。 |
| 先知连续 2 轮没有新证据 | 提示给出结论或缺失的检查。连续 4 轮仍无新证据时，以 `investigation_stalled` 交还 `unresolved`。 |
| 显式设置了单次委托和思考额度，工具轮后先知剩余额度大于 0 且不超过两次思考上限之和 | 记录 `request_finding` 和 `oracle_tokens_left`，下一次回复暂停工具，要求按证据返回 JSON，资料不足时明确未解决。保留原有证据核验、预算和停滞终止规则。委托或思考上限为 null 时不触发。 |

新信息包括未见过的声明或技术卡、新读到的非空文件或证据页，以及新的有效实测结果。仅换检索词、重发同一预测或给相同测量换 ID 不算。`substantive` 表示写入非空内容且去掉空白后有变化，不能证明代码语义正确。任意文件内容变化都会撤销旧构建的授权。暂停期间不催促主开发编辑。

同一角色的同一 Pi 会话跨修复步骤保留已见声明和卡片，包括 Prepare 的首轮预览。重新进入修复步骤只重置本步进度计数。新建会话才会重置该角色的已见资料。先知可读本次运行此前失败的摘要和差异，摘要不再附带无权引用的旧版本 ID。

Pi 每轮只展示当前角色可用的工具。没有本版诊断库时隐藏 `replay`、`compare_runs`、`oracle_probe`；暂停时隐藏 `write`、`edit`。先知的实验次数用完后对应工具也消失。同批调用按顺序重新检查权限，例如先编辑再重放会拒绝重放。

## 哪些结果可以交付

worker 根据[阶段图](../src/workflow/npu_kernelbench_controlled.yaml)的顶层 `dispatch` 执行 Controller 选择的下一步。旧版的五轮修复上限只适用于旧 Workflow。

1. 主开发编辑 `sources/` 和 `solution_spec.json`，按[打包约定](operator-solution-packaging.md)列举文件和入口，`definition` 与题名一致。用纯 JSON 回复 `{"action":"submit"}` 提交候选，可附方案摘要 `summary`、分支 `branches` 和输入风险 `input_risk`。
2. 程序复制源码、记录差异、调用共享打包器和 API 预检。分目录工程默认用 `cmake`，KernelBench 生成 `CMakeLists.txt`；独立的单个 `.asc` 需显式指定 `spec.build_method="bisheng"`。非法构建方式、已声明源码中残留的 `SEAM_TODO`、Python 语法错误直接回到开发会话，不占用构建次数。每次修改立即撤销当前验证状态。工作区中的 `solution.json` 只在最终交付时创建。
3. 编译错误、快测反例和新增全测错误回到同一个开发会话。快测考虑分支两侧、旧反例、相邻通过例和基础代表例。缺少数值错误日志时单独复测坐标与双方数值。快测通过时进入共享的 `full` 评测。诊断工具不支持时也可以转入全测，已承诺的异步回归必须先完成。
4. Controller 对照题卡逐行检查原始记录。当前版本需满足进程正常退出、`full`、`metrics.operator_passed=true`，以及预期 UUID 各出现一次且全为 `PASSED`。随后在新的任务、构建和缓存目录从冻结源码重新打包，要求候选哈希相同，再进行第二次独立全测。输入共享有风险时，参考和候选还需使用独立副本逐例复核。宿主在内存中核对两次获准的全测、已承诺的异步回归及输入复核均属于当前冻结版本且全部通过后，再写出最终交付文件。
5. 运行结束后查看 `run-root/<runId>/state.json` 的 `status`、`state.controlled.reason` 和 `state.controlled.recovery`。只有成功写出 `workspace/solution.json` 才会记录 `complete`。环境或服务不可用时为 `blocked`。无可验证方案、预算耗尽或无法取得有效评测时为 `failed`。原始反馈、最佳实测快照及反例保留在运行目录，失败版本不会发布。

`full` 或 `verify` 进程异常退出、触及单次 `fullSeconds`，或只写出按原顺序通过的部分用例时，每个冻结版本最多自动重试一轮，从全新的 `full` 开始。重试仍消耗构建和设备时间，并预留复验额度。重复 UUID 或损坏行不算可重试的截断记录。整题或阶段超时、明确的环境或参考实现故障不走这条路径。复验出现有效反例时撤销首测通过态，保留两次证据并调查冲突。解决后仍需重新通过两次全测。

同一冻结版本的两次 `full` 都达到宿主的单次执行时限时，Controller 记录两份超时证据。还有修复和完整复验预算时，以 `repeated_full_timeout` 返回主开发会话。仅改注释或空白后重交同一实现会停止，记录 `repeated_evaluation_timeout`。这条路径不以复验超时、等卡耗尽或残缺 trace 作为候选错误的证明。快测遇到宿主超时且无待验证回归时，可提交相同候选做完整评测。

共享评分格式仍为 `kernelbench.feedback.v1`。原始分数可能为全过，例如重复 UUID 顶替一条缺测用例或写完记录后进程异常退出。交付以 Controller 的最终状态为准。

主开发申报的输入风险随候选完整哈希保留。真实观测标出共享风险，或对照中出现独立副本失败时，本题之后的交付都要复核。Controller 按 UUID 比对独立副本的种子、初始输入指纹与任务配置及各次已知观测。旧版 `input_sha256` 与采样指纹算法不同，只保留在原始记录中。如果两次全测合起来仍缺少某个 UUID 的种子或 `input_fingerprint`，宿主在同一张卡上先补跑普通输入基线，再跑独立副本。两者都沿用题面的原始顺序，包括看起来像数字的字符串 UUID。输入矛盾记为 `blocked/independent_input_mismatch`，独立副本暴露的假过记为 `failed/shared_input_false_pass`。

### 快测怎样覆盖本次改动

对已被评测器判为 `INCORRECT_NUMERICAL` 的诊断输出，`exact_unequal_by_flat_chunk` 给出展平后最多四个连续分段各有多少元素与参考值不完全相等。长段在前，计数包含 NaN 和容差以内的小差异。是否通过仍由 KernelBench 原有检查决定。

代表快测若触及宿主时限，Python 可能仅写出部分 trace。Controller 保存绑定候选和版本的 `timeout-*` 证据。没有待履行的回归时，可在剩余预算内转入正式全测。部分结果不得作为通过证据，存在强制回归时也不能以全测代替回归。

异步快测中若候选报运行错误，紧接着参考实现也报错，Controller 会在新进程中用原设备、顺序和输入重放到候选故障为止。只有失败前缀完整、可比且逐行判定和阶段一致时才以重放证据进入修复或冲突处理。原混合结果仍无效。重放成功也不会签发通过。重放不能确认时保留原有的全测路径。

探针对超过 64 个元素的张量采样 16 个位置。为识别采样点以外的原地写入，探针还在参考和候选执行前后比较张量版本计数。计数只在本次运行内使用。推理张量没有版本计数，某些原生写入也不会更新计数，因此采样和存储共享检查仍可能漏掉局部改写。已知存在这类写入时，主开发可在 `submit` 中声明 `input_risk: true`，触发独立输入复验。

诊断构建优先使用工作目录根部的 `kernel.so`，也支持构建器明确返回的库路径或构建目录内唯一的 `.so`。源码和运行缓存中的库不参与选择。路径越界会被拒绝。多个产物无法确认时按诊断构建不受支持处理。

普通探针与独立副本都调用 KernelBench 的 [`DefaultEvaluator.build_baseline`](https://gitcode.com/Ascend/ascendc-kernelgen-data/blob/master/npu-kernelbench/src/npu_kernelbench/evaluator/default.py)，保留原 workload 索引、自定义输入和可选参数。探针在参考调用前记录输入指纹。独立模式仅复制交给参考实现的输入，避免原地写入污染候选。若部署版本没有暴露可观测的 `_run_reference` 调用，独立复核无法通过。运行目录不会额外导入任务目录中的本地准备脚本。使用 safetensors 的题目需要先在部署的 KernelBench 上确认原生参考能加载该文件并通过形状校验。

主开发可在 `branches` 里提交条件，例如 `{"axis":"K","op":">=","value":2800,"dtype":"float32"}`。源码差异会补充简单的阈值和取模条件，如 `x.shape[1] < 19`、`A.size(2) % 16 == 0`。题卡保留原始 workload。对直接的矩阵乘法，程序还能从参考实现与匹配的输入形状推导维度。以 `BatchMatmul-038` 为例，`A.2` 和 `B.1` 都是 3999，因此记录 `derived_axes.K=3999`，来源写入 `axis_sources.K`。

选例结果的 `reasons` 记录入选原因，`missing` 列出未覆盖的条件，`uncovered` 列出未跑的 UUID。复合表达式、修改过的中间张量和部分动态布局需要开发者补充分支条件。快测不能证明已覆盖全部实现路径。

## 暂停、调查与交还

只用短 `candidate_id` 无法确认两次加载了同一个构建产物。逐例记录构建标识 `library_id`、输入来源与轻量输入指纹 `input_fingerprint`、种子、卡号、顺序和同步方式。请求的配置保存在 `requested`，未知的实际观测列入 `missing`。探针用运行时的逻辑设备号和可见卡映射确认所用卡号，缺失的观测不能用租约号补齐。

自动检查、主开发的 `replay` 和两种角色的 `compare_runs` 都能触发暂停。同版本同一 UUID 出现通过与失败两种结果时，宿主立即禁止正式编辑、回滚和发布，同一轮里的下一次写入也会被拒绝。全测 trace 缺 `provenance` 时保留原件与缺失标记，另补同库、同卡、同输入的异步批次和阻塞单例。若有效基线一致，只解除对应 UUID 的暂停。若仍有冲突，`pause.evidence[0]` 指向实测失败项，包括整批通过而单跑失败的情况。多个冲突按顺序处理，`pause` 记录当前项，`pending_conflicts` 记录其余项。所有冲突解决后才恢复写权限。

主开发从首轮起就可用 `consult` 提交问题和判定条件。例如，写代码前询问某条 CANN 接口能否支持选定精度，实测失败后询问如何区分行偏移与舍入误差。每张委托启动独立会话。先知返回 `answered`、`narrowed` 或 `unresolved`，附适用范围和下一项检查。明确结论必须引用本张委托获准的证据 ID，文件名和行号不能替代 ID。主开发在 `consultation` 中收到结论或拒绝原因。若待补可比基线，宿主先补测。

先知答复必须包含 `verdict`、`finding`、`evidence`、`scope` 和 `next_check`。`finding` 是非空字符串，分清已观察的现象和仍待验证的假设。`scope` 和 `next_check` 也使用字符串。格式重试时同样校验结论，避免只纠正某个字段时丢掉调查发现。

先知把文件路径填进 `evidence`、写错 ID 或给出结论却只附空数组时，若还有额度，Controller 在原委托列出错误和可用 ID，允许无工具更正一次（`correct_evidence`）。更正不刷新预算。再次引用错误或更正格式无效时按 `rejected_advice` 交还。引用已知的其他委托或旧版本证据直接拒绝。

先知收到触发原因、暂停状态、源码清单、本版观察及本轮最近四次先前失败的摘要和改动节选。若有当前冻结版本，还会收到该版的提交摘要和分支。它可用 `read` 看题面和草稿，`lookup` 查 CANN，`evidence` 读题卡、检索和环境资料、当前快照、获准的原始观测及本次调查结果。旧版失败只作线索。编辑后未重新冻结时，不能用旧评测给草稿作证。上一张委托的问答、预测及会话交接内容不会随证据 ID 传递。

有诊断构建时，先知可用 `oracle_probe` 按指定 UUID 顺序缩短失败序列，保留原始用例索引。只跑一个用例时还可指定 `markers`，例如 `[{"input":"x","axis":0,"value":1}]` 把浮点输入 x 的各行依次填成 1、2、3 等，省略 `axis` 则填常量。参考和候选各用一份标记后的输入。结果只用于诊断，不能触发或解除暂停，也不计入交付。`decisions.jsonl` 中的 `prediction` 和 `oracle_probe` 事件用同一 ID 关联预测、反证条件和实测记录。

主开发可以 `replay` 单例。两个角色都可用 `compare_runs` 做单因素对照，每次在新进程和独立目录中执行，同组对照持有同一张卡的租约。

| `compare_runs.factor` | 每组对照改变的条件 |
| --- | --- |
| `blocking` | 同一单例分别异步和阻塞运行 |
| `order` | 原顺序与目标 UUID 移到首位的顺序。逐例核对输入指纹，保留其余用例的相对顺序 |
| `inputs` | 同一单例异步运行，参考分别使用默认输入和独立副本 |

一条成功单测或口头推测都无法解锁。主开发用 `resume` 指明暂停候选的完整哈希、对照 ID、修复方向、具体方案及异步回归 UUID。宿主检查可比性、稳定的成对复现及修复方向。对照按执行顺序保存，`failed_evidence` 指向稳定复现失败的那一组。修复后先在新库重放故障条件，再按常规选例快测。阻塞单例失败时同时重跑阻塞和异步单例。独立副本失败时使用独立副本回归并保留最终独立复核。顺序故障保留失败批次的完整顺序和每个用例的种子、输入来源及内容指纹。即使启用 `--device auto`，对照及回归也要租用原故障卡。无法复现这些条件时，任务进入 `blocked`。

单纯分数不涨不会触发写锁。`decisions.jsonl` 的 `oracle_trigger` 区分主动咨询 `consult` 和下列自动委托：

| 触发原因 | 何时介入 |
| --- | --- |
| `development_stalled` | 达到开发停滞阈值，即使还没有冻结版本也能调查。交还后，草稿未实质修改又达到阈值，任务以 `failed/development_stalled` 结束，避免反复委托。 |
| `repeated_failure`、`alternating_failures` | 源码实质改动后，故障重复或呈 A、B、A 交替，且没有推进故障阶段、稳定修好反例、排除解释或补到新的错误细节。 |
| `drifting_failures` | 同一算法连续三版实质改动，故障各异，后两次都没有上述进展。编译限于同一符号；运行限于同类检查、覆盖相同 UUID 且失败数不降。每条算法的每种评测模式最多触发一次。 |
| `unresolved_conflict` | 同一暂停下两次 `resume` 被拒，仍无适用的稳定对照。先知协助找对照，写锁保持。 |

## 预算与上下文

`SEAM_CONTROLLED_TEMPERATURE` 只作用于 Controlled 请求，取值范围 0 到 2。未设置时省略字段，使用服务端默认值。记录实验时应同时保存服务端模型生成配置，不能仅凭请求缺省值推断温度。

可传 `--controlled-budget /path/to/limits.json` 覆盖下列[默认值](../src/workflow/pi/src/controlled/budget.ts)。按整题计算，设备和墙钟以秒计。`--phase-timeout` 另行限制单个阶段。`--max-iter` 为旧入口保留的兼容参数。

```json
{
  "tokens": 4000000, "builds": 40, "deviceSeconds": 14400, "wallSeconds": 21600,
  "window": 262144, "generation": 131072, "thinkingTokens": null,
  "repairTokens": 0, "oracleTokens": null, "oracleExperiments": null,
  "compileSeconds": 600, "probeSeconds": 120, "fullSeconds": 2400
}
```

- 主开发和先知共享整题 `tokens`，按服务端 `completion_tokens` 结算新生成的思考、回答和工具调用。重试和 Pi 的每次摘要生成也各计一次。输入、历史思考、工具返回和缓存读写只占窗口。缺少有效输出用量时按本轮实际请求的 `max_tokens` 扣除。
- 发送前用服务端 tokenizer 对完整输入计数。`max_tokens` 取 `generation`、模型生成上限、窗口剩余空间、可用生成预算的最小值。例如 262144 的窗口已用 200000，预算充足时还能生成 62144。请求使用 `reasoning_effort=xhigh`、`chat_template_kwargs.enable_thinking=true` 和 `preserve_thinking=true`。
- `thinkingTokens` 默认 `null`，不发单独限制。设非负整数时，在 Chat Completions 顶层请求 `thinking_token_budget`，最多为本次 `max_tokens` 减 1，给思考结束标记留位置。0 仍会发送。它包含在生成额度内。`thinkingTokensRequested` 记录请求值，`separateThinkingLimitSupported=null` 表示尚未证明服务端执行了限制。
- Pi `AgentSession` 负责会话记录、临近窗口阈值时的摘要和超窗重试。Controller 保管版本、权限、证据和预算。Pi 无法在原会话恢复超窗时，Controller 才用该角色的精简交接重建；可用 `evidence` 按 `original_brief` 分页取回原文。精简交接也放不下时主开发以 `context_window_exceeded` 结束。换算法或不兼容回滚也会新开会话。
- `length` 截断的工具调用不会执行。Pi 能恢复时继续。主开发在工具活动后遇到输出截断，未暂停且剩余 token 足以再申请一次完整生成时，Controller 允许每题一次 `retry_truncated_turn`。原会话、已执行工具的结果和全部用量保留。最终仍截断的主开发按剩余额度记 `generation_truncated` 或 `budget_exhausted`，与服务故障 `model_unavailable` 分开。先知遇到未恢复的截断或超窗则交还 `unresolved`。
- 编译及每次正式全测各计一次构建。实验执行前检查可用时长和次数，并为修复、承诺的回归与最终复验留量。输入有风险且尚缺实测指纹时，额外预留两次探针额度用于普通基线和独立副本。设备时间和总墙钟均计入租约等待与进程开销。单次执行计时在排队时暂停，同时保留整题与复验的硬上限。仍在排队就耗尽额度的申请不计构建。固定设备和 `auto` 都由 Controlled 在桥接进程内取锁，将已租用的数字卡号交给正式评测。自动分配范围通过 `SEAM_NPU_POOL` 明确指定，环境故障仍触发该池的冷却规则。
- `oracleTokens` 和 `oracleExperiments` 默认为 `null`，不另限每张委托的生成量和实验次数。`repairTokens` 默认为 0，先知可以用完剩余生成预算，届时主开发无法再请求模型。需要留量时可显式设置这三项；旧配置中的数字仍生效，0 表示零额度。一次 `oracle_probe` 消耗一次实验，一组默认的 `compare_runs` 消耗四次。整题时限、设备和复验预留仍生效。

## 查回决策原件

`controlled/leases.jsonl` 每行记录一次可观测的设备申请。`wait_ms` 是排队时间，`hold_ms` 为持卡时间，值为 null 表示未取得卡。`controlled/records/timeout-*.json` 保留触发宿主时限的阶段、版本与候选哈希。工具参数校验失败时，Pi 仍持久化原始记录，只在后续发给模型的输入中去掉工具错误里重复回显的参数。

发生过编译或评测失败且修复版冻结时只剩两次构建，若没有强制回归和输入风险，直接使用正式全测本身的构建，把最后一次留给独立重建复验。两次全测仍须完整通过。

诊断编译失败或评测反例需要重新编辑时，若构建额度已只剩干净复验的预留，Controller 保留已有观察并以 `budget_exhausted` 结束。

运行根为 `<output>/run-root/<runId>/controlled/`。以下文件均仅在本次运行内有效。

| 文件 | 用途 |
| --- | --- |
| `card.json`、`research.json`、`index.json` | UUID 到题面、参考抽查、资料和版本 |
| `decisions.jsonl` | 每一步的前后状态、允许的下一步、会话、预算、引用与宿主内存权限状态 |
| `leases.jsonl` | 实际申请卡的动作、设备、等待和持有毫秒数，含自动分配的全测和复验 |
| `probes/fast-*/progress.json` | 最后进入的用例和阶段。记录参考准备、评测、显式同步、后处理或已写出记录。快测超时记录中的 `probe` 字段指向预期路径，若超时前未写出标记则缺少进度值。该信息不构成通过或失败判定。 |
| `versions/<id>/`、`builds/<id>/` | 冻结源码、规格、包、差异、编译记录和构建产物 |
| `records/<证据 ID>.json` | 从决策到对应观察、快照、委托或对照的索引 |
| `evaluations/iteration-*/eval-*/` | 两次全测各自的 `solution.json`、`feedback.json`、`traces.jsonl` 及进程和诊断原件 |
| `probes/`、`suites/` | 隔离运行的探针和任务副本 |

`decisions.jsonl` 的 `elapsed_ms` 从本题 Controller 初始化开始计时。`model_request` 里 `request.spent` 是实际扣费，`compaction=threshold/overflow` 标出摘要请求；摘要是否成功写入看上一级 `sessions/` 的 `type=compaction`。本地预检失败可能没有 `request`。`tool` 记录 `returned_bytes`、检索的 `query/repeated/new_items` 或编辑的 `changed/substantive`；`denied` 记录拒绝原因。`tool_turn` 汇总本轮新增信息、编辑、停滞轮数、提醒 `signal` 和交还原因 `stop`。

[模拟决策摘录](controlled-example.jsonl)来自取消独立 Plan 前的 `BatchMatmul-038` 测试。该测试只内置公开用例 030 至 039 的形状和类型，外部进程返回模拟观测。摘录展示暂停、拒绝编辑、四次单例对照、交还、冻结修复版、异步回归和两次全测。`simulation=true` 表明结果只验证流程。重跑时按 `event` 和 `reason` 查找对应步骤，序号和会话 ID 会变化。

## 无卡复现

准备 Node 24、[项目开发依赖和 CPU PyTorch](../README.md#不使用-npu-的开发检查)。从仓库根目录执行。保留测试临时目录时，输出会打印 `Test-only artifacts` 路径，决策记录位于该目录的 `runs/fixture/controlled/`。

```bash
set -e
export SEAM_TEST_PYTHON="$(command -v python)"
python -m pytest src/tests -q
for pi in src/workflow/pi src/autonomous/pi; do
  npm --prefix "$pi" ci --ignore-scripts
  npm --prefix "$pi" run typecheck
  if [ "$pi" = src/workflow/pi ]; then npm --prefix "$pi" run audit; fi
  npm --prefix "$pi" test
done

cd src/workflow/pi
SEAM_KEEP_CONTROLLED_TESTS=1 node --import tsx --test \
  --test-name-pattern='BatchMatmul-038' tests/controlled.integration.test.ts
```

离线测试使用合成任务、Pi 假模型或本地流式 HTTP、编译器与设备进程替身。YAML 编译器、worker、Pi 工具、bridge、打包器和共享评分代码均实际执行。模拟成绩留在测试临时目录。

真机服务契约、设备探测、双环境验证和首次自主实验见[真机实验记录](controlled-npu-trial-20261225.md)与[逐轮测量](controlled-npu-trial-data-20261225.md)。离线结果只能验证控制流程，实际交付仍需核对原始全测和干净复验。
