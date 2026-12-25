# Controlled 单题开发与无卡验收

Controlled 在 [Workflow 的 Pi](../src/workflow/pi/) 上运行。主开发负责同一条算法路线的 Host、分块约定和 Kernel。宿主选择要执行的检查，保管写权限、预算和证据。先知只调查一个具体问题。默认启动命令仍选用旧 Workflow，Autonomous 继续使用独立的 npm 依赖。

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

两条计数路径都带上消息、工具定义和思考模板参数。鉴权失败、限流、计数无效或服务无法完整计数时，宿主停止生成。若部署只支持模板内的 `reasoning_effort`，先 `export SEAM_CONTROLLED_EFFORT_FIELD=template` 再复跑检查。正式运行沿用同一组环境变量。

### 启动算子任务

```bash
bash src/workflow/run_operator.sh /path/to/level1/GELU /path/to/npu-kernelbench \
  --workflow controlled --target-soc Ascend910B3 --device auto \
  --python "$(command -v python)" --operator-output-dir "$PWD/operator_runs/gelu-ctrl-001" \
  --run-id gelu-ctrl-001 --provider local-qwen
```

每次用新的输出目录和 ID。从零开发只复制 `definition.json`、`workload.jsonl` 和可选的 `config.json`。每一行 workload 必须有唯一且非空的字符串 `uuid`。P0 校验任务，P1 探测运行环境并同时查固定资料、抽查小型 CPU 参考，P1.5 创建运行环境。缺设备时状态为 `blocked`，配置成功不能改变这个结论。CPU 抽查使用合成输入，仅供诊断。

资料默认取自 `knowledge/ascendc_8.3rc1/index/kb.sqlite`。首次运行若缺少默认库，P1 会在本地解压[仓库随附的知识库](../knowledge/ascendc_8.3rc1/README.md)。已有本地索引会保留。可传 `--controlled-kb /path/to/kb.sqlite` 指定其他索引。指定路径不存在或默认库与压缩包都缺失时，使用卡片并标明缺项。工作流包绑定检索代码、卡片和索引清单。

## 哪些结果可以交付

[阶段图](../src/workflow/npu_kernelbench_controlled.yaml)由现有编译器生成，worker 通过顶层 `dispatch` 执行宿主选择的下一步。Controlled 不进入旧的修复循环。旧版的五轮上限与默认停滞条件仍然生效。

1. 主开发给出算法、精度、分块、关注的符号及分支。程序补查重载声明。主开发可在 `sources/` 下改源码并写 `solution_spec.json`，按[打包约定](operator-solution-packaging.md)列举每个文件和入口，`definition` 与题名一致。
2. 程序复制源码、记录差异、调用共享打包器和 API 预检。Python 语法错误会带文件、行列和源码返回开发会话，不占用设备编译。每次修改立即撤销当前验证状态。工作区中的 `solution.json` 只在最终交付时创建。
3. 编译错误、快测反例和新增全测错误回到同一个开发会话。快测考虑分支两侧、旧反例、相邻通过例和基础代表例。缺少数值错误日志时单独复测坐标与双方数值。快测通过时进入共享的 `full` 评测。诊断工具不支持时也可以转入全测，已承诺的异步回归必须先完成。
4. Controller 对照题卡逐行检查原始记录。当前版本需满足进程正常退出、`full`、`metrics.operator_passed=true`，以及预期 UUID 各出现一次且全为 `PASSED`。随后在新的任务、构建和缓存目录从冻结源码重新打包，要求候选哈希相同，再进行第二次独立全测。输入共享有风险时，参考和候选还需使用独立副本逐例复核。宿主在内存中核对两次获准的全测、已承诺的异步回归及输入复核均属于当前冻结版本且全部通过后，再写出最终交付文件。
5. 运行结束后查看 `run-root/<runId>/state.json` 的 `status`、`state.controlled.reason` 和 `state.controlled.recovery`。只有成功写出 `workspace/solution.json` 才会记录 `complete`。环境或服务不可用时为 `blocked`。无可验证方案、预算耗尽或无法取得有效评测时为 `failed`。原始反馈、最佳实测快照及反例保留在运行目录，失败版本不会发布。

`full` 或 `verify` 进程异常退出、触及单次 `fullSeconds`，或只写出按原顺序通过的部分用例时，每个冻结版本最多自动重试一轮，从全新的 `full` 开始。重试仍消耗构建和设备时间，并预留复验额度。重复 UUID 或损坏行不算可重试的截断记录。整题或阶段超时、明确的环境或参考实现故障不走这条路径。复验出现有效反例时撤销首测通过态，保留两次证据并调查冲突。解决后仍需重新通过两次全测。

共享评分格式仍为 `kernelbench.feedback.v1`。原始分数可能为全过，例如重复 UUID 顶替一条缺测用例或写完记录后进程异常退出。交付以 Controller 的最终状态为准。

