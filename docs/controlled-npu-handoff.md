# Controlled 真机交接

**先验证通用骨架能否让 Qwen 独立写出通过编译的候选并进入 NPU 快测。** 请在设备机修复能复现的网关、CANN 和运行脚本适配问题，再用同预算数据判断是否调整干预阈值。不要改变评分、降低复验要求或补入同题实现。

上次在 Ascend 910B2C 上仅跑了 Abs 前 7 例。4 次自主试跑都没进入快测：R2 查了 22 次资料，耗尽 80,000 生成 token 仍未写文件；R3 首次冻结用了 50,425；R4 的先知用了 14,534 / 48,000，最终把两条路径填成证据 ID。R5 有同题模板，只能作环境对照。各轮配置不同，不能据此认定 1,024 是最佳思考上限。

## 先对齐当前代码和设备机副本

- 设备机曾在 [旧基线](https://github.com/Zhenyu-Sun-86587/SEAM-PI/commit/aa874eaee9d1a06687bc0b39596aa1eca9e44f3e) 上单独改动提示、`thinkingTokens` 和 `length`。先保留现场差异。确认收到本次完整改动，包含 `controlled/scaffold.py`、`controlled/knowledge.py` 和 `pi/src/controlled/progress.ts`，再重新构建。不要把旧 Plan 提示或旧 `dist/` 拷回来。
- 本版 [Prepare](controlled-operator.md#prepare-直接交给可编辑的开发会话) 不调用模型。第一轮应为 `developer`，能直接编辑。Pi `AgentSession` 管理记录和压缩，Controller 管理进度、工具、预算、证据与交付。**通用工程、无骨架旧版、同题模板三组分开统计**。自主组只用公开题面和本次允许的资料，两个角色都不能接入历史解答、旧会话、`integration/fixture` 或原始样例库。
- 按 [README 的环境准备](../README.md#服务器部署交给-codex) 确定 `KB_ROOT`、`TASK_ROOT`、`PYTHON`，加载本机 CANN 环境。原试跑为 CANN 9.3.0.P253、torch / torch_npu 2.10、vLLM 0.35.0、Qwen3.8-27B Dense BF16，网关端口 8000。核实当前模型 ID、服务地址和设备，勿直接套用旧端口。原服务器的 `integration/` 在 SEAM 仓库外。

从 SEAM 根目录执行。服务检查会发送合成请求，先确认有权使用该端点。

```bash
set -euo pipefail
: "${KB_ROOT:?}" "${TASK_ROOT:?}" "${PYTHON:?}" "${SEAM_BASE_URL:?}" "${SEAM_MODEL:?}"
git status --short --branch
git rev-parse HEAD
test "$(git -C "$KB_ROOT" rev-parse HEAD)" = 3e0bae2e8b7ee469ba9ed5755d44976cc71047ad
npu-smi info
"$PYTHON" -c 'import torch, torch_npu; assert torch.npu.is_available(); print(torch.npu.get_device_name(0))'
npm --prefix src/workflow/pi ci --ignore-scripts
npm --prefix src/workflow/pi run build
SEAM_CONTROLLED_THINKING_TOKENS= npm --prefix src/workflow/pi run -s check:controlled-model
SEAM_CONTROLLED_THINKING_TOKENS=64 npm --prefix src/workflow/pi run -s check:controlled-model
```

两次都应 `ok=true`，`counted` 等于 `prompt_tokens`，第二次 `thinking_token_budget_requested=64`（预检总生成上限 128）。若第二次失败，先查 vLLM 的 reasoning 配置和网关是否转发顶层字段。**HTTP 成功只证明接受了请求。** 还要用服务端计数或结束标记验证限额；拿不到证据就写“未确认”。不要导出密钥、请求正文或思考内容。

## 固定预算，只改变思考上限

收到真机试跑授权后，用新的输出目录跑一次通用工程组。`TARGET_SOC` 和 `SEAM_ASCEND_DEVICE` 使用已核实、获准的型号和卡号。下面采用 R3 的预算，保留 256K 窗口、xhigh 和历史思考。`THINKING=null` 不单限思考；第二组改为 `1024`，其余参数不动。正式运行读取 `limits.json`，不会继承预检变量。

```bash
: "${TARGET_SOC:?}" "${SEAM_ASCEND_DEVICE:?}"
THINKING=null
RUNS="${SEAM_OPERATOR_OUTPUT_ROOT:-$PWD/operator_runs}"
mkdir -p "$RUNS"
OUT=$(mktemp -d "$RUNS/abs7-XXXXXXXX")
ID=$(basename "$OUT")
TASK="$OUT/level1/Abs"
mkdir -p "$TASK"
cp "$TASK_ROOT/level1/Abs/definition.json" "$TASK/"
head -n 7 "$TASK_ROOT/level1/Abs/workload.jsonl" > "$TASK/workload.jsonl"
printf '%s\n' '{"benchmark_reference":true,"warmup_runs":0,"iterations":1,"seed":200}' > "$TASK/config.json"
cat > "$OUT/limits.json" <<JSON
{"tokens":80000,"generation":32768,"thinkingTokens":$THINKING,"window":262144,
 "builds":8,"wallSeconds":2400,"deviceSeconds":1500,
 "compileSeconds":180,"probeSeconds":120,"fullSeconds":240}
JSON
bash src/workflow/run_operator.sh "$TASK" "$KB_ROOT" --workflow controlled \
  --target-soc "$TARGET_SOC" --device "$SEAM_ASCEND_DEVICE" --python "$PYTHON" \
  --controlled-budget "$OUT/limits.json" --operator-output-dir "$OUT" --run-id "$ID"
```

首次失败先定位具体环节，修复后从新目录重跑。两组都能正常计量后，建议同版本各做 3 次，交错运行，固定设备负载、题面、评测配置和提示。7 例都对齐；确认显存余量后另测 `Abs-039`（FP32，121 × 121 × 121 × 121），再选未参与调试的逐元素、归约和矩阵题。子集成绩不能替代完整 50 例或整个 benchmark。

## 真机 Agent 按实测改这几处

| 现场信号 | 要改或核实的地方 |
| --- | --- |
| 硬件字段缺失、声明仍全是 8.3 索引 | 对比 `index.json`、`research.json` 和编译器实际包含的头文件。按本机安装修正 [探测](../src/workflow/controlled/context.py) 或 [SDK 头路径](../src/workflow/controlled/knowledge.py)。保留来源白名单和版本标记，缺项不猜。 |
| 多题在同一注册、stream、启动头或链接位置失败 | 从 `builds/<id>/observation.json` 和原始日志复现，用本机 torch_npu / CANN 修正[通用骨架](../src/workflow/controlled/scaffold.py)。验证生成的启动头、Host/Kernel 参数、库装载及首次调用。分块、搬运、精度和计算仍由模型完成。 |
| 网关拒绝参数、计数不一致、长请求看似卡住 | 先核对[请求拼装和计数](../src/workflow/pi/src/controlled/provider.ts)，再改设备机的 `integration/controlled.sh` 和 `status.py`，保留两组相同预算。按请求关联实例、排队、首 token 和结束时间，分开记录工具、卡租约和评测耗时。不要用整机 TPS 代替单题数据。 |
| 多次提前终止、先知空转或压缩后丢失故障信息 | 核对 [干预规则](controlled-operator.md#controller-在工具轮结束时判断进度)、`sessions/` 的压缩记录及 `records/commission-*.json`。区分单次长生成和多轮无进展。只在能复现误判时改 [progress.ts](../src/workflow/pi/src/controlled/progress.ts) 或 [task.ts](../src/workflow/pi/src/controlled/task.ts)，保留有效新证据的对照用例。 |

## 交回每次运行的证据

保存代码版本、现场差异、`$OUT/limits.json`、`$OUT/run-root/$ID/state.json` 的 `workflowPackageId`、`status`、`state.controlled.reason` 和[决策原件](controlled-operator.md#查回决策原件)。每次一行，失败也要保留：

- 首次实质源码编辑（`event=tool`、`path` 在 `sources/` 下且 `substantive=true`）与首次冻结（`event=pack`、`reason=candidate_frozen`）的 `elapsed_ms` 和截至该点累计 `request.spent`。Controller 生成的文件不算首写。
- 各角色生成量、峰值输入、重复检索和零新增次数、拒绝原因、先知触发与交还原因、压缩开销。只统计有 `request` 的请求，摘要在总额内单列，勿重复相加。
- 真实编译次数和首错、是否进入快测、全测与干净重建复验各自的通过数、最终耗时。未执行的阶段写“未评测”。交付要核对同一候选、两个独立全测目录、每轮各 UUID 恰好一次且全部通过、必要的独立输入复核，以及 `workspace/solution.json`。首编成功或单轮全过都不代表已交付。
