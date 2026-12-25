# SEAM 算子运行说明

工作流和自主版各自决定何时生成、评测、修复。两者都用 `src/eval` 调用 KernelBench。以下命令均从 SEAM 仓库根目录执行。

## 只评测现有候选

在 Linux 上准备 Python 3.10+、`uv`、NPU KernelBench 和 Ascend 环境。使用可写的任务副本，内含 `definition.json`、`workload.jsonl` 和打包好的 `solution.json`。评测器使用任务的 `config.json`，缺失时创建默认配置。

```bash
python src/eval/kernel_eval.py full --task /path/to/workspace \
  --kernelbench-root /path/to/npu-kernelbench --device auto
```

命令输出一条 JSON，完整记录保存在任务的 `evaluations/full-*/feedback.json`。`--solution` 可指定其他候选文件，`--feedback` 可追加到 JSONL。返回码 0 表示评测进程正常完成，是否通过看 `metrics.operator_passed`。把 `full` 改为 `smoke` 可抽样诊断，默认只跑前 2 条。

`--device auto` 从 `SEAM_NPU_POOL` 租用一张卡。并发运行两种策略时，使用相同的卡池和锁目录 `SEAM_NPU_POOL_DIR`。固定卡号如 `--device 0` 会直接用卡，需要调用方自行避免冲突。

## 用 Pi 生成算子

另需 Node.js ≥ 22.19 和 npm。两个版本各自包含 Pi v1.11.0 的 Agent Core 源码，无需全局 Pi CLI、额外的 Agent 服务或仓库外的 Pi 源码。模型接口须支持 OpenAI Chat Completions 流式输出和工具调用。`--api-key-env` 传环境变量名，密钥由运行环境注入。

只需在所用版本下安装和构建。两个版本不共用 `node_modules`、锁文件或 `dist`。两个启动器都将任务复制到输出目录的 `workspace/`。每次新任务请选独立的输出目录和 ID，按源码的访问级别保护输出目录。

### 工作流：YAML 调度多个阶段

```bash
npm --prefix src/workflow/pi ci --ignore-scripts
npm --prefix src/workflow/pi run build
bash src/workflow/run_operator.sh /path/to/level1/GELU /path/to/npu-kernelbench \
  --target-soc Ascend910B3 --device auto --python "$(command -v python)" \
  --operator-output-dir "$PWD/operator_runs/gelu-001" --run-id gelu-001 \
  --provider local-qwen --model qwen3.8-27b \
  --base-url http://127.0.0.1:8002/v1 --api-key-env LOCAL_QWEN_KEY
```

本地回环接口可省略密钥。启动器拒绝覆盖已有工作区。`run-root/<runId>/state.json` 记录阶段、终态、工作流包和角色会话；`evaluations/iteration-*/eval-*/` 保存各轮评测和候选快照。批量入口 `src/workflow/run_operator_levels.sh` 也读取 `SEAM_PROVIDER`、`SEAM_MODEL`、`SEAM_BASE_URL`、`SEAM_API_KEY_ENV` 和 `SEAM_PYTHON`。

### Controlled 单题开发

在上述工作流命令中增加 `--workflow controlled`，并使用新的输出目录。主开发和先知共用同一模型，服务需通过 `/tokenize` 或 `/v1/chat/completions/render` 提供完整对话计数。该模式只复制公开任务输入，角色工具不提供 Bash。宿主核对同一候选的两次独立全测、回归用例和必要的独立输入复验后才发布 `workspace/solution.json`。启动示例、预算、暂停与无卡回归见 [Controlled 说明](controlled-operator.md)。

### 自主版：一个 Pi 会话迭代

```bash
npm --prefix src/autonomous/pi ci --ignore-scripts
npm --prefix src/autonomous/pi run build
bash src/autonomous/run_operator_agent.sh /path/to/level1/GELU /path/to/npu-kernelbench \
  --target-soc Ascend910B3 --device auto \
  --operator-output-dir "$PWD/operator_runs/gelu-auto" --run-id gelu-auto \
  --provider local-qwen --model qwen3.8-27b \
  --base-url http://127.0.0.1:8002/v1 --api-key-env LOCAL_QWEN_KEY
```

自主版直接使用设备环境的 Bash，只应在可信的专用环境中运行。启动模型前须设置指定的密钥环境变量。用 `--resume` 复用同一输出目录下的工作区，否则启动器会重新创建工作区。`--eval-only` 仍会选取候选、执行编译检查、评测和诊断。最终评测追加到 `workspace/final-feedback.jsonl`，`run.json` 记录本次运行状态。

## 工具与会话

- [operator.ts](../src/workflow/pi/src/operator.ts) 为各角色指定工具。Workflow 和自主版的本地 `bash` 从任务工作区启动，直接执行宿主机的 `bash -c`。命令和原生文件工具使用当前用户的文件权限，工作区是默认目录。配置容器后，Workflow 将 `bash` 命令发往容器。
- [agent.ts](../src/autonomous/pi/src/agent.ts) 每次启动自主开发进程都创建新会话，续跑时从工作区文件恢复进度。
- 查询子 Agent、独立诊断和分流只使用 `read`、`find` 和 `grep` 中获准的工具。Python 负责设备探测、评测和报告写入；无模型或输出无效时，诊断和分流保留确定性结果。
- 嵌入时可从包入口 `@seam/pi-workflow` 导入 `SeamController` 和 `createWorkflowTool`。`seam_workflow` 支持 `run`、`status`、`wait`、`cancel`、`restore_chat`、`close_chat`。只给外层调用者注册此工具。恢复聊天不会重跑阶段，关闭时调用 `controller.dispose()`。

## 检查与预编译

两套 Pi 的类型检查和测试命令见[无硬件开发检查](../README.md#不使用-npu-的开发检查)。下面的 YAML 检查和预编译只需要已构建的工作流版：

```bash
npm --prefix src/workflow/pi run audit
npm --prefix src/workflow/pi run compile:workflow -- \
  "$PWD/src/workflow/npu_kernelbench_custom_op.yaml" "$HOME/.local/state/seam-pi/packages" "$PWD"
```

常规启动会自动编译 YAML。预编译用于多次加载同一份可信工作流包。拆分 Pi 之前生成的包需要重新构建。兼容性审查不验证模型和设备。包内容、租约和取消语义见 [算子运行机制](pi-operator-runtime.md)。
