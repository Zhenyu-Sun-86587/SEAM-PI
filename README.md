# SEAM · Pi 算子版

SEAM 从 KernelBench 任务的参考实现和工作负载生成 Ascend C 算子。可以让 [Workflow](src/workflow/npu_kernelbench_custom_op.yaml) 按阶段调度多个角色，也可以让[自主 Agent](src/autonomous/) 在一个 Pi 会话中迭代。两种策略各自维护 Pi 内核和 npm 依赖，共用[同一套评测](src/eval/)。

## 服务器部署（交给 Codex）

SEAM 只维护算子开发框架和知识库。[Ascend 官方仓库](https://gitcode.com/Ascend/ascendc-kernelgen-data)同时提供 NPU KernelBench 评测器和原始题目。服务器可以直接拉取，无需从开发机传题、重新生成输入或复制历史运行目录。

首次部署时在服务器执行 `git clone -b seam-pi --depth 1 https://github.com/Zhenyu-Sun-86587/SEAM-PI.git`。在检出的仓库里打开 Codex，把下面这段交给它。

> 请按 README 的服务器部署步骤，在 SEAM 仓库外准备固定版本的 NPU KernelBench 和 94 道题，安装依赖，构建 Workflow Pi，检查知识库、设备和模型服务。报告实际版本、题数、用例数和未通过的检查。只做准备和检查，不启动正式评测，不提交题库、密钥或运行记录。

### 1. 拉取评测器和题目

在 SEAM 根目录用同一个 Bash 会话执行。可设置 `BENCH_REPO` 指向仓库外的独立目录。[固定版本](https://gitcode.com/Ascend/ascendc-kernelgen-data/tree/3e0bae2e8b7ee469ba9ed5755d44976cc71047ad/npu-kernelbench)含 105 题，下面用 Git 稀疏检出排除 11 题，得到本项目的 94 题集合。直接拉上游最新版会改变题目和用例。

```bash
set -e
REV=3e0bae2e8b7ee469ba9ed5755d44976cc71047ad
BENCH_REPO="${BENCH_REPO:-$HOME/.local/share/seam/npu-kernelbench-94}"
if [[ ! -e "$BENCH_REPO" ]]; then
  git init -q "$BENCH_REPO"
  git -C "$BENCH_REPO" remote add origin https://gitcode.com/Ascend/ascendc-kernelgen-data.git
  git -C "$BENCH_REPO" fetch --depth 1 origin "$REV"
  {
    echo '/npu-kernelbench/'
    printf '!/npu-kernelbench/data/kernel_generator/%s/\n' \
      level1/{Gather,Pad} \
      level2/{AdaptiveInstanceNormalization2DBackward,GroupNormSwish,TopKTopP} \
      level4/{FusionAttention,GroupedMatmulSwigluQuantV2,LightningIndexer} \
      level4/{OlmoHybridGdnFullForward,ScaledDotProductAttentionBackward,SlaFwd}
  } | git -C "$BENCH_REPO" sparse-checkout set --no-cone --stdin
  git -C "$BENCH_REPO" checkout --detach "$REV"
fi
git -C "$BENCH_REPO" rev-parse HEAD
test "$(git -C "$BENCH_REPO" rev-parse HEAD)" = "$REV"
export KB_ROOT="$BENCH_REPO/npu-kernelbench"
export TASK_ROOT="$KB_ROOT/data/kernel_generator"
```

已有目录只复用。若版本或题集不符，换一个新的 `BENCH_REPO` 目录重跑，保留原环境。

### 2. 安装依赖，核对题集

准备 Linux、Git、uv、Node.js 24 和 npm。先按服务器实际安装路径加载 CANN 的 `set_env.sh`。评测器使用独立的 Python 3.10 环境，避免上游锁定的 `triton-ascend` 缺少 Python 3.12 安装包。

```bash
export PYTHON="$KB_ROOT/.venv/bin/python"
(
  cd "$KB_ROOT"
  uv sync --locked --inexact --python 3.10
  uv pip install --python "$PYTHON" decorator scipy attrs psutil
)
PYTHONPATH=src "$PYTHON" - <<'PY'
import json, os
from pathlib import Path
from workflow.operator_benchmark import validate_operator_task

root = Path(os.environ["TASK_ROOT"])
counts, total = [], 0
for level in range(1, 5):
    tasks = sorted((root / f"level{level}").glob("*/definition.json"))
    counts.append(len(tasks))
    for definition in tasks:
        task = definition.parent
        check = validate_operator_task(task)
        assert check["validation_passed"], (task, check["errors"])
        lines = (task / "workload.jsonl").read_text().splitlines()
        ids = [json.loads(s)["uuid"] for s in lines if s.strip()]
        assert all(isinstance(i, str) and i.strip() for i in ids) and len(set(ids)) == len(ids), task
        total += len(ids)
print("level1–4", counts, "tasks", sum(counts), "workloads", total)
assert counts == [31, 27, 10, 26] and total == 4681
PY
npm --prefix src/workflow/pi ci --ignore-scripts
npm --prefix src/workflow/pi run build
"$PYTHON" src/scripts/query_kb.py symbol DataCopyPad --limit 1
```

### 3. 检查设备和模型

确认 `SEAM_BASE_URL`、`SEAM_MODEL` 对应服务器上的实际部署，密钥通过环境变量提供。参见 [Controlled 模型检查](docs/controlled-operator.md#先检查模型服务)。若缺少设备或服务，报告具体缺项，保留已经准备好的环境。

```bash
npu-smi info
"$PYTHON" -c 'import torch, torch_npu; assert torch.npu.is_available(); print(torch.npu.get_device_name(0))'
(cd "$KB_ROOT" && uv run npu-kernelbench eval --help)
npm --prefix src/workflow/pi run -s check:controlled-model
```

### 4. 收到评测指令后再运行

以下以 GELU、Ascend910B3 和自动选卡为例。按实际设备调整型号和可用卡池。第一个参数是单题目录，第二个是有 `pyproject.toml` 的评测器目录。

```bash
bash src/workflow/run_operator.sh "$TASK_ROOT/level1/GELU" "$KB_ROOT" \
  --workflow controlled --target-soc Ascend910B3 --device auto --python "$PYTHON" \
  --operator-output-dir "$PWD/operator_runs/gelu-$(date +%Y%m%d-%H%M%S)"
```

## 运行算子

`seam-pi` 分支内含 [Ascend C 知识库](knowledge/ascendc_8.3rc1/README.md)。首次查询自动解压，支持无卡离线查询。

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
