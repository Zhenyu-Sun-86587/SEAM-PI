# SEAM 算子工作流：YAML 构建与 Pi 执行

SEAM 控制阶段转移，Pi 管理模型、工具和角色会话，Python 负责算子打包、校验和评测。工作流入口和独立单会话入口共用 [Pi SDK](../plugins/pi-seam/package.json)，均不依赖仓库外的 Pi 源码。

![Pi 算子依赖和 KernelBench 阶段转移](pi-operator-flow.svg)

## 哪些引用必须一起改

[算子工作流](../src/workflows/npu_kernelbench_custom_op.yaml) 是阶段和分支的来源。改名、移动或删除资源时，按下表核对消费方，重新构建并运行[无硬件检查](../README.md#不使用-npu-的开发检查)。

| 修改对象 | 同步核对 |
| --- | --- |
| 入口参数、角色名 | [operator.ts](../plugins/pi-seam/src/operator.ts) 提供 `context` 和角色工具策略；YAML 的 `agents`、`agent`、`input_mapping` 必须对应。独立单会话走 [agent.ts](../plugins/pi-seam/src/agent.ts)。 |
| 顶层阶段 ID | 除 `transitions` 外，检查 `state.<id>` 及 [Python 桥接](../plugins/pi-seam/python/bridge.py) 直接读取的 P0 任务信息、P1 探测报告。P3 的 `input_mapping` 决定子流程可用的 `loop_vars`。 |
| 循环阶段 ID、`output_as` | [编译器](../plugins/pi-seam/src/workflow-compiler.ts) 和 [运行库](../plugins/pi-seam/src/compiled-runtime.ts) 将输出写入 `loop_state`。检查 `condition`、`stop_conditions`、`params.producer` 和桥接代码中的 `operator_artifact_pack`、`operator_artifact_state`、`evaluate_operator`、`error_analysis`。 |
| 内置操作、校验器 | [桥接注册表](../plugins/pi-seam/src/bridge.ts) 要与 Python 分派和 [validate_*.py](../src/validators/) 一致。模型阶段还要核对 [prompt_template](../src/prompts/) 和 [runtime_skills.include](../.skills/)。 |

`npm --prefix plugins/pi-seam run audit` 检查阶段目标、角色、内置操作、校验器和循环打包来源。它不运行 Python。[桥接测试](../plugins/pi-seam/tests/bridge.test.ts) 实际加载模板、技能和校验器；[工作线程测试](../plugins/pi-seam/tests/native-workflow.test.ts) 用模拟结果走完环境修复和代码修复两条路径，检查输入映射是否解析出空值。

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

角色 prompt/skill 和 Python 实现继续来自仓库；包绑定仓库资源摘要以拒绝依赖漂移，并非完整自包含镜像。外部 SDK、provider、模型和硬件状态不在包锁定范围，需运行时检测。并发修改部署代码不受 workspace 锁保护，应采用只读部署及显式升级。

## 状态与清理

每个 run 独立保存 context、状态和证据，快照记录 `executionEngine: seam-pi`、`workflowPackageId` 和角色会话 ID。任务内共享 workspace，不同角色隔离聊天。同角色复用 Pi 会话，`ephemeral` 角色在每次调用后释放。`restore_chat` 只打开已停止任务的 Pi JSONL 会话，不重跑工作流。租约只协调同一 `runRoot`；崩溃后须核实进程和设备状态再处理残留锁。

取消时，SEAM 终止 worker，通知 Pi、shell 和 Python 操作取消，等待在途操作清理后再保存终态并释放 workspace。模型和工具需要配合取消，因此清理可能超过阶段时限。`engine.ts` 留作静态校验和差分测试，生产路径不实例化旧调度器。

## 验收与未覆盖范围

测试使用真实 Node worker 和 Pi SDK，以模拟模型和本地流式接口覆盖角色隔离、工具调用、JSONL 恢复与取消。差分测试比较生成代码与原执行器的阶段顺序、循环、停滞、终态与状态。另测工作流包复用、内容损坏、依赖漂移、输入输出契约和 Python builtin。

命令与部署配置见 [Pi 算子运行说明](../plugins/pi-seam/README.md)。上述测试不覆盖真实模型、设备编译、正确性和性能验收。
