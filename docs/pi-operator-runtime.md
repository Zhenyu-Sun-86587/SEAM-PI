# SEAM 算子运行机制

工作流和自主版各自构建并运行 Pi，统一用 [eval](../src/eval/) 评测。修改一边的 Agent Loop、工具或模型依赖，无需重建另一边。评测器可以脱离 Pi 运行。

Workflow 的 [Controlled 定义](../src/workflow/npu_kernelbench_controlled.yaml)由 `--workflow controlled` 选用，通过顶层分流执行每题的证据判断与预算检查。下文的 P3 修复循环只适用于默认定义。Controlled 的独立复验、工具权限与决策记录见[使用说明](controlled-operator.md)。

![Pi 算子依赖和 KernelBench 阶段转移](pi-operator-flow.svg)

## 每种策略从自己的目录加载 Pi

[工作流](../src/workflow/pi/)和[自主版](../src/autonomous/pi/)各有一份 `agent-core`，初始源码来自 [Pi v1.11.0 的 packages/agent](https://github.com/earendil-works/pi/tree/968e93846beaa5c881d32ed95dd8b7be072e323f/packages/agent)，各自保留 MIT 许可证。要改循环，编辑对应目录的 `agent-core/src/agent-loop.ts`；要改 SEAM 提供的模型或工具，编辑 `src/pi-agent.ts`。

两个 npm 项目各自用 `file:./agent-core` 引用本地内核。`pi-ai`、`pi-coding-agent` 等依赖按各自的 `package-lock.json` 安装。`npm run build` 先编译本地内核，再构建该策略的入口。不要直接修改 `node_modules` 或 `dist`。

## 两种策略如何共用评测

| 策略 | 如何提交候选 | 如何处理结果 |
| --- | --- | --- |
| [工作流](../src/workflow/) | [Node worker](../src/workflow/pi/src/workflow-worker.ts) 按 YAML 调度。Python 桥接层检查打包和 API 合规性，冻结只读候选后调用 `kernel_eval.evaluate()`。 | 保存 `feedback.json`、快照和诊断索引，把本轮得分与完整度传给修复循环。打包或预检失败时不沿用上轮成绩。 |
| [自主版](../src/autonomous/) | [单会话入口](../src/autonomous/pi/src/agent.ts) 迭代调试。启动器选择当前或历史最佳候选，通过编译检查后调用 `kernel_eval.py full`。 | 读取 `final-feedback.jsonl`，按证据诊断、分流和续跑。快速迭代、单用例重放、自测都只用于诊断。 |

两边复用 Python [算子基础代码](../src/core/)。[评测器](../src/eval/kernel_eval.py) 只依赖 Python 标准库和 `src/eval` 内的模块，统一调用 `uv run npu-kernelbench eval`，返回 `kernelbench.feedback.v1`。`src/scripts/` 下的原启动和评测命令仍可转发到新入口。

`metrics.workload_pass_rate` 按通过数除以实际记录数计算，无记录时为 0。`valid_evaluation` 表示有状态记录；`trace_complete` 要求预期条数大于 0 且实际条数与之相等。只有 `full` 的记录完整且全部为 `PASSED` 时，`operator_passed` 才为真。`smoke` 通过只会设置 `smoke_passed`。离线汇总也需要任务的 `workload.jsonl` 来确认完整性。

`full` 默认总预算 2400 秒，外层等待另加 60 秒缓冲，单用例 900 秒，编译 600 秒。`SEAM_FULL_TIMEOUT`、`SEAM_WORKLOAD_TIMEOUT`、`SEAM_COMPILE_TIMEOUT` 可覆盖默认值。缺少 `config.json` 时，[任务配置](../src/eval/task_config.py) 默认启用参考性能测量、预热 0 次、执行 1 次、种子 200。已有配置优先。全量评测先取得工作区锁，再由[设备池](../src/eval/npu_pool.py)为 `auto` 选卡。

## 修改工作流时要一起核对哪些引用

[算子工作流](../src/workflow/npu_kernelbench_custom_op.yaml) 是阶段和分支的来源。改名、移动或删除资源时，按下表核对消费方，重新构建并运行[无硬件检查](../README.md#不使用-npu-的开发检查)。

| 修改对象 | 同步核对 |
| --- | --- |
| 入口参数、角色名 | [operator.ts](../src/workflow/pi/src/operator.ts) 提供 `context` 和角色工具策略；YAML 的 `agents`、`agent`、`input_mapping` 必须对应。 |
| 顶层阶段 ID | 除 `transitions` 外，检查 `state.<id>` 及 [Python 桥接](../src/workflow/bridge.py) 直接读取的 P0 任务信息、P1 探测报告。P3 的 `input_mapping` 决定子流程可用的 `loop_vars`。 |
| 循环阶段 ID、`output_as` | [编译器](../src/workflow/pi/src/workflow-compiler.ts) 生成阶段调用，[运行库](../src/workflow/pi/src/compiled-runtime.ts) 通过 [promoteLoopOutput](../src/workflow/pi/src/evidence.ts) 写入 `loop_state`。核对 `condition`、`stop_conditions`、`params.producer` 及桥接层读取的阶段别名。 |
| 内置操作、校验器 | [桥接注册表](../src/workflow/pi/src/bridge.ts) 要与 Python 分派和 [validate_*.py](../src/workflow/validators/) 一致。模型阶段还要核对 [prompt_template](../src/workflow/prompts/) 和 [runtime_skills.include](../.skills/)。 |

`npm --prefix src/workflow/pi run audit` 检查阶段目标、角色、内置操作、校验器和循环打包来源。它不运行 Python。[桥接测试](../src/workflow/pi/tests/bridge.test.ts) 实际加载模板、技能和校验器；[工作线程测试](../src/workflow/pi/tests/native-workflow.test.ts) 用模拟结果走完环境修复和代码修复两条路径，检查输入映射是否解析出空值。

## P3 如何结束

每轮先打包和检查已有候选。需要重建时，`prepare_operator` 生成源码，打包后再检查。评测未通过时，`error_analyzer` 决定修复环境还是代码。只有代码修复分支才会执行 `pack_repaired_operator`。打包时，桥接层要求指定的生成或修复阶段已成功。

`operator_passed` 为真时才进入 P4。若 `repair_role` 为 `none`、失败证据连续 3 轮相同或 5 轮用尽，任务状态为 `failed`。其中停滞返回 `stagnation`，YAML 没有为它单配转移，编译器按失败处理。P4 生成报告失败仍然进入 `complete`，因此要分开核对评测结果和报告状态。

## 构建与运行

构建时，`workflow-compiler.ts` 校验 YAML，并生成显式阶段函数、顶层 switch、transition 分支、有限 for loop 和停止条件；不再加载固定的 YAML 状态机解释器。表达式求值和状态记录由 `compiled-runtime.ts` 提供，不在辅助库里查找下一阶段。`source-map.json` 保存阶段 ID、YAML 结构路径及生成 JS 行范围，不是完整的标准调试 source map。

工作流包由 `workflow-package.ts` 原子发布到内容摘要目录，包含：

- `workflow.js`：预先生成的流程代码和辅助库。
- `stages.json`：宿主执行叶子阶段所需的配置。
- `definition.json`：归档定义及角色、hooks、backend 配置；不交给 worker 解释。
- `source.yaml`：构建输入的审计副本。
- `source-map.json`：阶段源位置映射。
- `manifest.json`：编译器/阶段协议版本、文件摘要、仓库依赖摘要和包 ID。

相同构建输入产生相同包 ID；包是可信代码部署产物，不是安全沙箱。哈希不提供签名认证。部署者必须保护包目录，不能允许任务模型修改。

任务启动时配置 `workflowPackages: {kernelbench: /path/to/package}` 和 `workflows: {}`，无需读取原 YAML。旧 `workflows` 配置在插件实例首次使用时编译并缓存，不每任务重读定义。修改 YAML 后重建包并更新配置/重启，不热更新运行中流程。

## 执行位置

1. `SeamController` 加载并校验包，获取 workspace 租约，为每个任务创建 `PiRuntime`。
2. `NativeWorkflow` 启动独立 Node worker。worker 执行生成的 JS，决定阶段、条件、循环、转移和终态。
3. worker 在私有消息通道上逐次请求 `step`、`artifact`、`checkpoint` 和 `hooks`。主线程只接受已登记的叶子阶段 ID，按包内的配置执行并校验结果。
4. LLM 阶段由 `PiRuntime` 按角色选择模型、工具和会话。builtin 和 shell 不经过模型。Python bridge 复用领域函数、提示模板、技能和 validator，KernelBench 负责编译与评测。

编译器和阶段协议版本均为 2。旧包必须从源 YAML 重新构建；旧会话不能作为 Pi 会话恢复。生成脚本、执行信息及结果分别记录在 `workflow-script`、`workflow-run` 和 `workflow-result` 文件中，`operations` 计数包括非模型请求。

## 阶段输入、输出和验证

叶子阶段新增可选内联 `input_schema`、`output_schema`，由 Ajv strict draft-07 在构建时编译。运行前验证实际输入；角色结束后解析 JSON，再验证输出结构、运行领域 validator，并重新检查输出契约。输入不合法不执行；builtin 输出非法不自动重试。LLM 输出修正有限次且共享阶段 deadline。

未声明契约的旧阶段不自动获得完整业务验证。现有输入映射/条件求值保留，尚未实现跨阶段 schema 推断、引用可达性证明或任意表达式编译。未知定义字段、操作、validator 和不支持策略仍 fail closed。

[工作流包](../src/workflow/pi/src/workflow-package.ts) 记录工作流自身的 Pi 源码、编译产物、npm 清单与锁文件，以及 Python 工作流、`eval`、`core` 和技能的摘要。修改这些依赖后需重新构建。摘要不扫描 `node_modules`、Pi 测试或 `src/autonomous/`，因此改自主版内核不会让工作流包失效。外部 SDK、provider、模型和硬件状态仍需运行时检测。并发修改部署代码不受 workspace 锁保护，应采用只读部署及显式升级。

## 状态与清理

每个 run 独立保存 context、状态和证据，快照记录 `executionEngine: seam-pi`、`workflowPackageId` 和角色会话 ID。任务内共享 workspace，不同角色隔离聊天。同角色复用 Pi 会话，`ephemeral` 角色在每次调用后释放。`restore_chat` 只打开已停止任务的 Pi JSONL 会话，不重跑工作流。租约只协调同一 `runRoot`；崩溃后须核实进程和设备状态再处理残留锁。

取消时，SEAM 终止 worker，通知 Pi、shell 和 Python 操作取消，等待在途操作清理后再保存终态并释放 workspace。模型和工具需要配合取消，因此清理可能超过阶段时限。`engine.ts` 留作静态校验和差分测试，生产路径不实例化旧调度器。

## 验收与未覆盖范围

[评测一致性测试](../src/tests/test_kernel_eval.py) 用同一个模拟 KernelBench 分别运行 YAML 评测阶段的 Python 桥接和自主版 CLI，比较部分执行、数值错误、全部通过和零记录。Pi 测试使用真实 Node worker 和 Pi SDK，以模拟模型和本地流式接口覆盖角色隔离、工具调用、JSONL 恢复与取消。差分测试比较生成代码与原执行器的阶段顺序、循环、停滞、终态与状态。

命令与部署配置见 [Pi 算子运行说明](pi-operator-usage.md)。上述测试不覆盖真实模型、设备编译、正确性和性能验收。