主开发申报的输入风险随候选完整哈希保留。真实观测标出共享风险，或对照中出现独立副本失败时，本题之后的交付都要复核。Controller 按 UUID 比对独立副本的种子、初始输入指纹与任务配置及各次已知观测。旧版 `input_sha256` 与采样指纹算法不同，只保留在原始记录中。如果两次全测合起来仍缺少某个 UUID 的种子或 `input_fingerprint`，宿主在同一张卡上先补跑普通输入基线，再跑独立副本。两者都沿用题面的原始顺序，包括看起来像数字的字符串 UUID。输入矛盾记为 `blocked/independent_input_mismatch`，独立副本暴露的假过记为 `failed/shared_input_false_pass`。

### 快测怎样覆盖本次改动

探针对超过 64 个元素的张量采样 16 个位置。为识别采样点以外的原地写入，探针还在参考和候选执行前后比较张量版本计数。计数只在本次运行内使用。推理张量没有版本计数，某些原生写入也不会更新计数，因此采样和存储共享检查仍可能漏掉局部改写。已知存在这类写入时，主开发可在 `submit` 中声明 `input_risk: true`，触发独立输入复验。

诊断构建优先使用工作目录根部的 `kernel.so`，也支持构建器明确返回的库路径或构建目录内唯一的 `.so`。源码和运行缓存中的库不参与选择。路径越界会被拒绝。多个产物无法确认时按诊断构建不受支持处理。

