# SEAM · Pi 算子版

SEAM 从 KernelBench 任务的参考实现和工作负载生成 Ascend C 算子。可以让 [Workflow](src/workflow/npu_kernelbench_custom_op.yaml) 按阶段调度多个角色，也可以让[自主 Agent](src/autonomous/) 在一个 Pi 会话中迭代。两种策略各自维护 Pi 内核和 npm 依赖，共用[同一套评测](src/eval/)。

## 运行算子

`seam-pi` 分支内含 [Ascend C 知识库](knowledge/ascendc_8.3rc1/README.md)。从仓库根目录执行以下命令即可离线查库，首次查询会自动解压。查询不需要 NPU。题库和 NPU KernelBench 需在服务器单独准备。

```bash
python3 src/scripts/query_kb.py symbol DataCopyPad --limit 1
```

在 Linux 上准备 Python 3.10+ 和 `uv`。真实评测需要 Ascend NPU、CANN、与设备匹配的 PyTorch 和 `torch_npu`，以及独立的 NPU KernelBench 环境。运行 Pi 还需要 Node.js 22.19+ 和 npm。本地 Bash 工具直接在宿主机执行命令。

按 [Pi 算子运行说明](docs/pi-operator-usage.md) 只构建要用的版本。每个任务需要 `definition.json` 和 `workload.jsonl`。已有 `solution.json` 时，可以直接评测，无需安装 Pi 或配置模型。

| 任务 | 入口 |
| --- | --- |
| 按工作流生成、评测和修复单个算子 | [run_operator.sh](src/workflow/run_operator.sh) |
| 用 Controlled 保留主会话，在证据冲突时暂停修改并独立复验 | [运行与无卡复现](docs/controlled-operator.md) · `run_operator.sh --workflow controlled` |
| 按 KernelBench 难度批量运行工作流 | [run_operator_levels.sh](src/workflow/run_operator_levels.sh) |
| 在一个 Pi 会话中迭代，支持续跑 | [run_operator_agent.sh](src/autonomous/run_operator_agent.sh) |
| 在多张 NPU 上调度单会话任务 | [schedule_operator_runs.py](src/autonomous/schedule_operator_runs.py) |
| 独立评测已打包的候选 | [kernel_eval.py](src/eval/kernel_eval.py) |

要改 Pi 的 Agent Loop，直接编辑[工作流内核](src/workflow/pi/agent-core/src/agent-loop.ts)或[自主版内核](src/autonomous/pi/agent-core/src/agent-loop.ts)，然后在对应的 `pi/` 目录运行 `npm run build`。两边互不引用。

验收看 `full` 生成的 `feedback.json` 中的 `metrics.operator_passed`。例如，10 条用例只执行了 4 条且全部通过，已执行用例通过率是 100%，但算子未通过。详见[评测规则与执行图](docs/pi-operator-runtime.md)和[工作流候选打包规则](docs/operator-solution-packaging.md)。

## 不使用 NPU 的开发检查

在独立的 Python 虚拟环境中安装测试依赖。已有兼容 PyTorch 的环境可跳过 CPU 版安装。

```bash
python -m pip install -e './src[dev]'
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pytest src/tests -q

npm --prefix src/workflow/pi ci --ignore-scripts
npm --prefix src/workflow/pi run typecheck
npm --prefix src/workflow/pi run audit
SEAM_TEST_PYTHON="$(command -v python)" npm --prefix src/workflow/pi test

npm --prefix src/autonomous/pi ci --ignore-scripts
npm --prefix src/autonomous/pi run typecheck
npm --prefix src/autonomous/pi test
```

本项目由复旦大学人工智能创新与产业研究院统计机器智能实验室（SMI-lab）、上海创智学院、复旦大学 CFFF 智能计算平台共同构建，采用 [MIT 许可证](LICENSE)。
