# SEAM 算子运行说明

`run_operator.sh` 直接加载 `npu_kernelbench_custom_op.yaml`。SEAM 主持任务，Pi 只运行需要模型的阶段。模型无需决定何时启动、轮询或停止工作流。项目级 `run_seam.sh` 的入口保持不变。

## 安装与运行

在 Linux 上准备 Node.js ≥ 22.19、npm、bubblewrap（`bwrap`）、SEAM Python 环境，以及运行真实任务所需的 KernelBench 和 Ascend 环境。命令均从 SEAM 仓库根目录执行。Pi SDK 锁定为 1.11.0，不需要安装全局 Pi CLI、链接其他仓库或启动额外的 Agent 服务。

```bash
npm --prefix plugins/pi-seam ci --ignore-scripts
npm --prefix plugins/pi-seam run build
bash src/scripts/run_operator.sh /path/to/level1/GELU /path/to/npu-kernelbench \
  --target-soc Ascend910B3 --python "$PWD/.venv/bin/python" \
  --operator-output-dir "$PWD/operator_runs/gelu-001" --run-id gelu-001 \
  --provider local-qwen --model qwen3.8-27b \
  --base-url http://127.0.0.1:8002/v1 --api-key-env LOCAL_QWEN_KEY
```

模型接口须支持 OpenAI Chat Completions 流式输出和工具调用。`--api-key-env` 传环境变量名，密钥由运行环境注入。仅本地回环接口可省略密钥。批量入口也读取 `SEAM_PROVIDER`、`SEAM_MODEL`、`SEAM_BASE_URL`、`SEAM_API_KEY_ENV` 和 `SEAM_PYTHON`。

任务目录需要 `definition.json` 和 `workload.jsonl`。启动器复制任务到输出目录的 `workspace/`，拒绝覆盖已有工作区。每次运行选新目录和新 ID。`run-root/<runId>/state.json` 记录阶段、终态、工作流包和角色会话；同目录保存运行证据和 `sessions/` 下的 Pi JSONL。请按源码的访问级别保护整个输出目录。只有 `complete` 返回退出码 0，算子正确性和性能以评测结果为准。

## 工具与会话

- `src/operator.ts` 为各角色指定允许的工具。工作流角色的本地 `bash` 使用 bubblewrap，工作区可写，`/tmp` 为临时空间。容器配置将 `bash` 发往容器。读工具可访问宿主可读的路径，工具列表不提供完整安全隔离。
- `src/scripts/run_operator_agent.sh` 是独立的单会话入口。它直接使用设备环境的 Bash 执行评测，只应在可信的专用环境运行。`--resume` 复用工作区；每次启动 Pi 进程创建一个新会话。
- 查询子 Agent、独立诊断和分流只使用 `read`、`find` 和 `grep` 中获准的工具。Python 负责设备探测、评测和报告写入；无模型或输出无效时，诊断和分流保留确定性结果。
- 嵌入时可从 `dist/plugin.js` 导入 `SeamController` 和 `createWorkflowTool`。`seam_workflow` 支持 `run`、`status`、`wait`、`cancel`、`restore_chat`、`close_chat`。只给外层调用者注册此工具。恢复聊天不会重跑阶段，关闭时调用 `controller.dispose()`。

## 检查与预编译

```bash
npm --prefix plugins/pi-seam run typecheck
SEAM_TEST_PYTHON="$PWD/.venv/bin/python" npm --prefix plugins/pi-seam test
npm --prefix plugins/pi-seam run audit -- ../../src/workflows/npu_kernelbench_custom_op.yaml
npm --prefix plugins/pi-seam run compile:workflow -- \
  "$PWD/src/workflows/npu_kernelbench_custom_op.yaml" "$HOME/.local/state/seam-pi/packages" "$PWD"
```

常规启动会自动编译。预编译用于多次加载同一份可信工作流包，旧版本的包需要重新构建。兼容性审查不验证模型和设备。包内容、租约和取消语义见 [算子运行机制](../../docs/pi-operator-runtime.md)。
