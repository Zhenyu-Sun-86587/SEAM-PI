# SEAM · Pi 算子版

SEAM 从 KernelBench 任务的参考实现和工作负载生成 Ascend C 算子，调用评测器检查结果，并根据失败证据修复代码。SEAM 按 [工作流](src/workflows/npu_kernelbench_custom_op.yaml) 调度各阶段，Pi 负责模型调用、工具和角色会话。

## 运行算子

在 Linux 上准备 Python 3.10+、Node.js 22.19+、npm 和 bubblewrap。真实评测还需要 Ascend NPU、CANN、与设备匹配的 PyTorch 和 `torch_npu`，以及独立的 NPU KernelBench 环境。

在仓库根目录打开 [Pi 算子运行说明](plugins/pi-seam/README.md)，按示例构建运行时，配置模型并指定任务目录。每个任务需要 `definition.json` 和 `workload.jsonl`。

| 任务 | 入口 |
| --- | --- |
| 按工作流生成、评测和修复单个算子 | [run_operator.sh](src/scripts/run_operator.sh) |
| 按 KernelBench 难度批量运行工作流 | [run_operator_levels.sh](src/scripts/run_operator_levels.sh) |
| 在一个 Pi 会话中迭代，支持续跑和单独评测 | [run_operator_agent.sh](src/scripts/run_operator_agent.sh) |
| 在多张 NPU 上调度单会话任务 | [schedule_operator_runs.py](src/scripts/schedule_operator_runs.py) |

工作流结束不代表算子通过。请检查 KernelBench 的逐条评测结果；[候选打包规则](docs/operator-solution-packaging.md) 说明如何核对实际评测的源码版本。[运行机制](docs/pi-operator-runtime.md) 说明如何查看阶段状态、证据和会话。

## 不使用 NPU 的开发检查

在独立的 Python 虚拟环境中安装测试依赖。已有兼容 PyTorch 的环境可跳过 CPU 版安装。

```bash
python -m pip install -e './src[dev]'
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pytest src/tests -q
npm --prefix plugins/pi-seam ci --ignore-scripts
npm --prefix plugins/pi-seam run typecheck
SEAM_TEST_PYTHON="$(command -v python)" npm --prefix plugins/pi-seam test
```

本项目由复旦大学人工智能创新与产业研究院统计机器智能实验室（SMI-lab）、上海创智学院、复旦大学 CFFF 智能计算平台共同构建，采用 [MIT 许可证](LICENSE)。
