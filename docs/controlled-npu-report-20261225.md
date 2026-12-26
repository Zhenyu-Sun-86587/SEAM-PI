# SEAM Controlled 真机交接简报 · 2026-12-25

**本机已跑通自主开发、正式评测、干净重建、发布和独立核验。** 22 个原生批次全部有终态。23 次独立开发中，Abs 两次、未参与前期调试的 GELU 一次正常交付，另 20 次按失败记录。Add、Sum、BatchMatmul 均未交付。每题只取前七个原始 workload，未跑完整 benchmark。各阶段预算和 Harness 发生过变化，汇总用于排障。

## 已验证

| 交付 | 生成 token | 快测 | 全测 / 重建 | 记录目录，位于 `integration/live/` |
| --- | ---: | --- | --- | --- |
| Abs，N 版 | 99,542 | 0/3 → 2/3 → 3/3 | 7/7、7/7 | `batches/subset-7WjLhzOU/results/level1/Abs/trial-t4fEi6iS/` |
| Abs，K 版 | 33,273 | 0/3 → 3/3 | 7/7、7/7 | `batches/subset-haEt6zSa/results/level1/Abs/trial-DhZw60z1/` |
| GELU，J 版 | 47,352 | 3/3 | 7/7、7/7 | `batches/subset-45ydwTS4/results/level1/GELU/trial-7bRGfjb5/` |
| Abs，E 版 | 40,721 | 超时 | 7/7、7/7 | `runs/abs7-NBXm2AUT/` |

四轮均核对了各自的冻结候选、两个不同评测目录、UUID 集合和发布字节。前三轮外层退出码均为 0。原生批次以外的 E 版运行期间我修改了启动脚本，Bash 在 Pi 成功后重读失败，外层退出码 2。已保留 `launcher-error.txt`，用相同独立核验程序复查原件通过，单列这次启动事故。其后采用独立检出并等旧进程结束再切换。

三份 Abs 交付均另测 `Abs-039`，GELU 另测 `GELU-039`，每次都在两个新目录各通过 1/1。GELU 前七例最大绝对误差为 0.001953125，原始容差规则判定通过。J、K 两轮等卡均占总时间约 42%，N 版自动租卡全程仅等 12.6 秒，负载也发生了变化。两张卡并发复查 J、K 共 28 行全部通过。本次 warmup 为 0，iterations 为 1，前七例中位性能均低于参考实现。

固定 80K 的两组对照各 3 轮，均未交付。把单次思考从 null 改为 1,024 后，首次编辑的累计生成量中位数从 35,157 降至 6,837。四份交付都采用默认温度 1.0、单次思考 6,144，整题为 120K 或 160K。温度 0.65 没显示稳定优势。[Qwen 编程配置](https://huggingface.co/Qwen/Qwen3.8-27B)和[社区 Pi 试验](https://doug.sh/posts/tuning-a-local-coding-agent-oh-my-pi/)只用于选择测试点。

**主要瓶颈**包括算子实现、评测等待和先知预算。八卡 39 轮里，31 轮至少编译成功一次，8 轮有正式全测记录。13 次先知委托仅 3 次交回有效格式答复，8 次耗尽预算，2 次流中止。N 版 Abs 在先知截断后由主开发继续修复成功。峰值输入 192,331，933 次有历史的请求均保留思考，未观察到自然超窗或自动压缩。单轮请求速率的中位数为 58.01 token/s。

八卡 984 次请求里 978 次有最终用量，输出 2,555,406 token。另 6 次在失败轮次到达时限后取消，实际用量未知，预算保守扣除 148,888。全部交付都有完整计量。46 个终态与 5 个换卡中断均已保留。

## 改动与限制

- 主仓库在 `SEAM-PI/`，分支 `seam-pi`，快进至 `217f87b` 后保留本地改动，未提交、未推送。旧现场在 `integration/live/backup/` 和 stash `1c213cc`。未改动 `seam_rl`、KernelBench 或评分标准。未向模型提供旧会话、同题实现、解题模板或已交付候选。
- 调整通用工程、设备探测和 SDK 声明检索。增加按题记录的原生批次、两卡互斥租约、超时证据、提交提示、先知交还和流式中止计量。Pi 管理会话、压缩和超窗恢复，Controller 管理工具权限、预算和交付。合成测试验证了阈值压缩和超窗恢复。
- v7 修复了先知更正 JSON 时可丢失结论的问题。三对真实模型合成测试共六次通过。**尚未验证的假设**包括长历史对判断的影响、先知提前交还能否提高真实交付率、6,144 是否为最佳思考上限。四轮成功均早于最终修复。v7 尚未从零重跑整题。
- **v7 验收**。主目录和独立检出各通过 241 项 Pi 测试和 232 项 Python 测试，另有 10 项服务测试和 5 项外部计量测试通过。Python 有一条 torch_npu 弃用警告。最终主目录用正确候选和错误候选并行复核。前者两次 7/7，后者两次 0/7 且均为数值错误。四次进程都正常退出。见 `integration/live/logs/release-verified-v7.json`。

## 本机启动与分析

在 `seam-pi/` 根目录执行。网关 `127.0.0.1:8000` 连接三个 vLLM-Ascend TP2 实例，Qwen3.8-27B Dense BF16，262,144 窗口，单次最多输出 32,768，xhigh，保留历史思考。评测使用独立 uv 环境，CANN 8.3.RC1 和 torch/torch_npu 2.8，自动池只含逻辑卡 2、7。

```bash
curl --noproxy '*' -fsS http://127.0.0.1:8000/balance
SEAM_EVAL_ENV=cann83 SEAM_EVAL_DEVICE=auto bash integration/batch.sh --profile 120k \
  integration/live/logs/sdk-contract-83-2/summary.json level1/Abs
```

**建议**先用两条并行任务复测，按实际持卡和排队时间再调并发。每轮用新工作区。把 120K、6,144、默认温度作为起点，单独对照先知交还干预。优先统计有证据的结论、后续首编和数值错误变化。避免用增加 token 来掩盖排队或执行超时。

从 [八卡详细实验](controlled-npu-eight-20261225.md)、[逐轮测量](controlled-npu-trial-data-20261225.md)、[早期环境对照](controlled-npu-trial-20261225.md)和工作区的 `integration/README.md` 接手。总索引在 `integration/live/{overview,deliveries,comparisons,audit,batch-audit}.json` 和 `summary.jsonl`。各轮的 `wire.jsonl`、`summary.json`、`run-root/<ID>/controlled/` 保存请求计量、工具、先知、租约、编译、评测及失败证据。原会话仅供受权人员本机分析。

本机代码已更新。交接副本在 `integration/live/release-20261225/`，包含 `seam-pi.patch`、`seam-controlled-20261225.tar.gz`、README 和校验清单。`RAW.sha256` 覆盖 3,961 份本机原件。补丁已在干净基线应用并逐文件比对。压缩包不含环境、模型权重、历史会话或候选答案。