普通探针与独立副本都调用 KernelBench 的 [`DefaultEvaluator.build_baseline`](https://gitcode.com/Ascend/ascendc-kernelgen-data/blob/master/npu-kernelbench/src/npu_kernelbench/evaluator/default.py)，保留原 workload 索引、自定义输入和可选参数。探针在参考调用前记录输入指纹。独立模式仅复制交给参考实现的输入，避免原地写入污染候选。若部署版本没有暴露可观测的 `_run_reference` 调用，独立复核无法通过。运行目录不会额外导入任务目录中的本地准备脚本。使用 safetensors 的题目需要先在部署的 KernelBench 上确认原生参考能加载该文件并通过形状校验。

主开发可在 `branches` 里提交条件，例如 `{"axis":"K","op":">=","value":2800,"dtype":"float32"}`。源码差异会补充简单的阈值和取模条件，如 `x.shape[1] < 19`、`A.size(2) % 16 == 0`。题卡保留原始 workload。对直接的矩阵乘法，程序还能从参考实现与匹配的输入形状推导维度。以 `BatchMatmul-038` 为例，`A.2` 和 `B.1` 都是 3999，因此记录 `derived_axes.K=3999`，来源写入 `axis_sources.K`。

选例结果的 `reasons` 记录入选原因，`missing` 列出未覆盖的条件，`uncovered` 列出未跑的 UUID。复合表达式、修改过的中间张量和部分动态布局需要开发者补充分支条件。快测不能证明已覆盖全部实现路径。

## 暂停、调查与交还

只用短 `candidate_id` 无法确认两次加载了同一个构建产物。逐例记录构建标识 `library_id`、输入来源与轻量输入指纹 `input_fingerprint`、种子、卡号、顺序和同步方式。请求的配置保存在 `requested`，未知的实际观测列入 `missing`。探针用运行时的逻辑设备号和可见卡映射确认所用卡号，缺失的观测不能用租约号补齐。

自动检查、主开发的 `replay` 和两种角色的 `compare_runs` 都能触发暂停。同版本同一 UUID 出现通过与失败两种结果时，宿主立即禁止正式编辑、回滚和发布，同一轮里的下一次写入也会被拒绝。全测 trace 缺 `provenance` 时保留原件与缺失标记，另补同库、同卡、同输入的异步批次和阻塞单例。若有效基线一致，只解除对应 UUID 的暂停。若仍有冲突，`pause.evidence[0]` 指向实测失败项，包括整批通过而单跑失败的情况。多个冲突按顺序处理，`pause` 记录当前项，`pending_conflicts` 记录其余项。所有冲突解决后才恢复写权限。

规划和开发阶段都可用 `consult` 提交问题和判定条件。例如，规划时询问某条 CANN 接口能否支持选定精度，开发时询问如何区分行偏移与舍入误差。每张委托启动独立会话。先知可以不做实验，直接给出 `answered`、`narrowed` 或 `unresolved`，附证据 ID、适用范围和下一项检查。建议回到发起阶段的 `consultation`，由主开发决定方案和修改。若待补可比基线，宿主先补测。

先知收到触发原因、现有算法和分块方案、精度、分支、暂停状态、源码清单、本版观察及最近四次先前失败的摘要和改动节选。它可用 `read` 看题面和草稿，`lookup` 查 CANN，`evidence` 读题卡、检索和环境资料、当前快照、获准的原始观测及本次调查结果。旧版失败只作线索。编辑后未重新冻结时，不能用旧评测给草稿作证。上一张委托的问答、预测及会话交接内容不会随证据 ID 传递。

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
| `repeated_failure`、`alternating_failures` | 源码实质改动后，故障重复或呈 A、B、A 交替，且没有推进故障阶段、稳定修好反例、排除解释或补到新的错误细节。 |
| `drifting_failures` | 同一算法连续三版实质改动，故障各异，后两次都没有上述进展。编译限于同一符号；运行限于同类检查、覆盖相同 UUID 且失败数不降。每条算法的每种评测模式最多触发一次。 |
| `unresolved_conflict` | 同一暂停下两次 `resume` 被拒，仍无适用的稳定对照。先知协助找对照，写锁保持。 |

## 预算与上下文

可传 `--controlled-budget /path/to/limits.json` 覆盖下列[默认值](../src/workflow/pi/src/controlled/budget.ts)。按整题计算，设备和墙钟以秒计。`--phase-timeout` 另行限制单个阶段。`--max-iter` 为旧入口保留的兼容参数。

```json
{
  "tokens": 4000000, "builds": 40, "deviceSeconds": 14400, "wallSeconds": 21600,
  "window": 262144, "generation": 131072, "repairTokens": 0, "oracleTokens": null,
  "oracleExperiments": null, "compileSeconds": 600, "probeSeconds": 120, "fullSeconds": 2400
}
```

- 主开发和先知共享整题 `tokens`，每轮只扣服务端 `completion_tokens`，包含新生成的思考、回答和工具调用，重试同样计入。输入、历史思考、工具返回和缓存读写只占上下文。缺少有效输出用量时按本轮实际请求的 `max_tokens` 扣除。与旧实验比较时，旧版的输入加输出总量不能直接当作新版消耗。
- 发送前用服务端 tokenizer 对完整输入计数。`max_tokens` 取 `generation`、模型生成上限、窗口剩余空间、可用生成预算的最小值。例如 262144 的窗口已用 200000，预算充足时还能生成 62144。请求使用 `reasoning_effort=xhigh`、`chat_template_kwargs.enable_thinking=true` 和 `preserve_thinking=true`。Chat Completions 只提供合并生成上限，记录 `separateThinkingLimitSupported=false`。
- 换算法、不兼容回滚或下一请求装不下时，重建会话并带回该角色的交接内容。窗口溢出时还会生成摘要，使用 `evidence` 工具按 `original_brief` 给出的 ID 分页取回完整交接内容。预算与写锁继续有效。
- 同一阶段内，工具返回再次填满窗口时可继续重建。若压缩后的交接材料本身也放不下，宿主以 `context_window_exceeded` 结束主开发。阶段超时保留版本、写锁、证据、预算和恢复说明。
- 编译及每次正式全测各计一次构建。实验执行前检查可用时长和次数，并为修复、承诺的回归与最终复验留量。输入有风险且尚缺实测指纹时，额外预留两次探针额度用于普通基线和独立副本。设备时间保守计入租约等待与进程开销。
- `oracleTokens` 和 `oracleExperiments` 默认为 `null`，不另限每张委托的生成量和实验次数。`repairTokens` 默认为 0，先知可以用完剩余生成预算，届时主开发无法再请求模型。需要留量时可显式设置这三项；旧配置中的数字仍生效，0 表示零额度。一次 `oracle_probe` 消耗一次实验，一组默认的 `compare_runs` 消耗四次。整题时限、设备和复验预留仍生效。

## 查回决策原件

运行根为 `<output>/run-root/<runId>/controlled/`。以下文件均仅在本次运行内有效。

| 文件 | 用途 |
| --- | --- |
| `card.json`、`research.json`、`index.json` | UUID 到题面、参考抽查、资料和版本 |
| `decisions.jsonl` | 每一步的前后状态、允许的下一步、会话、预算、引用与宿主内存权限状态 |
| `versions/<id>/`、`builds/<id>/` | 冻结源码、规格、包、差异、编译记录和构建产物 |
| `records/<证据 ID>.json` | 从决策到对应观察、快照、委托或对照的索引 |
| `evaluations/iteration-*/eval-*/` | 两次全测各自的 `solution.json`、`feedback.json`、`traces.jsonl` 及进程和诊断原件 |
| `probes/`、`suites/` | 隔离运行的探针和任务副本 |

[模拟决策摘录](controlled-example.jsonl)来自下方 `BatchMatmul-038` 测试。该测试只内置公开用例 030 至 039 的形状和类型，外部进程返回模拟观测。第 15 步暂停，第 19 步拒绝编辑，第 33 步完成四次单例对照，第 38 步通过交还审核，第 43 步冻结修复版。第 45 步的 `regression` 指向新库在原卡、原输入上执行的异步单例，第 48 步核对两份全测并发布到测试工作区。摘录中的 `simulation=true` 表明这些结果只验证流程。重新运行时会生成新的评测和会话 ID。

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

**仍需真机验证**的项目包括 Qwen BF16 权重及服务端模板效果、实际用量、CANN 编译和装载、设备输入与同步观测、单因素对照和干净重建全测。离线结果仅验证控制流程。取得真机后，用相同整题预算单独比较从零开发和失败快照修复，记录全过、误拦、回归和成本。
