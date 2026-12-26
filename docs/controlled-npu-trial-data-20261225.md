# Controlled 真机逐轮测量 · 2026-12-25

各行代表从新会话开始的一次自主实验。首写、首次冻结和首次编译完成均按累计扣费 token / 自任务开始的秒数记录。首写只计入模型实质修改的 sources/ 文件。编译列只统计真实诊断编译次数，全测及干净复验另占构建额度。快测的混合故障只列原始行数，不能作为通过证据。

换卡中断的行标为 interrupted，耗时为最后一条完整决策的下界，生成量不含未收到用量的在途请求。宿主超时没有完整判定，早期版本可能包含等卡时间。分组统计排除换卡中断。

缺失用量的流如果被取消，按请求上限保守扣费，实际输出未知。请求速度限于有完整计量的请求，以服务报告的输出量除以相应请求总历时，包含排队和预填充。解码速度限于后端计数可唯一归属的请求。分组哈希使用工作流包、补丁、评测器、依赖、外部脚本、题面、Prepare 三份文件和思考上限以外的预算。模型采样、随机运行 ID 和分配的端口可不同。

| 任务与运行 | 环境 | 思考上限 / 温度 / 整题额度 | 实报输出 / 预算扣费 | 秒 | 首写 | 首冻 | 首编完成 | 编译数 | 快测 | 全测 | 干净复验 | 状态 / 启动退出码 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| level1/Abs abs7-hNDe6Hwo | original | null / 默认 / 80K | 80,000 / 80,000 | 1429.8 | 42,702 / 644.5 | 43,515 / 655.6 | 43,515 / 671.1 | 2 | 0/3 | 0/7 | 未评测 | failed / 1 |
| level1/Abs abs7-jq6vztCM | original | 1024 / 默认 / 80K | 37,770 / 37,770 | 765.5 | 6,562 / 144.8 | 11,099 / 200.4 | 11,099 / 216.2 | 6 | 0/3 | 0/7 | 未评测 | blocked / 1 |
| level1/Abs abs7-Gi92mriC | cann83 | 1024 / 默认 / 80K | 29,840 / 29,840 | 600.4 | 5,263 / 133.1 | 7,611 / 162.3 | 7,611 / 177.6 | 7 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-aC76x7Zo | cann83 | null / 默认 / 80K | 58,424 / 58,424 | 1083.6 | 19,447 / 322.5 | 20,368 / 340.0 | 20,368 / 355.0 | 7 | 0/3 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-zQ6QhDW1 | cann83 | null / 默认 / 80K | 80,000 / 80,000 | 1221.8 | 20,069 / 329.6 | 21,187 / 346.1 | 21,187 / 360.7 | 4 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-LAv9iXjc | cann83 | 1024 / 默认 / 80K | 53,886 / 53,886 | 940.5 | 3,521 / 111.5 | 10,305 / 199.4 | 10,305 / 214.7 | 7 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-LEvAJTky | cann83 | 1024 / 默认 / 80K | 34,164 / 34,164 | 687.4 | 15,405 / 241.7 | 15,797 / 249.8 | 15,797 / 264.7 | 7 | 0/3 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-3ZJrOKjX | cann83 | null / 默认 / 80K | 52,003 / 52,003 | ≥790.6 | 33,292 / 516.2 | 未发生 | 未发生 | 0 | 未评测 | 未评测 | 未评测 | interrupted / 无 |
| level1/Abs abs7-5hOpSZjU | cann83 | null / 默认 / 80K | 29,724 / 29,724 | ≥553.4 | 25,794 / 466.4 | 26,927 / 484.1 | 26,927 / 499.2 | 2 | 未评测 | 未评测 | 未评测 | interrupted / 无 |
| level1/Abs abs7-3Ca3m3gS | cann83 | 1024 / 默认 / 80K | 31,560 / 31,560 | ≥605.7 | 4,557 / 111.3 | 未发生 | 未发生 | 0 | 未评测 | 未评测 | 未评测 | interrupted / 无 |
| level1/Abs abs7-1UXTE9Ri | cann83 | 1024 / 默认 / 80K | 27,225 / 27,225 | ≥540.9 | 2,060 / 69.9 | 6,348 / 140.6 | 6,348 / 155.6 | 3 | 未评测 | 未评测 | 未评测 | interrupted / 无 |
| level1/Abs abs7-8BZSHnRk | cann83 | null / 默认 / 80K | 27,133 / 27,133 | ≥529.2 | 24,891 / 459.2 | 25,803 / 473.9 | 25,803 / 488.8 | 2 | 未评测 | 未评测 | 未评测 | interrupted / 无 |
| level1/Abs abs7-GZTG65id | cann83 | null / 默认 / 80K | 80,000 / 80,000 | 1308.8 | 35,157 / 565.8 | 35,970 / 577.6 | 35,970 / 591.9 | 3 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-DMbs0VPD | cann83 | 1024 / 默认 / 80K | 50,020 / 50,020 | 952.4 | 6,837 / 144.8 | 13,129 / 229.9 | 13,129 / 244.3 | 7 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-S8vtvdP2 | cann83 | 1024 / 默认 / 80K | 44,954 / 44,954 | 808.0 | 1,656 / 60.3 | 10,458 / 175.5 | 10,458 / 190.1 | 7 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-P8mJVKNB | cann83 | null / 默认 / 80K | 80,000 / 80,000 | 1334.0 | 39,538 / 620.8 | 41,122 / 646.6 | 41,122 / 661.1 | 4 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-QrBKMkjf | cann83 | null / 默认 / 80K | 66,206 / 66,206 | 1194.9 | 32,253 / 513.0 | 32,622 / 520.7 | 32,622 / 535.2 | 7 | 0/3 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-ozgNNksx | cann83 | 1024 / 默认 / 80K | 46,710 / 46,710 | 1101.8 | 16,033 / 266.3 | 16,723 / 278.4 | 16,723 / 293.4 | 7 | 0/3 → 0/3 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-TXd9WPHp | cann83 | 6144 / 默认 / 160K | 47,224 / 47,224 | 1657.7 | 15,012 / 281.8 | 17,123 / 322.7 | 17,123 / 337.6 | 6 | 0/3，宿主超时 × 1 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Abs abs7-rWmxzrnp | cann83 | null / 默认 / 160K | 65,535 / 65,535 | 1134.7 | 19,328 / 434.5 | 未发生 | 未发生 | 0 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-Tlh7L7ix | cann83 | 1024 / 默认 / 160K | 35,494 / 35,494 | 1147.0 | 6,495 / 146.0 | 21,156 / 390.0 | 21,156 / 404.7 | 5 | 0/3，宿主超时 × 1 | 0/7 | 未评测 | failed / 1 |
| level1/Abs abs7-ReXyHeve | cann83 | 6144 / 0.65 / 160K | 121,463 / 121,463 | 3057.2 | 19,086 / 335.3 | 21,001 / 366.9 | 21,001 / 399.0 | 6 | 0/3 → 0/7 → 0/7，宿主超时 × 2 | 0/7，宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Abs abs7-2URB5exf | cann83 | 6144 / 0.65 / 160K | 40,883 / 40,883 | 1369.2 | 14,695 / 266.1 | 36,589 / 616.8 | 36,589 / 631.7 | 3 | 宿主超时 × 1 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Abs abs7-rPM9cxGg | cann83 | 1024 / 默认 / 160K | 28,066 / 28,066 | 1128.7 | 6,515 / 141.4 | 26,621 / 454.4 | 26,621 / 468.7 | 2 | 宿主超时 × 1 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Abs abs7-SagnhWW8 | cann83 | null / 默认 / 160K | 45,599 / 45,599 | 1410.6 | 33,137 / 575.8 | 34,183 / 606.3 | 34,183 / 621.2 | 2 | 宿主超时 × 1 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Abs abs7-NBXm2AUT | cann83 | 6144 / 默认 / 160K | 40,721 / 40,721 | 1329.2 | 8,460 / 174.4 | 34,215 / 616.3 | 34,215 / 631.1 | 6 | 宿主超时 × 1 | 7/7 | 7/7 | complete / 2 |
| level1/Abs trial-AImKI994 | cann83 | 6144 / 默认 / 80K | 80,000 / 80,000 | 1439.7 | 22,421 / 387.1 | 24,266 / 418.9 | 24,266 / 449.9 | 2 | 2/3 | 未评测 | 未评测 | failed / 1 |
| level1/Abs abs7-FbygS2Xm | cann83 | 6144 / 默认 / 80K | 57,365 / 57,365 | 1839.6 | 17,430 / 315.2 | 18,491 / 330.6 | 18,491 / 345.0 | 5 | 2/3，宿主超时 × 1 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Abs abs7-HpAVWy55 | cann83 | 6144 / 默认 / 80K | 80,000 / 80,000 | 1602.9 | 19,080 / 336.1 | 20,843 / 362.9 | 20,843 / 377.0 | 5 | 0/3 → 0/3 | 未评测 | 未评测 | failed / 1 |
| level1/Abs trial-AaCpZPWY | cann83 | 6144 / 默认 / 80K | 40,994 / 40,994 | 1366.5 | 27,497 / 442.5 | 30,606 / 493.2 | 30,606 / 507.5 | 4 | 宿主超时 × 1 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Add trial-XjzBI51z | cann83 | 6144 / 默认 / 80K | 80,000 / 80,000 | 1572.7 | 30,631 / 541.8 | 55,689 / 912.0 | 55,689 / 943.1 | 3 | 0/5 → 0/5 | 未评测 | 未评测 | failed / 1 |
| level1/Sum trial-hynGBdm8 | cann83 | 6144 / 默认 / 80K | 80,000 / 80,000 | 1330.0 | 21,328 / 421.5 | 78,215 / 1287.6 | 78,215 / 1302.1 | 1 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level3/BatchMatmul trial-EMBEPAPs | cann83 | 6144 / 默认 / 80K | 46,183 / 46,183 | 847.6 | 未发生 | 未发生 | 未发生 | 0 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs trial-FjSo6UA6 | cann83 | 6144 / 默认 / 120K | 100,437 / 100,437 | 2682.3 | 9,230 / 192.9 | 20,361 / 359.6 | 20,361 / 373.8 | 9 | 0/3 → 0/3 | 未评测 | 未评测 | failed / 1 |
| level1/Abs trial-gFHNEotF | cann83 | 6144 / 默认 / 120K | 51,235 / 51,235 | 2757.7 | 23,050 / 433.8 | 23,892 / 450.4 | 23,892 / 465.3 | 4 | 宿主超时 × 2 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Abs trial-Av8k5MlU | cann83 | 6144 / 默认 / 120K | 51,311 / 84,079 | 2760.4 | 16,581 / 258.8 | 17,958 / 287.3 | 17,958 / 317.3 | 3 | 0/3，宿主超时 × 1 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Abs trial-rUo0LNdb | cann83 | 6144 / 0.65 / 120K | 92,793 / 120,000 | 2760.9 | 13,775 / 273.9 | 26,173 / 459.9 | 26,173 / 474.2 | 4 | 0/3 → 0/3 → 0/3 | 未评测 | 未评测 | failed / 1 |
| level1/Abs trial-AJHjWdOn | cann83 | 6144 / 默认 / 120K | 61,647 / 61,647 | 2700.8 | 8,208 / 168.3 | 15,104 / 261.4 | 15,104 / 275.8 | 7 | 0/3 → 0/3 → 0/3 → 0/3 | 未评测 | 未评测 | failed / 1 |
| level1/Abs trial-A3hyqVmI | cann83 | 6144 / 0.65 / 120K | 61,244 / 61,244 | 2609.7 | 27,135 / 401.0 | 28,848 / 426.2 | 28,848 / 440.9 | 2 | 宿主超时 × 1 | 0/7，宿主超时 × 1 | 未评测 | failed / 1 |
| level1/Sum trial-giWePnYJ | cann83 | 6144 / 默认 / 120K | 77,891 / 77,891 | 2570.1 | 27,352 / 619.5 | 50,337 / 1078.7 | 50,337 / 1093.2 | 4 | failure，退出 139，记录 0/7 行 → 0/7 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level3/BatchMatmul trial-23sJjwNB | cann83 | 6144 / 默认 / 120K | 98,323 / 120,000 | 2761.6 | 30,752 / 523.2 | 36,760 / 613.2 | 36,760 / 625.4 | 6 | 0/2 | 未评测 | 未评测 | failed / 1 |
| level1/Abs trial-e19if6jg | cann83 | 6144 / 默认 / 120K | 45,400 / 45,400 | 2580.4 | 14,527 / 270.8 | 19,031 / 360.4 | 19,031 / 372.6 | 3 | 宿主超时 × 1 | 宿主超时 × 2 | 未评测 | failed / 1 |
| level1/Abs trial-3By160oB | cann83 | 6144 / 默认 / 120K | 76,425 / 109,193 | 2760.3 | 22,976 / 406.6 | 25,288 / 443.8 | 25,288 / 459.2 | 5 | 0/3，宿主超时 × 1 | 5/7 | 未评测 | failed / 1 |
| level1/GELU trial-7bRGfjb5 | cann83 | 6144 / 默认 / 120K | 47,352 / 47,352 | 2464.3 | 22,233 / 481.5 | 23,568 / 504.2 | 23,568 / 519.3 | 4 | 3/3 | 7/7 | 7/7 | complete / 0 |
| level1/Add trial-7t9Zr73E | cann83 | 6144 / 默认 / 120K | 114,292 / 114,292 | 2621.5 | 38,206 / 718.5 | 65,479 / 1219.1 | 65,479 / 1234.0 | 4 | 0/6 → 0/6 | 未评测 | 未评测 | failed / 1 |
| level1/Abs trial-HEs74h8M | cann83 | 6144 / 默认 / 120K | 32,488 / 32,488 | 2587.7 | 15,630 / 340.5 | 23,718 / 482.9 | 23,718 / 514.5 | 2 | 宿主超时 × 2 | 宿主超时 × 3 | 未评测 | failed / 1 |
| level1/Abs trial-DhZw60z1 | cann83 | 6144 / 默认 / 120K | 33,273 / 33,273 | 1921.2 | 21,497 / 446.3 | 24,501 / 483.4 | 24,501 / 514.5 | 3 | 0/3 → 3/3 | 7/7 | 7/7 | complete / 0 |
| level1/Abs trial-0OpyLh0N | cann83 | 6144 / 默认 / 120K | 65,493 / 78,957 | 2221.1 | 22,138 / 595.7 | 24,742 / 628.4 | 24,742 / 643.2 | 6 | 0/4 → 0/4 → 0/4 | 未评测 | 未评测 | failed / 1 |
| level1/Abs trial-2NVRbOu8 | cann83 | 6144 / 默认 / 120K | 73,641 / 94,645 | 2221.0 | 14,629 / 325.3 | 17,753 / 379.2 | 17,753 / 394.1 | 4 | 2/3 → 2/3 | 未评测 | 未评测 | failed / 1 |
| level3/BatchMatmul trial-aZFiVW9E | cann83 | 6144 / 默认 / 120K | 115,202 / 115,202 | 2542.0 | 14,091 / 298.7 | 17,509 / 357.1 | 17,509 / 372.0 | 10 | 未评测 | 未评测 | 未评测 | failed / 1 |
| level1/Abs trial-t4fEi6iS | cann83 | 6144 / 默认 / 120K | 99,542 / 99,542 | 2492.2 | 8,525 / 191.8 | 30,009 / 622.5 | 30,009 / 636.9 | 8 | 0/3 → 2/3 → 3/3 | 7/7 | 7/7 | complete / 0 |

## abs7-hNDe6Hwo · level1/Abs · null / 默认 / 80K

- 环境 original，工作流包 `c4981a1cd35ca5c9bb2038b7e5a955e0cc1bb5fdc6c54d0c4cc299c1eff2ed7a`，代码差异 SHA-256 `b2fe2db44c70250c78352d8c6ac8722c15e7efcabc4c9e7f9d68dea99a4a81e3`。同条件分组 `83cf6bed502b`。
- 索引 8.3.0.1.200，目标 SDK 9.3.0.P253，声明 target_header × 61，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `2f0bddf02950`。
- 结束状态 failed，budget_exhausted。记录的原因 `Pi turn ended: length`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 5 次，实际持卡 0 × 5，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 54.2 秒。首个请求输入 17604，生成 29659。16 次请求，峰值输入 120916，按角色扣费 developer × 80000。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 16。请求输出速度 66.99 token/s，解码 72.8 token/s，可独立归属的解码样本 15。首 token 中位数 1.4535 秒，排队中位数 7e-05 秒。报告思考量 74573，单次峰值 29502，携带思考历史 15 次，结束类型 length × 1、stop × 2、tool_calls × 13。
- 工具 13 轮，服务端发起 20 次，累计工具时间 29.35 秒。开发者 evidence × 3、lookup × 10、replay × 2、write × 3。先知 无。拒绝 Error: Path outside authorized scope × 1、Error: Unknown evidence file × 1。
- 查询 10 次，同会话同查询重复 0 次，当轮记录零新增 6 次，按会话去重后零新增 6 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@29659、submit_candidate@42702、submit_candidate@54667。先知委托 0 次。构建扣费 3/8，剩余 token 0。设备锁等待 0.00 秒，持有 125.03 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 15.37 | op_kernel/kernel.cpp:88:17: error: use of undeclared identifier 'bfloat16' |
| 2 | 33.68 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 12.49 | 0/3 | INCORRECT_NUMERICAL × 1、RUNTIME_ERROR × 2 | Abs-001 correctness、Abs-006 candidate、Abs-007 reference |
| full | 71.50 | 0/7 | INCORRECT_NUMERICAL × 5、RUNTIME_ERROR × 2 | Abs-001 correctness、Abs-002 correctness、Abs-003 correctness、Abs-004 correctness、Abs-005 correctness、Abs-006 runtime、Abs-007 runtime |
| diagnose | 12.72 | 0/1 | INCORRECT_NUMERICAL × 1 | Abs-001 correctness |
| replay | 14.07 | 0/1 | INCORRECT_NUMERICAL × 1 | Abs-007 correctness |
| replay | 13.94 | 0/1 | RUNTIME_ERROR × 1 | Abs-006 candidate |

原件位于 `integration/live/runs/abs7-hNDe6Hwo/`。详细索引为同目录 `summary.json`。

## abs7-jq6vztCM · level1/Abs · 1024 / 默认 / 80K

- 环境 original，工作流包 `c4981a1cd35ca5c9bb2038b7e5a955e0cc1bb5fdc6c54d0c4cc299c1eff2ed7a`，代码差异 SHA-256 `b2fe2db44c70250c78352d8c6ac8722c15e7efcabc4c9e7f9d68dea99a4a81e3`。同条件分组 `83cf6bed502b`。
- 索引 8.3.0.1.200，目标 SDK 9.3.0.P253，声明 target_header × 61，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `2f0bddf02950`。
- 结束状态 blocked，evaluation_unavailable。记录的原因 `full 0/7 passed (complete)`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 2 次，实际持卡 0 × 2，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 54.1 秒。首个请求输入 17604，生成 1129。42 次请求，峰值输入 115955，按角色扣费 developer × 37770。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 42。请求输出速度 70.99 token/s，解码 76.72 token/s，可独立归属的解码样本 42。首 token 中位数 0.5685 秒，排队中位数 7e-05 秒。报告思考量 23917，单次峰值 1023，携带思考历史 41 次，结束类型 stop × 7、tool_calls × 35。
- 工具 35 轮，服务端发起 45 次，累计工具时间 1.87 秒。开发者 edit × 11、evidence × 4、lookup × 17、read × 2、write × 10。先知 无。拒绝 Error: Unknown evidence file × 1。
- 查询 17 次，同会话同查询重复 1 次，当轮记录零新增 10 次，按会话去重后零新增 13 次，完全重复但当时算作有新增 3 次。
- 进度信号和当时累计扣费为 no_edit@4082、submit_candidate@7062、submit_candidate@14715、no_edit@19055、submit_candidate@22808、submit_candidate@24360、submit_candidate@32043、submit_candidate@34827。先知委托 0 次。构建扣费 7/8，剩余 token 42230。设备锁等待 0.00 秒，持有 54.83 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 15.65 | op_kernel/kernel.cpp:20:11: error: no member named 'InitBuffer' in 'AscendC::TQue<AscendC::TPosition::GM, 1, 0>' |
| 2 | 15.74 | op_kernel/kernel.cpp:95:22: error: unknown type name '__half'; did you mean 'half'? |
| 3 | 15.71 | op_kernel/kernel.cpp:100:10: error: no matching member function for call to 'ReleaseEventID' |
| 4 | 15.03 | op_kernel/kernel.cpp:100:10: error: no matching member function for call to 'ReleaseEventID' |
| 5 | 15.55 | op_kernel/kernel.cpp:121:22: error: use of undeclared identifier 'bf16' |
| 6 | 33.22 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 11.71 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| full | 42.90 | 0/7 | RUNTIME_ERROR × 7 | Abs-001 runtime、Abs-002 runtime、Abs-003 runtime、Abs-004 runtime、Abs-005 runtime、Abs-006 runtime、Abs-007 runtime |

原件位于 `integration/live/runs/abs7-jq6vztCM/`。详细索引为同目录 `summary.json`。

## abs7-Gi92mriC · level1/Abs · 1024 / 默认 / 80K

- 环境 cann83，工作流包 `bf86ab488acb2e287209f324447d4cbf7e82f130c5b8a8a5be488797ebe3ca9d`，代码差异 SHA-256 `0e02864876a7d587eed688b99c2705dce896d1f7f309984f3a605f091739f1b0`。同条件分组 `2e2eb158ab17`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 50，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `5d63c6eada82`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: build budget or verification reserve`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 63.9 秒。首个请求输入 15702，生成 1085。32 次请求，峰值输入 91188，按角色扣费 developer × 29840。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 32。请求输出速度 73.99 token/s，解码 79.95 token/s，可独立归属的解码样本 32。首 token 中位数 0.7595 秒，排队中位数 7e-05 秒。报告思考量 18350，单次峰值 1023，携带思考历史 31 次，结束类型 stop × 8、tool_calls × 24。
- 工具 24 轮，服务端发起 29 次，累计工具时间 1.16 秒。开发者 edit × 10、lookup × 10、read × 1、write × 5。先知 无。拒绝 Error: Unknown evidence file × 1、Tool submit not found × 2。
- 查询 10 次，同会话同查询重复 0 次，当轮记录零新增 1 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 2 次。
- 进度信号和当时累计扣费为 submit_candidate@5263、submit_candidate@11644、submit_candidate@13666、submit_candidate@14461、submit_candidate@15863、submit_candidate@17872、no_edit@22507、submit_candidate@28911、submit_candidate@29703。先知委托 0 次。构建扣费 7/8，剩余 token 50160。设备锁等待 0.00 秒，持有 0.00 秒。
- 调用未注册的 submit 工具被拒后，#17 到 candidate_frozen 为 1 次请求 / 265 token、#66 到 candidate_frozen 为 1 次请求 / 253 token。区间用量可能包含其他开发操作。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 15.14 | op_kernel/kernel.cpp:39:10: error: value of type 'mem_t' is not implicitly convertible to 'AscendC::TPosition' |
| 2 | 14.96 | op_kernel/kernel.cpp:39:10: error: no member named 'UB' in 'AscendC::TPosition'; did you mean simply 'UB'? |
| 3 | 15.05 | op_kernel/kernel.cpp:41:50: error: no matching function for call to 'TileElems' |
| 4 | 14.65 | op_kernel/kernel.cpp:56:25: error: reinterpret_cast from 'const __gm__ uint8_t *' (aka 'const __gm__ unsigned char *') to '__gm__ float *' casts away qualifiers |
| 5 | 15.20 | op_kernel/kernel.cpp:83:56: error: non-constant-expression cannot be narrowed from type 'uint32_t' (aka 'unsigned int') to 'uint8_t' (aka 'unsigned char') in initializer list [-Wc++11-narrowing] |
| 6 | 15.04 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 7 | 32.20 | op_host/host.cpp:19:67: error: ‘ScalarTypeToString’ is not a member of ‘at’ |

原件位于 `integration/live/runs/abs7-Gi92mriC/`。详细索引为同目录 `summary.json`。

## abs7-aC76x7Zo · level1/Abs · null / 默认 / 80K

- 环境 cann83，工作流包 `bf86ab488acb2e287209f324447d4cbf7e82f130c5b8a8a5be488797ebe3ca9d`，代码差异 SHA-256 `0e02864876a7d587eed688b99c2705dce896d1f7f309984f3a605f091739f1b0`。同条件分组 `2e2eb158ab17`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 50，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `5d63c6eada82`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: build budget or verification reserve`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 1 次，实际持卡 0 × 1，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 65.0 秒。首个请求输入 15702，生成 19447。29 次请求，峰值输入 116870，按角色扣费 developer × 58424。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 29。请求输出速度 67.71 token/s，解码 73.14 token/s，可独立归属的解码样本 29。首 token 中位数 1.103 秒，排队中位数 8e-05 秒。报告思考量 49675，单次峰值 17372，携带思考历史 28 次，结束类型 stop × 8、tool_calls × 21。
- 工具 21 轮，服务端发起 26 次，累计工具时间 1.00 秒。开发者 edit × 9、evidence × 1、lookup × 9、write × 5。先知 无。拒绝 Error: Path outside authorized scope × 2。
- 查询 9 次，同会话同查询重复 0 次，当轮记录零新增 3 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@19447、submit_candidate@21018、submit_candidate@22473、submit_candidate@22902、no_new_evidence@31316、submit_candidate@48974、submit_candidate@49763、submit_candidate@51953、submit_candidate@58234。先知委托 0 次。构建扣费 7/8，剩余 token 21576。设备锁等待 0.00 秒，持有 16.17 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.81 | op_kernel/kernel.cpp:20:10: error: use of undeclared identifier 'QuePos' |
| 2 | 14.98 | op_kernel/kernel.cpp:20:10: error: no member named 'UB' in 'AscendC::TPosition'; did you mean simply 'UB'? |
| 3 | 14.40 | op_kernel/kernel.cpp:69:52: error: non-constant-expression cannot be narrowed from type 'unsigned int' to 'uint8_t' (aka 'unsigned char') in initializer list [-Wc++11-narrowing] |
| 4 | 14.53 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 5 | 14.86 | op_kernel/kernel.cpp:35:5: error: use of undeclared identifier 'Set' |
| 6 | 23.30 | op_host/host.cpp:3:10: fatal error: acl/aclrt.h: No such file or directory |
| 7 | 31.40 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 16.16 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness |

原件位于 `integration/live/runs/abs7-aC76x7Zo/`。详细索引为同目录 `summary.json`。

## abs7-zQ6QhDW1 · level1/Abs · null / 默认 / 80K

- 环境 cann83，工作流包 `a99f894abad1c48c693ea7811d6b7aa81ce93f0f73475ca796e4e4dd8d165fe5`，代码差异 SHA-256 `28f9cdc1d8026ba909efbd7f5f05602eafac29c1bf3844f1eb7eb46ff549d372`。同条件分组 `2c1e9369bc87`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: controlled_token_budget_exhausted`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 63.1 秒。首个请求输入 15968，生成 12436。19 次请求，峰值输入 69743，按角色扣费 developer × 36563、oracle × 43437。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 19。请求输出速度 73.25 token/s，解码 75.26 token/s，可独立归属的解码样本 19。首 token 中位数 1.197 秒，排队中位数 7e-05 秒。报告思考量 73835，单次峰值 12694，携带思考历史 17 次，结束类型 length × 1、stop × 5、tool_calls × 13。
- 工具 13 轮，服务端发起 28 次，累计工具时间 1.09 秒。开发者 edit × 5、lookup × 5、write × 4。先知 evidence × 5、lookup × 5、read × 3。拒绝 Error: Path outside authorized scope × 1。
- 查询 10 次，同会话同查询重复 0 次，当轮记录零新增 2 次，按会话去重后零新增 2 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@20069、no_new_evidence@20237、submit_candidate@21591、submit_candidate@22651、submit_candidate@36342。先知委托 1 次。构建扣费 4/8，剩余 token 0。设备锁等待 0.00 秒，持有 0.00 秒。
- 先知 `commission-be8573db-7aac-49e1-8832-1d71add5b3cd` 在累计 36,563、剩 4 次构建时因 repeated_failure 介入。4 次请求，共 43,437 token、589.4 秒。判定 generation_truncated，越界引用 0/0，交还原因 `commission_budget_exhausted`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.45 | op_kernel/kernel.cpp:15:5: error: unknown type name 'TPipe'; did you mean 'AscendC::TPipe'? |
| 2 | 14.64 | op_kernel/kernel.cpp:54:54: error: non-constant-expression cannot be narrowed from type 'uint32_t' (aka 'unsigned int') to 'uint8_t' (aka 'unsigned char') in initializer list [-Wc++11-narrowing] |
| 3 | 15.01 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 4 | 14.62 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |

原件位于 `integration/live/runs/abs7-zQ6QhDW1/`。详细索引为同目录 `summary.json`。

## abs7-LAv9iXjc · level1/Abs · 1024 / 默认 / 80K

- 环境 cann83，工作流包 `a99f894abad1c48c693ea7811d6b7aa81ce93f0f73475ca796e4e4dd8d165fe5`，代码差异 SHA-256 `28f9cdc1d8026ba909efbd7f5f05602eafac29c1bf3844f1eb7eb46ff549d372`。同条件分组 `2c1e9369bc87`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 failed，budget_exhausted。记录的原因 `No repair build available beyond the verification reserve`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 64.2 秒。首个请求输入 15966，生成 1120。50 次请求，峰值输入 106955，按角色扣费 developer × 37639、oracle × 16247。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 50。请求输出速度 71.36 token/s，解码 76.97 token/s，可独立归属的解码样本 50。首 token 中位数 0.9885 秒，排队中位数 7e-05 秒。报告思考量 38180，单次峰值 1023，携带思考历史 48 次，结束类型 stop × 8、tool_calls × 42。
- 工具 42 轮，服务端发起 67 次，累计工具时间 2.98 秒。开发者 edit × 9、evidence × 4、lookup × 8、read × 3、write × 10。先知 evidence × 8、lookup × 18、read × 4。拒绝 Error: Path outside authorized scope × 2、Error: edit requires exactly one match × 1。
- 查询 26 次，同会话同查询重复 0 次，当轮记录零新增 9 次，按会话去重后零新增 9 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@3521、submit_candidate@11442、submit_candidate@19458、submit_candidate@21498、submit_candidate@23077、no_edit@27960、submit_candidate@29541、conclude@47493、submit_candidate@52498。先知委托 1 次。构建扣费 7/8，剩余 token 26114。设备锁等待 0.00 秒，持有 0.00 秒。
- 先知 `commission-b1c06172-6516-4631-9b03-e27fee2ca09e` 在累计 33,534、剩 2 次构建时因 repeated_failure 介入。13 次请求，共 16,247 token、236.0 秒。判定 narrowed，越界引用 1/7，交还原因 `rejected_advice`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 15.18 | op_kernel/kernel.cpp:12:5: error: unknown type name 'TPipe'; did you mean 'AscendC::TPipe'? |
| 2 | 15.28 | op_kernel/kernel.cpp:15:30: error: no matching constructor for initialization of 'TBuf<TPosition::VECCALC>' |
| 3 | 14.79 | op_kernel/kernel.cpp:55:21: error: use of undeclared identifier 'GetTensorDesc' |
| 4 | 15.14 | op_kernel/kernel.cpp:17:21: error: no matching constructor for initialization of 'GlobalTensor<half>' |
| 5 | 15.08 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 6 | 14.87 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 7 | 14.85 | op_kernel/kernel.cpp:24:15: error: half precision operation is not allowed in aicore function |

原件位于 `integration/live/runs/abs7-LAv9iXjc/`。详细索引为同目录 `summary.json`。

## abs7-LEvAJTky · level1/Abs · 1024 / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `1846c9d6fe92`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 failed，budget_exhausted。记录的原因 `No repair build available beyond the verification reserve`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 1 次，实际持卡 0 × 1，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.1 秒。首个请求输入 16089，生成 1051。32 次请求，峰值输入 89154，按角色扣费 developer × 34164。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 32。请求输出速度 67.34 token/s，解码 75.23 token/s，可独立归属的解码样本 27。首 token 中位数 0.8085 秒，排队中位数 7e-05 秒。报告思考量 15713，单次峰值 1023，携带思考历史 31 次，结束类型 stop × 7、tool_calls × 25。
- 工具 25 轮，服务端发起 30 次，累计工具时间 1.17 秒。开发者 edit × 6、lookup × 11、read × 7、write × 3。先知 无。拒绝 Error: ENOENT: no such file or directory, realpath 'integration/live/runs/abs7-LEvAJTky/workspace/sources/kernel.cpp' × 1、Tool submit not found × 2。
- 查询 11 次，同会话同查询重复 0 次，当轮记录零新增 6 次，按会话去重后零新增 6 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_new_evidence@2351、submit_candidate@15405、submit_candidate@17637、submit_candidate@18204、submit_candidate@18913、no_new_evidence@19167、submit_candidate@21888、submit_candidate@22408、submit_candidate@28198。先知委托 0 次。构建扣费 7/8，剩余 token 45836。设备锁等待 0.00 秒，持有 16.44 秒。
- 调用未注册的 submit 工具被拒后，#59 到 candidate_frozen 为 1 次请求 / 239 token、#82 到 candidate_frozen 为 1 次请求 / 254 token。区间用量可能包含其他开发操作。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.82 | op_kernel/kernel.cpp:40:37: error: member reference base type '__gm__ uint8_t *' (aka '__gm__ unsigned char *') is not a structure or union |
| 2 | 14.57 | op_kernel/kernel.cpp:40:31: error: static_cast from '__gm__ uint8_t *' (aka '__gm__ unsigned char *') to '__gm__ half *' is not allowed |
| 3 | 15.15 | op_kernel/kernel.cpp:53:16: error: no matching member function for call to 'SetGlobalBuffer' |
| 4 | 15.30 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 5 | 15.36 | op_kernel/kernel.cpp:63:9: error: call to 'Abs' is ambiguous |
| 6 | 14.75 | impl/dav_c220/kernel_operator_vec_unary_impl.h:58:5: error: static assertion failed due to requirement 'SupportType<__bf16, half, float>()': Failed to check dtype in Abs, current api support dtype combination is src and dst both: half / float. |
| 7 | 31.48 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 16.43 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness |

原件位于 `integration/live/runs/abs7-LEvAJTky/`。详细索引为同目录 `summary.json`。

## abs7-3ZJrOKjX · level1/Abs · null / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `1846c9d6fe92`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 interrupted，host_reallocation。记录的原因 `无`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 无。
- Prepare 用时 30.3 秒。首个请求输入 16093，生成 8025。23 次请求，峰值输入 86706，按角色扣费 developer × 44836、oracle × 7167。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 23。请求输出速度 68.93 token/s，解码 74.07 token/s，可独立归属的解码样本 12。首 token 中位数 0.799 秒，排队中位数 0.00605 秒。报告思考量 37765，单次峰值 12780，携带思考历史 21 次，结束类型 tool_calls × 23。
- 工具 23 轮，服务端发起 40 次，累计工具时间 1.77 秒。开发者 edit × 1、evidence × 5、lookup × 6、read × 1、write × 10。先知 evidence × 3、lookup × 10、read × 4。拒绝 无。
- 查询 16 次，同会话同查询重复 0 次，当轮记录零新增 6 次，按会话去重后零新增 6 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@9066、submit_candidate@33292、no_new_evidence@38480、no_new_evidence@41808、development_stalled@44836。先知委托 1 次。构建扣费 0/8，剩余 token 27997。设备锁等待 0.00 秒，持有 0.00 秒。
- 节点换卡中断，最后一条完整决策在 790.6 秒。只汇总有用量记录的请求，不纳入完整轮次比较。
- 先知 `commission-c221140d-9090-4264-aa30-90071912b56a` 在累计 44,836、剩 8 次构建时因 development_stalled 介入。6 次请求，共 7,167 token、未记录交还时间。判定 无，越界引用 0/0，交还原因 `未交还`。

原件位于 `integration/live/runs/abs7-3ZJrOKjX/`。详细索引为同目录 `summary.json`。

## abs7-5hOpSZjU · level1/Abs · null / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `1846c9d6fe92`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 interrupted，host_reallocation。记录的原因 `无`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 无。
- Prepare 用时 32.1 秒。首个请求输入 16091，生成 23491。6 次请求，峰值输入 59198，按角色扣费 developer × 29724。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 6。请求输出速度 60.69 token/s，解码 73.97 token/s，可独立归属的解码样本 2。首 token 中位数 1.454 秒，排队中位数 0.01616 秒。报告思考量 24961，单次峰值 23397，携带思考历史 5 次，结束类型 stop × 2、tool_calls × 4。
- 工具 4 轮，服务端发起 7 次，累计工具时间 0.12 秒。开发者 evidence × 2、lookup × 1、write × 4。先知 无。拒绝 无。
- 查询 1 次，同会话同查询重复 0 次，当轮记录零新增 1 次，按会话去重后零新增 1 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@23491、submit_candidate@25794、submit_candidate@29325。先知委托 0 次。构建扣费 2/8，剩余 token 50276。设备锁等待 0.00 秒，持有 0.00 秒。
- 节点换卡中断，最后一条完整决策在 553.4 秒。只汇总有用量记录的请求，不纳入完整轮次比较。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 15.02 | op_kernel/kernel.cpp:25:5: error: unknown type name 'TPipe'; did you mean 'AscendC::TPipe'? |
| 2 | 14.50 | op_kernel/kernel.cpp:68:46: error: no matching function for call to 'Min64' |

原件位于 `integration/live/runs/abs7-5hOpSZjU/`。详细索引为同目录 `summary.json`。

## abs7-3Ca3m3gS · level1/Abs · 1024 / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `1846c9d6fe92`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 interrupted，host_reallocation。记录的原因 `无`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 无。
- Prepare 用时 31.2 秒。首个请求输入 16093，生成 1108。34 次请求，峰值输入 60408，按角色扣费 developer × 17439、oracle × 14121。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 34。请求输出速度 55.65 token/s，解码 57.7 token/s，可独立归属的解码样本 23。首 token 中位数 1.0265 秒，排队中位数 0.00826 秒。报告思考量 20638，单次峰值 1023，携带思考历史 32 次，结束类型 stop × 2、tool_calls × 32。
- 工具 32 轮，服务端发起 53 次，累计工具时间 2.69 秒。开发者 edit × 3、evidence × 4、lookup × 1、read × 1、write × 6。先知 evidence × 5、lookup × 23、read × 5。拒绝 Error: Path outside authorized scope × 3、Error: Unknown evidence file × 2。
- 查询 24 次，同会话同查询重复 0 次，当轮记录零新增 12 次，按会话去重后零新增 12 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@6821、no_edit@10766、no_new_evidence@11846、conclude@28572、submit_candidate@31560。先知委托 1 次。构建扣费 0/8，剩余 token 48440。设备锁等待 0.00 秒，持有 0.00 秒。
- 节点换卡中断，最后一条完整决策在 605.7 秒。只汇总有用量记录的请求，不纳入完整轮次比较。
- 先知 `commission-f24538b4-264a-4195-bd95-cf99ddd36643` 在累计 16,034、剩 8 次构建时因 consult 介入。18 次请求，共 14,121 token、237.2 秒。判定 answered，越界引用 0/6，交还原因 `investigation_returned`。

原件位于 `integration/live/runs/abs7-3Ca3m3gS/`。详细索引为同目录 `summary.json`。

## abs7-1UXTE9Ri · level1/Abs · 1024 / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `1846c9d6fe92`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 interrupted，host_reallocation。记录的原因 `无`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 无。
- Prepare 用时 31.1 秒。首个请求输入 16091，生成 1102。24 次请求，峰值输入 75374，按角色扣费 developer × 27225。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 24。请求输出速度 59.28 token/s，解码 66.57 token/s，可独立归属的解码样本 11。首 token 中位数 1.0445 秒，排队中位数 0.02025 秒。报告思考量 15939，单次峰值 1023，携带思考历史 23 次，结束类型 stop × 3、tool_calls × 21。
- 工具 21 轮，服务端发起 26 次，累计工具时间 0.77 秒。开发者 edit × 3、evidence × 2、lookup × 7、read × 5、write × 5。先知 无。拒绝 Error: Path outside authorized scope × 3、Error: Unknown evidence file × 1。
- 查询 7 次，同会话同查询重复 0 次，当轮记录零新增 5 次，按会话去重后零新增 5 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@3143、no_new_evidence@5539、no_new_evidence@5787、submit_candidate@9893、submit_candidate@12258、no_edit@17587、submit_candidate@21488。先知委托 0 次。构建扣费 3/8，剩余 token 52775。设备锁等待 0.00 秒，持有 0.00 秒。
- 节点换卡中断，最后一条完整决策在 540.9 秒。只汇总有用量记录的请求，不纳入完整轮次比较。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.87 | op_kernel/kernel.cpp:26:59: error: unexpected type name 'uint64_t': expected expression |
| 2 | 15.32 | op_kernel/kernel.cpp:42:9: error: no matching function for call to 'DataCopy' |
| 3 | 14.81 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |

原件位于 `integration/live/runs/abs7-1UXTE9Ri/`。详细索引为同目录 `summary.json`。

## abs7-8BZSHnRk · level1/Abs · null / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `1846c9d6fe92`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 interrupted，host_reallocation。记录的原因 `无`。已发布 False，交付复核 False。
- 评测配置 0，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 无。
- Prepare 用时 31.6 秒。首个请求输入 16093，生成 17240。5 次请求，峰值输入 58546，按角色扣费 developer × 27133。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 5。请求输出速度 58.22 token/s，解码 62.06 token/s，可独立归属的解码样本 2。首 token 中位数 2.208 秒，排队中位数 0.01555 秒。报告思考量 23866，单次峰值 17102，携带思考历史 4 次，结束类型 stop × 2、tool_calls × 3。
- 工具 3 轮，服务端发起 7 次，累计工具时间 0.21 秒。开发者 edit × 1、evidence × 2、lookup × 2、write × 2。先知 无。拒绝 无。
- 查询 2 次，同会话同查询重复 0 次，当轮记录零新增 1 次，按会话去重后零新增 1 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@17240、submit_candidate@24891、submit_candidate@26753。先知委托 0 次。构建扣费 2/8，剩余 token 52867。设备锁等待 0.00 秒，持有 0.00 秒。
- 节点换卡中断，最后一条完整决策在 529.2 秒。只汇总有用量记录的请求，不纳入完整轮次比较。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.82 | op_kernel/kernel.cpp:17:10: error: no member named 'UB' in 'AscendC::TPosition'; did you mean simply 'UB'? |
| 2 | 14.83 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |

原件位于 `integration/live/runs/abs7-8BZSHnRk/`。详细索引为同目录 `summary.json`。

## abs7-GZTG65id · level1/Abs · null / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `2b171d3cbab5`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: controlled_token_budget_exhausted`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.6 秒。首个请求输入 16089，生成 11940。14 次请求，峰值输入 102810，按角色扣费 developer × 63848、oracle × 16152。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 14。请求输出速度 65.14 token/s，解码 69.66 token/s，可独立归属的解码样本 7。首 token 中位数 1.1965 秒，排队中位数 0.01082 秒。报告思考量 72318，单次峰值 17751，携带思考历史 12 次，结束类型 length × 1、stop × 3、tool_calls × 10。
- 工具 10 轮，服务端发起 19 次，累计工具时间 0.86 秒。开发者 edit × 1、evidence × 2、lookup × 6、write × 4。先知 evidence × 3、lookup × 2、read × 1。拒绝 无。
- 查询 8 次，同会话同查询重复 0 次，当轮记录零新增 4 次，按会话去重后零新增 4 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@15474、submit_candidate@35157、submit_candidate@41126、no_edit@59471、submit_candidate@63465。先知委托 1 次。构建扣费 3/8，剩余 token 0。设备锁等待 0.00 秒，持有 0.00 秒。
- 先知 `commission-593d49fd-b3b0-40d5-accb-7d72fcf64e73` 在累计 63,848、剩 5 次构建时因 repeated_failure 介入。2 次请求，共 16,152 token、231.1 秒。判定 generation_truncated，越界引用 0/0，交还原因 `commission_budget_exhausted`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.14 | op_kernel/kernel.cpp:71:36: error: half precision operation is not allowed in aicore function |
| 2 | 14.56 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 3 | 14.34 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |

原件位于 `integration/live/runs/abs7-GZTG65id/`。详细索引为同目录 `summary.json`。

## abs7-DMbs0VPD · level1/Abs · 1024 / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `2b171d3cbab5`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 failed，budget_exhausted。记录的原因 `No repair build available beyond the verification reserve`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.4 秒。首个请求输入 16089，生成 1075。56 次请求，峰值输入 94001，按角色扣费 developer × 32115、oracle × 17905。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 56。请求输出速度 62.1 token/s，解码 69.95 token/s，可独立归属的解码样本 39。首 token 中位数 0.8975 秒，排队中位数 0.01652 秒。报告思考量 33464，单次峰值 1023，携带思考历史 54 次，结束类型 stop × 8、tool_calls × 48。
- 工具 48 轮，服务端发起 72 次，累计工具时间 3.53 秒。开发者 edit × 10、evidence × 3、lookup × 7、read × 9、write × 7。先知 evidence × 4、lookup × 26。拒绝 Error: Path outside authorized scope × 4、Error: Unknown evidence file × 2。
- 查询 33 次，同会话同查询重复 0 次，当轮记录零新增 12 次，按会话去重后零新增 12 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@3142、submit_candidate@10939、submit_candidate@14014、submit_candidate@15701、no_edit@20839、submit_candidate@21261、submit_candidate@40897、submit_candidate@42058、submit_candidate@46835、no_edit@48239。先知委托 1 次。构建扣费 7/8，剩余 token 29980。设备锁等待 0.00 秒，持有 0.00 秒。
- 先知 `commission-10b76be2-74ca-4251-ad6f-7206b24ee8ff` 在累计 21,724、剩 4 次构建时因 repeated_failure 介入。17 次请求，共 17,905 token、314.6 秒。判定 narrowed，越界引用 0/3，交还原因 `investigation_returned`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.25 | op_kernel/kernel.cpp:89:24: error: static_cast from '__gm__ uint8_t *' (aka '__gm__ unsigned char *') to 'const __gm__ float *' is not allowed |
| 2 | 14.06 | op_kernel/kernel.cpp:35:11: error: no matching member function for call to 'SetGlobalBuffer' |
| 3 | 13.91 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 4 | 14.29 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 5 | 14.37 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 6 | 14.59 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 7 | 14.42 | impl/kernel_tquebind_impl.h:84:5: error: static assertion failed due to requirement '1 == 0': can not AllocTensor in place while tque's depth is non zero |

原件位于 `integration/live/runs/abs7-DMbs0VPD/`。详细索引为同目录 `summary.json`。

## abs7-S8vtvdP2 · level1/Abs · 1024 / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `2b171d3cbab5`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 failed，budget_exhausted。记录的原因 `No repair build available beyond the verification reserve`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.7 秒。首个请求输入 16089，生成 1051。43 次请求，峰值输入 70357，按角色扣费 developer × 22654、oracle × 22300。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 43。请求输出速度 67.61 token/s，解码 72.52 token/s，可独立归属的解码样本 35。首 token 中位数 0.875 秒，排队中位数 0.01531 秒。报告思考量 27393，单次峰值 1023，携带思考历史 41 次，结束类型 stop × 10、tool_calls × 33。
- 工具 33 轮，服务端发起 45 次，累计工具时间 1.97 秒。开发者 edit × 10、read × 3、write × 4。先知 evidence × 4、lookup × 18、read × 2。拒绝 Error: Path outside authorized scope × 3、Error: Unknown evidence file × 1。
- 查询 18 次，同会话同查询重复 0 次，当轮记录零新增 5 次，按会话去重后零新增 5 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@2699、no_new_evidence@9514、submit_candidate@13496、submit_candidate@15757、submit_candidate@17028、submit_candidate@18773、submit_candidate@20423、submit_candidate@44511。先知委托 1 次。构建扣费 7/8，剩余 token 35046。设备锁等待 0.00 秒，持有 0.00 秒。
- 先知 `commission-e59a11b9-80a7-47b3-a95b-b29f8a926b2f` 在累计 20,860、剩 2 次构建时因 alternating_failures 介入。18 次请求，共 22,300 token、351.4 秒。判定 narrowed，越界引用 0/6，交还原因 `investigation_returned`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.51 | op_kernel/kernel.cpp:53:14: error: no member named 'SetFlag' in 'AscendC::TPipe' |
| 2 | 14.28 | op_kernel/kernel.cpp:109:10: error: no matching member function for call to 'ReleaseEventID' |
| 3 | 14.72 | op_kernel/kernel.cpp:142:11: error: no matching function for call to 'MinU64' |
| 4 | 14.76 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 5 | 14.40 | op_kernel/kernel.cpp:46:23: error: no member named 'A' in 'AscendC::TPosition' |
| 6 | 14.17 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 7 | 14.39 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |

原件位于 `integration/live/runs/abs7-S8vtvdP2/`。详细索引为同目录 `summary.json`。

## abs7-P8mJVKNB · level1/Abs · null / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `2b171d3cbab5`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 failed，budget_exhausted。记录的原因 `Pi turn ended: length`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.9 秒。首个请求输入 16089，生成 19583。16 次请求，峰值输入 120594，按角色扣费 developer × 80000。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 16。请求输出速度 64.58 token/s，解码 67.38 token/s，可独立归属的解码样本 9。首 token 中位数 1.2385 秒，排队中位数 0.02076 秒。报告思考量 73875，单次峰值 19442，携带思考历史 15 次，结束类型 length × 1、stop × 4、tool_calls × 11。
- 工具 11 轮，服务端发起 17 次，累计工具时间 0.57 秒。开发者 edit × 4、evidence × 3、lookup × 5、write × 2。先知 无。拒绝 Error: Path outside authorized scope × 1、Error: Unknown evidence file × 2。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 4 次，按会话去重后零新增 4 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@19583、submit_candidate@40279、submit_candidate@42032、submit_candidate@47657、submit_candidate@72668。先知委托 0 次。构建扣费 4/8，剩余 token 0。设备锁等待 0.00 秒，持有 0.00 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.37 | op_kernel/kernel.cpp:48:27: error: no member named 'A' in 'AscendC::TPosition' |
| 2 | 14.35 | impl/kernel_tquebind_impl.h:278:5: error: static assertion failed due to requirement '1 == 0': can not DeQue tensor in place while tque's depth is non zero |
| 3 | 14.69 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 4 | 13.97 | op_kernel/kernel.cpp:79:41: error: use of undeclared identifier 'GetRepeatCnt' |

原件位于 `integration/live/runs/abs7-P8mJVKNB/`。详细索引为同目录 `summary.json`。

## abs7-QrBKMkjf · level1/Abs · null / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `2b171d3cbab5`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 failed，budget_exhausted。记录的原因 `No repair build available beyond the verification reserve`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 2 次，实际持卡 2 × 2，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.4 秒。首个请求输入 16089，生成 5855。20 次请求，峰值输入 125475，按角色扣费 developer × 66206。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 20。请求输出速度 66.31 token/s，解码 75.4 token/s，可独立归属的解码样本 12。首 token 中位数 1.431 秒，排队中位数 8e-05 秒。报告思考量 58471，单次峰值 16237，携带思考历史 19 次，结束类型 stop × 7、tool_calls × 13。
- 工具 13 轮，服务端发起 18 次，累计工具时间 0.74 秒。开发者 edit × 6、evidence × 2、lookup × 7、write × 3。先知 无。拒绝 无。
- 查询 7 次，同会话同查询重复 0 次，当轮记录零新增 6 次，按会话去重后零新增 6 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_new_evidence@14060、submit_candidate@32253、submit_candidate@32954、submit_candidate@35407、submit_candidate@36697、submit_candidate@64462、submit_candidate@65497、submit_candidate@66014。先知委托 0 次。构建扣费 7/8，剩余 token 13794。设备锁等待 0.00 秒，持有 23.46 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.36 | op_kernel/kernel.cpp:81:17: error: no matching function for call to 'AbsBlock' |
| 2 | 14.32 | op_kernel/kernel.cpp:20:32: error: no matching function for call to 'TileElems' |
| 3 | 14.31 | op_kernel/kernel.cpp:27:26: error: reinterpret_cast from 'const __gm__ uint8_t *' (aka 'const __gm__ unsigned char *') to '__gm__ float *' casts away qualifiers |
| 4 | 14.27 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 5 | 14.52 | op_kernel/kernel.cpp:57:42: error: non-constant-expression cannot be narrowed from type 'unsigned long' to 'uint32_t' (aka 'unsigned int') in initializer list [-Wc++11-narrowing] |
| 6 | 29.90 | op_host/host.cpp:25:21: error: ‘scalarTypeToString’ is not a member of ‘at’ |
| 7 | 30.76 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 12.25 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| diagnose | 11.18 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |

原件位于 `integration/live/runs/abs7-QrBKMkjf/`。详细索引为同目录 `summary.json`。

## abs7-ozgNNksx · level1/Abs · 1024 / 默认 / 80K

- 环境 cann83，工作流包 `3512b878a291fed59adb3e1becd9c9e05c750a78055c7dda2635e42eef7aa3f5`，代码差异 SHA-256 `91aadb6280db067cd51e2404647bbdb6035924a48d873b05dd8f4971c6e6f05a`。同条件分组 `2b171d3cbab5`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `a0fba371e8fd`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: probe time allocation exhausted`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 4 次，实际持卡 7 × 4，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.1 秒。首个请求输入 16089，生成 1050。40 次请求，峰值输入 116245，按角色扣费 developer × 46710。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 40。请求输出速度 63.19 token/s，解码 72.47 token/s，可独立归属的解码样本 23。首 token 中位数 0.9025 秒，排队中位数 0.00116 秒。报告思考量 18192，单次峰值 1023，携带思考历史 39 次，结束类型 stop × 7、tool_calls × 33。
- 工具 33 轮，服务端发起 36 次，累计工具时间 0.55 秒。开发者 edit × 11、evidence × 4、lookup × 5、read × 1、write × 11。先知 无。拒绝 Error: Path outside authorized scope × 1、Error: Unknown evidence file × 2、Error: edit requires exactly one match × 1。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 2 次，按会话去重后零新增 2 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@16033、submit_candidate@18180、submit_candidate@19420、no_new_evidence@20863、no_new_evidence@24182、submit_candidate@28520、no_new_evidence@28854、no_edit@31748、submit_candidate@36469、submit_candidate@41356、submit_candidate@45555。先知委托 0 次。构建扣费 7/8，剩余 token 33290。设备锁等待 0.00 秒，持有 163.87 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.78 | op_kernel/kernel.cpp:33:35: error: no member named 'min' in namespace 'std' |
| 2 | 14.02 | op_kernel/kernel.cpp:51:56: error: non-constant-expression cannot be narrowed from type 'uint32_t' (aka 'unsigned int') to 'uint8_t' (aka 'unsigned char') in initializer list [-Wc++11-narrowing] |
| 3 | 14.77 | impl/dav_c220/kernel_operator_vec_unary_impl.h:241:14: error: the 1st parameter maybe need a type '__ubuf__ half *' |
| 4 | 32.35 | completed |
| 5 | 14.72 | op_kernel/kernel.cpp:50:30: error: reinterpret_cast from 'const __gm__ uint8_t *' (aka 'const __gm__ unsigned char *') to '__gm__ float *' casts away qualifiers |
| 6 | 32.37 | completed |
| 7 | 31.47 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 21.20 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 candidate、Abs-007 candidate |
| fast | 11.39 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| diagnose | 11.19 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |

未生成完整观测的目录 `probes/fast-77e8fe80e9bc4e23aa89188124a44c09`。原始记录 1/3 行，Abs-001 INCORRECT_NUMERICAL。仅作故障定位，不计通过。

原件位于 `integration/live/runs/abs7-ozgNNksx/`。详细索引为同目录 `summary.json`。

## abs7-TXd9WPHp · level1/Abs · 6144 / 默认 / 160K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `1880aa141fcb`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: full time allocation exhausted`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 4 次，实际持卡 2 × 3，未取得设备 fast × 1。外部脚本退出码 1。
- Prepare 用时 31.6 秒。首个请求输入 16192，生成 6182。21 次请求，峰值输入 92636，按角色扣费 developer × 47224。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 21。请求输出速度 58.01 token/s，解码 68.93 token/s，可独立归属的解码样本 13。首 token 中位数 0.746 秒，排队中位数 0.01064 秒。报告思考量 35036，单次峰值 6143，携带思考历史 20 次，结束类型 stop × 6、tool_calls × 15。
- 工具 15 轮，服务端发起 18 次，累计工具时间 0.58 秒。开发者 edit × 5、lookup × 5、write × 8。先知 无。拒绝 无。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 4 次，按会话去重后零新增 4 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@15012、request_decision@16210、submit_candidate@32598、submit_candidate@36700、no_new_evidence@38031、submit_candidate@39645、submit_candidate@43968、submit_candidate@46901。先知委托 0 次。构建扣费 8/16，剩余 token 112776。设备锁等待 372.78 秒，持有 264.03 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.68 | op_kernel/kernel.cpp:56:53: error: unexpected type name 'uint64_t': expected expression |
| 2 | 30.04 | op_host/host.cpp:12:9: error: ‘aclrtDeviceProp’ was not declared in this scope |
| 3 | 30.10 | op_host/host.cpp:14:9: error: ‘aclrtDeviceProp’ was not declared in this scope; did you mean ‘aclrtGetDevicesTopo’? |
| 4 | 29.21 | op_host/host.cpp:22:64: error: ‘kInt16’ is not a member of ‘c10’; did you mean ‘kInt6’? |
| 5 | 29.95 | completed |
| 6 | 30.75 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 22.17 | 0/3 | RUNTIME_ERROR × 3 | Abs-006 candidate、Abs-007 candidate、Abs-001 candidate |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- full · 候选 `c85c9ae44515`，记录 `records/timeout-6c1b4849-1ffd-4053-872f-024b3397818d.json`。
- fast · 候选 `c85c9ae44515`，记录 `records/timeout-a4ca6074-f436-49d1-98e7-ccd802b6deae.json`。
- full · 候选 `c85c9ae44515`，记录 `records/timeout-ec86d8c5-e277-4aa1-9255-e9820243c949.json`。

未生成完整观测的目录 `evaluations/iteration-full-3b63674798384c44b9d1d56118ad18f4/eval-1929a38621644dbe8cef8f5b3ba38369`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-3b63674798384c44b9d1d56118ad18f4/eval-c045e4102b6543469cb6caacc3a93390`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/runs/abs7-TXd9WPHp/`。详细索引为同目录 `summary.json`。

## abs7-rWmxzrnp · level1/Abs · null / 默认 / 160K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `1880aa141fcb`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 failed，generation_truncated。记录的原因 `The model hit an output limit. Retry with smaller edits or a larger generation allowance.`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.4 秒。首个请求输入 16192，生成 19328。4 次请求，峰值输入 52464，按角色扣费 developer × 65535。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 4。请求输出速度 59.56 token/s，解码 76.42 token/s，可独立归属的解码样本 1。首 token 中位数 2.1235 秒，排队中位数 8e-05 秒。报告思考量 62974，单次峰值 32767，携带思考历史 3 次，结束类型 length × 1、tool_calls × 3。
- 工具 3 轮，服务端发起 7 次，累计工具时间 0.57 秒。开发者 evidence × 1、lookup × 5、write × 1。先知 无。拒绝 无。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 3 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 无。先知委托 0 次。构建扣费 0/16，剩余 token 94465。设备锁等待 0.00 秒，持有 0.00 秒。

原件位于 `integration/live/runs/abs7-rWmxzrnp/`。详细索引为同目录 `summary.json`。

## abs7-Tlh7L7ix · level1/Abs · 1024 / 默认 / 160K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `1880aa141fcb`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: probe time allocation exhausted`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 4 次，实际持卡 2 × 2，未取得设备 diagnose × 1、fast × 1。外部脚本退出码 1。
- Prepare 用时 31.0 秒。首个请求输入 16192，生成 1083。32 次请求，峰值输入 81058，按角色扣费 developer × 35494。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 32。请求输出速度 58.13 token/s，解码 62.75 token/s，可独立归属的解码样本 19。首 token 中位数 0.7175 秒，排队中位数 0.01517 秒。报告思考量 20365，单次峰值 1023，携带思考历史 31 次，结束类型 stop × 5、tool_calls × 27。
- 工具 27 轮，服务端发起 28 次，累计工具时间 1.08 秒。开发者 edit × 6、evidence × 1、lookup × 10、read × 3、write × 8。先知 无。拒绝 无。
- 查询 10 次，同会话同查询重复 0 次，当轮记录零新增 6 次，按会话去重后零新增 6 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@19227、no_edit@23278、submit_candidate@26057、submit_candidate@27494、submit_candidate@29183、submit_candidate@34927。先知委托 0 次。构建扣费 6/16，剩余 token 124506。设备锁等待 297.92 秒，持有 87.27 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.46 | op_kernel/kernel.cpp:52:10: error: use of undeclared identifier 'QuePos' |
| 2 | 14.72 | op_kernel/kernel.cpp:74:9: error: no matching member function for call to 'SetGlobalBuffer' |
| 3 | 14.54 | op_kernel/kernel.cpp:74:25: error: reinterpret_cast from 'const __gm__ uint8_t *' (aka 'const __gm__ unsigned char *') to '__gm__ float *' casts away qualifiers |
| 4 | 31.99 | completed |
| 5 | 33.89 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 15.19 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness |
| full | 71.80 | 0/7 | INCORRECT_NUMERICAL × 7 | Abs-001 correctness、Abs-002 correctness、Abs-003 correctness、Abs-004 correctness、Abs-005 correctness、Abs-006 correctness、Abs-007 correctness |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `eee6e4f9bab0`，记录 `records/timeout-56e298cf-98ed-407e-ae2e-11782629f3f7.json`。

原件位于 `integration/live/runs/abs7-Tlh7L7ix/`。详细索引为同目录 `summary.json`。

## abs7-ReXyHeve · level1/Abs · 6144 / 0.65 / 160K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `1880aa141fcb`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: full time allocation exhausted`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 9 次，实际持卡 7 × 6，未取得设备 fast × 1、full × 2。外部脚本退出码 1。
- Prepare 用时 30.8 秒。首个请求输入 16190，生成 6305。51 次请求，峰值输入 192331，按角色扣费 developer × 121463。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 51。请求输出速度 65.24 token/s，解码 74.29 token/s，可独立归属的解码样本 37。首 token 中位数 0.863 秒，排队中位数 0.00783 秒。报告思考量 89282，单次峰值 6143，携带思考历史 50 次，结束类型 stop × 8、tool_calls × 43。
- 工具 43 轮，服务端发起 47 次，累计工具时间 0.81 秒。开发者 edit × 18、evidence × 3、lookup × 7、read × 9、write × 8。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1、Error: Unknown evidence file. Omit file to read the record. Use an exact artifact key or a supplied card source_path. × 1。
- 查询 7 次，同会话同查询重复 0 次，当轮记录零新增 4 次，按会话去重后零新增 4 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@19720、submit_candidate@36254、no_new_evidence@49460、submit_candidate@58592、submit_candidate@69239、submit_candidate@78630、submit_candidate@96229、no_edit@99907。先知委托 0 次。构建扣费 9/16，剩余 token 38537。设备锁等待 837.58 秒，持有 128.71 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 32.01 | completed |
| 2 | 32.17 | completed |
| 3 | 31.44 | completed |
| 4 | 14.73 | op_kernel/kernel.cpp:69:49: error: non-constant-expression cannot be narrowed from type 'unsigned long' to 'uint32_t' (aka 'unsigned int') in initializer list [-Wc++11-narrowing] |
| 5 | 32.47 | completed |
| 6 | 31.60 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 16.27 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness |
| full | 69.20 | 0/7 | INCORRECT_NUMERICAL × 7 | Abs-001 correctness、Abs-002 correctness、Abs-003 correctness、Abs-004 correctness、Abs-005 correctness、Abs-006 correctness、Abs-007 correctness |
| diagnose | 9.66 | 0/1 | INCORRECT_NUMERICAL × 1 | Abs-001 correctness |
| fast | 16.06 | 0/7 | INCORRECT_NUMERICAL × 7 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness、Abs-002 correctness、Abs-003 correctness、Abs-004 correctness、Abs-005 correctness |
| fast | 15.11 | 0/7 | INCORRECT_NUMERICAL × 7 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness、Abs-002 correctness、Abs-003 correctness、Abs-004 correctness、Abs-005 correctness |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `f1ce92e1418a`，记录 `records/timeout-403121a0-5cf4-40a7-ab68-20cd003aa849.json`。
- fast · 候选 `0397eb224900`，记录 `records/timeout-62b789eb-10dc-4223-8d0b-19727b2eee07.json`。
- full · 候选 `0397eb224900`，记录 `records/timeout-ea8b9b0f-6a37-4ade-8b35-fc549a3e9a16.json`。
- full · 候选 `0397eb224900`，记录 `records/timeout-ed9aaf7b-9207-4f4e-9d42-7fd3161ea3e7.json`。

未生成完整观测的目录 `probes/fast-e79ff19be6354ce995f3d7e764342203`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/runs/abs7-ReXyHeve/`。详细索引为同目录 `summary.json`。

## abs7-2URB5exf · level1/Abs · 6144 / 0.65 / 160K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `1880aa141fcb`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: full time allocation exhausted`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 3 次，实际持卡 2 × 3，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.7 秒。首个请求输入 16194，生成 6236。13 次请求，峰值输入 75181，按角色扣费 developer × 40883。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 13。请求输出速度 62.53 token/s，解码 86.5 token/s，可独立归属的解码样本 4。首 token 中位数 1.515 秒，排队中位数 0.02011 秒。报告思考量 33269，单次峰值 6143，携带思考历史 12 次，结束类型 stop × 3、tool_calls × 10。
- 工具 10 轮，服务端发起 15 次，累计工具时间 0.33 秒。开发者 edit × 5、evidence × 1、lookup × 3、read × 2、write × 3。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1。
- 查询 3 次，同会话同查询重复 0 次，当轮记录零新增 2 次，按会话去重后零新增 2 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_new_evidence@26635、submit_candidate@35481、submit_candidate@40006、submit_candidate@40631。先知委托 0 次。构建扣费 5/16，剩余 token 119117。设备锁等待 179.43 秒，持有 420.65 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.75 | op_kernel/kernel.cpp:139:23: error: no member named 'A' in 'AscendC::TPosition' |
| 2 | 31.15 | op_host/host.cpp:33:30: error: ‘empty_like’ is not a member of ‘torch’ |
| 3 | 31.49 | completed |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `a4aaf2859b7a`，记录 `records/timeout-13a885c5-69cf-4807-aa1e-8374cb624cc3.json`。
- full · 候选 `a4aaf2859b7a`，记录 `records/timeout-7c06617d-4c23-4699-ba32-07573684012f.json`。
- full · 候选 `a4aaf2859b7a`，记录 `records/timeout-b141a752-980a-4c18-8a59-cc8bbbc4b708.json`。

未生成完整观测的目录 `probes/fast-dc2f56cf54654a93a022040d4245b779`。原始记录 1/3 行，Abs-001 INCORRECT_NUMERICAL。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-45e4c8ec43fc40269e84a219c81ca099/eval-0ad25352574d4148b3347f3da46468e2`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-45e4c8ec43fc40269e84a219c81ca099/eval-8a5e2616ae144c4983abd1c095e2570a`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/runs/abs7-2URB5exf/`。详细索引为同目录 `summary.json`。

## abs7-rPM9cxGg · level1/Abs · 1024 / 默认 / 160K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `1880aa141fcb`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: full time allocation exhausted`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 3 次，实际持卡 7 × 3，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.0 秒。首个请求输入 16192，生成 1107。26 次请求，峰值输入 60292，按角色扣费 developer × 28066。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 26。请求输出速度 63.11 token/s，解码 68.55 token/s，可独立归属的解码样本 18。首 token 中位数 0.6665 秒，排队中位数 0.02053 秒。报告思考量 15734，单次峰值 1023，携带思考历史 25 次，结束类型 stop × 2、tool_calls × 24。
- 工具 24 轮，服务端发起 29 次，累计工具时间 0.55 秒。开发者 edit × 10、evidence × 1、lookup × 5、read × 5、write × 5。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 2、Validation failed for tool "edit":   - oldText: missing   - content: unknown field × 1。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 4 次，按会话去重后零新增 4 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@3185、submit_candidate@7108、no_new_evidence@15291、no_new_evidence@26213、submit_candidate@27793。先知委托 0 次。构建扣费 4/16，剩余 token 131934。设备锁等待 103.28 秒，持有 496.79 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.15 | op_kernel/kernel.cpp:141:31: error: static_cast from '__gm__ uint8_t *' (aka '__gm__ unsigned char *') to '__gm__ float *' is not allowed |
| 2 | 31.60 | completed |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `94e7abe6098b`，记录 `records/timeout-5e49c3af-e83c-4851-ab71-14d8a09eb76d.json`。
- full · 候选 `94e7abe6098b`，记录 `records/timeout-a0ab1e8f-1eeb-4180-aa4e-61527f66cfcd.json`。
- full · 候选 `94e7abe6098b`，记录 `records/timeout-d03bbfc8-b388-416b-af30-b31d0da7a685.json`。

未生成完整观测的目录 `probes/fast-0500818147014496a7923f216f99128d`。原始记录 0/3 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-7f1181b6b50a44cfb9c29d977382751e/eval-19b3a66884824536b592ee5969139e29`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-7f1181b6b50a44cfb9c29d977382751e/eval-42b013e38cad4036addaca77545c883b`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/runs/abs7-rPM9cxGg/`。详细索引为同目录 `summary.json`。

## abs7-SagnhWW8 · level1/Abs · null / 默认 / 160K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `1880aa141fcb`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: full time allocation exhausted`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 3 次，实际持卡 2 × 3，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.9 秒。首个请求输入 16190，生成 14839。7 次请求，峰值输入 67884，按角色扣费 developer × 45599。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 7。请求输出速度 62.6 token/s，解码 83.61 token/s，可独立归属的解码样本 2。首 token 中位数 1.798 秒，排队中位数 0.0095 秒。报告思考量 37283，单次峰值 14908，携带思考历史 6 次，结束类型 stop × 2、tool_calls × 5。
- 工具 5 轮，服务端发起 9 次，累计工具时间 0.43 秒。开发者 lookup × 4、write × 5。先知 无。拒绝 无。
- 查询 4 次，同会话同查询重复 0 次，当轮记录零新增 3 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@33137、request_decision@33665、submit_candidate@45032。先知委托 0 次。构建扣费 4/16，剩余 token 114401。设备锁等待 471.96 秒，持有 128.21 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.72 | op_kernel/kernel.cpp:16:60: error: use of undeclared identifier 'VECIN' |
| 2 | 31.37 | completed |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- full · 候选 `dfed5cad881d`，记录 `records/timeout-0b37f5de-28ef-4da7-a578-92c7fee66c40.json`。
- fast · 候选 `dfed5cad881d`，记录 `records/timeout-8a89ca2f-c206-4370-ab74-cdf80f1c182d.json`。
- full · 候选 `dfed5cad881d`，记录 `records/timeout-d5758e22-40bd-47f1-a14c-334cb5a00a6b.json`。

未生成完整观测的目录 `probes/fast-c24b779bbc4f421d81493156a7b54504`。原始记录 1/3 行，Abs-001 PASSED。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-ac973c45970a404d89bab7120c4498c3/eval-58f4aafe5e86426983486c72ff128cc1`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-ac973c45970a404d89bab7120c4498c3/eval-65b212fc77c04ffca47699d8dfb0b51f`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/runs/abs7-SagnhWW8/`。详细索引为同目录 `summary.json`。

## abs7-NBXm2AUT · level1/Abs · 6144 / 默认 / 160K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `1880aa141fcb`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 complete，verified_twice。记录的原因 `无`。已发布 True，交付复核 True。
- 评测配置 7，申请租约 3 次，实际持卡 7 × 2，未取得设备 fast × 1。外部脚本退出码 2。
- Prepare 用时 30.9 秒。首个请求输入 16190，生成 6227。25 次请求，峰值输入 93254，按角色扣费 developer × 40721。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 25。请求输出速度 58.26 token/s，解码 71.56 token/s，可独立归属的解码样本 13。首 token 中位数 0.908 秒，排队中位数 0.0251 秒。报告思考量 30598，单次峰值 6143，携带思考历史 24 次，结束类型 stop × 6、tool_calls × 19。
- 工具 19 轮，服务端发起 33 次，累计工具时间 0.69 秒。开发者 edit × 16、evidence × 1、lookup × 6、read × 5、write × 4。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1。
- 查询 6 次，同会话同查询重复 0 次，当轮记录零新增 3 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@19755、submit_candidate@31667、submit_candidate@35571、submit_candidate@37636、submit_candidate@39594、submit_candidate@40002、submit_candidate@40458。先知委托 0 次。构建扣费 8/16，剩余 token 119279。设备锁等待 252.22 秒，持有 201.71 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.67 | op_kernel/kernel.cpp:176:23: error: no member named 'MTE2' in 'AscendC::TPosition' |
| 2 | 14.52 | op_kernel/kernel.cpp:195:11: error: reference to [host] function 'Init' in __global__ [aicore] function |
| 3 | 14.29 | op_kernel/kernel.cpp:111:14: error: no matching member function for call to 'ReleaseEventID' |
| 4 | 30.35 | op_host/host.cpp:17:1: error: ‘uint32’ does not name a type; did you mean ‘rintf32’? |
| 5 | 31.38 | op_host/host.cpp:27:63: error: ‘scalarTypeToString’ is not a member of ‘at’ |
| 6 | 30.55 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| full | 100.30 | 7/7 | PASSED × 7 | 无 |
| verify | 100.50 | 7/7 | PASSED × 7 | 无 |

外部启动脚本在 Pi 结束后发生读取错误，原始退出码保留。已单独运行同一个独立核验程序。详见 `launcher-error.txt` 和 `verification.json`。

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `60593740dfda`，记录 `records/timeout-82753d29-6fb9-44c3-a0e7-8db06f4198a7.json`。

原件位于 `integration/live/runs/abs7-NBXm2AUT/`。详细索引为同目录 `summary.json`。

## trial-AImKI994 · level1/Abs · 6144 / 默认 / 80K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `b1437759fc5a`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: controlled_token_budget_exhausted`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 1 次，实际持卡 7 × 1，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.6 秒。首个请求输入 16199，生成 6212。28 次请求，峰值输入 86411，按角色扣费 developer × 52987、oracle × 27013。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 28。请求输出速度 64.45 token/s，解码 69.47 token/s，可独立归属的解码样本 20。首 token 中位数 1.1535 秒，排队中位数 0.01812 秒。报告思考量 64194，单次峰值 6143，携带思考历史 26 次，结束类型 length × 1、stop × 5、tool_calls × 22。
- 工具 23 轮，服务端发起 35 次，累计工具时间 1.23 秒。开发者 edit × 2、evidence × 3、lookup × 5、read × 1、write × 7。先知 evidence × 5、lookup × 6、read × 4。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1、Tool call "write" was not executed: the response hit the output token limit, so its arguments may be truncated. Re-issue the tool call with complete arguments. × 1。
- 查询 11 次，同会话同查询重复 0 次，当轮记录零新增 3 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@12782、submit_candidate@22421、submit_candidate@27741、submit_candidate@35293、no_new_evidence@41869。先知委托 1 次。构建扣费 2/8，剩余 token 0。设备锁等待 72.55 秒，持有 24.33 秒。
- 先知 `commission-a17975ad-d077-4fc3-ac48-d88b2853002b` 在累计 44,248、剩 6 次构建时因 consult 介入。8 次请求，共 27,013 token、393.0 秒。判定 answered，越界引用 0/9，交还原因 `investigation_returned`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 30.79 | op_host/host.cpp:17:13: error: ‘aclrtDeviceProp’ was not declared in this scope |
| 2 | 32.24 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 24.32 | 2/3 | INCORRECT_NUMERICAL × 1、PASSED × 2 | Abs-006 correctness |

原件位于 `integration/live/batches/subset-vJfDvVKC/results/level1/Abs/trial-AImKI994/`。详细索引为同目录 `summary.json`。

## abs7-FbygS2Xm · level1/Abs · 6144 / 默认 / 80K

- 环境 cann83，工作流包 `0b3d260f52d57ea6f20703b28b53dbd222df8467dc65d39878ac96610ec3b3b0`，代码差异 SHA-256 `9fc43fe25b174ac873a4241d3a6801d96d8ed4a1d61da95abe57b3594b477b07`。同条件分组 `f29fc49abe54`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 55，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `1348c39bef1f`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: full time allocation exhausted`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 4 次，实际持卡 2 × 4，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.9 秒。首个请求输入 16548，生成 3006。16 次请求，峰值输入 99595，按角色扣费 developer × 57365。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 16。请求输出速度 56.68 token/s，解码 62.38 token/s，可独立归属的解码样本 6。首 token 中位数 2.4935 秒，排队中位数 0.00663 秒。报告思考量 46266，单次峰值 6143，携带思考历史 15 次，结束类型 stop × 5、tool_calls × 11。
- 工具 11 轮，服务端发起 20 次，累计工具时间 0.58 秒。开发者 edit × 7、lookup × 5、write × 6。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 2。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 2 次，按会话去重后零新增 2 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@17430、submit_candidate@32533、submit_candidate@41728、submit_candidate@48915、submit_candidate@56533。先知委托 0 次。构建扣费 7/8，剩余 token 22635。设备锁等待 42.44 秒，持有 623.79 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.19 | op_kernel/kernel.cpp:70:43: error: use 'template' keyword to treat 'ReinterpretCast' as a dependent template name |
| 2 | 20.45 | op_kernel/kernel.cpp:99:21: error: explicit instantiation cannot be 'inline' |
| 3 | 22.78 | host_stub.cpp:151:34: error: ‘half’ was not declared in this scope |
| 4 | 31.91 | completed |
| 5 | 32.52 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 23.66 | 2/3 | INCORRECT_NUMERICAL × 1、PASSED × 2 | Abs-006 correctness |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- full · 候选 `77fb896a7bd8`，记录 `records/timeout-0e415c4b-44b4-4170-a60c-de3678e54edc.json`。
- full · 候选 `77fb896a7bd8`，记录 `records/timeout-a249160e-2b9d-4bb5-9998-c5947e0997bc.json`。
- fast · 候选 `77fb896a7bd8`，记录 `records/timeout-cc7c4972-0904-4db6-a85c-9e54806ac1f3.json`。

未生成完整观测的目录 `probes/fast-3829cf8b3539418dae9fa68dd36357b8`。原始记录 0/3 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-64b39990131c4a2f803084d610229fb3/eval-426bef3f272d4fefa27607f8c95e2cc8`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-64b39990131c4a2f803084d610229fb3/eval-d118d13efab84aa0af9d3aca6989784d`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/runs/abs7-FbygS2Xm/`。详细索引为同目录 `summary.json`。

## abs7-HpAVWy55 · level1/Abs · 6144 / 默认 / 80K

- 环境 cann83，工作流包 `0b3d260f52d57ea6f20703b28b53dbd222df8467dc65d39878ac96610ec3b3b0`，代码差异 SHA-256 `9fc43fe25b174ac873a4241d3a6801d96d8ed4a1d61da95abe57b3594b477b07`。同条件分组 `f29fc49abe54`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 55，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `1348c39bef1f`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: controlled_token_budget_exhausted`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 5 次，实际持卡 7 × 5，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.2 秒。首个请求输入 16548，生成 6225。29 次请求，峰值输入 84064，按角色扣费 developer × 44439、oracle × 35561。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 29。请求输出速度 62.0 token/s，解码 69.22 token/s，可独立归属的解码样本 18。首 token 中位数 1.436 秒，排队中位数 0.01263 秒。报告思考量 68779，单次峰值 6143，携带思考历史 27 次，结束类型 length × 1、stop × 5、tool_calls × 23。
- 工具 23 轮，服务端发起 35 次，累计工具时间 80.01 秒。开发者 edit × 5、evidence × 2、lookup × 5、read × 1、write × 5。先知 evidence × 5、lookup × 6、oracle_probe × 1、read × 4。拒绝 Error: Path outside authorized scope. Read workspace sources or public task files only. Use lookup for SDK interfaces. × 1。
- 查询 11 次，同会话同查询重复 0 次，当轮记录零新增 6 次，按会话去重后零新增 6 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@11319、submit_candidate@20009、submit_candidate@21841、submit_candidate@32490、submit_candidate@38961、submit_candidate@44002。先知委托 1 次。构建扣费 5/8，剩余 token 0。设备锁等待 103.91 秒，持有 63.29 秒。
- 先知 `commission-241886d7-ea02-42ef-b247-c21afe528379` 在累计 44,439、剩 3 次构建时因 repeated_failure 介入。9 次请求，共 35,561 token、630.2 秒。判定 generation_truncated，越界引用 0/0，交还原因 `commission_budget_exhausted`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 13.99 | op_kernel/kernel.cpp:26:10: error: use of undeclared identifier 'QuePos' |
| 2 | 15.34 | op_kernel/kernel.cpp:45:26: error: reinterpret_cast from 'const __gm__ uint8_t *' (aka 'const __gm__ unsigned char *') to '__gm__ float *' casts away qualifiers |
| 3 | 14.14 | op_kernel/kernel.cpp:69:21: error: use of undeclared identifier 'PIPE_MTE2_V'; did you mean 'PIPE_MTE2'? |
| 4 | 30.98 | completed |
| 5 | 30.94 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 12.24 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| diagnose | 11.13 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |
| fast | 12.33 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| diagnose | 13.34 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |
| oracle_probe | 14.19 | 0/2 | RUNTIME_ERROR × 2 | Abs-007 candidate、Abs-002 reference |

原件位于 `integration/live/runs/abs7-HpAVWy55/`。详细索引为同目录 `summary.json`。

## trial-AaCpZPWY · level1/Abs · 6144 / 默认 / 80K

- 环境 cann83，工作流包 `6bc39e6e45adf18683d80782b6d1a87abe7ce30500a8617c527666a398e0fe64`，代码差异 SHA-256 `1faddcc3ad2f819a0ce322cb9c7d3af3f4ca0983b23c15b914ad58922b1f17af`。同条件分组 `b1437759fc5a`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 52，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `532ba8a720e2`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: full time allocation exhausted`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 3 次，实际持卡 7 × 3，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 29.8 秒。首个请求输入 16201，生成 6251。14 次请求，峰值输入 90498，按角色扣费 developer × 40994。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 14。请求输出速度 64.17 token/s，解码 68.64 token/s，可独立归属的解码样本 10。首 token 中位数 1.997 秒，排队中位数 0.0182 秒。报告思考量 33348，单次峰值 6143，携带思考历史 13 次，结束类型 stop × 4、tool_calls × 10。
- 工具 10 轮，服务端发起 16 次，累计工具时间 0.35 秒。开发者 edit × 3、evidence × 3、lookup × 3、read × 3、write × 3。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1。
- 查询 3 次，同会话同查询重复 0 次，当轮记录零新增 2 次，按会话去重后零新增 2 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@18780、submit_candidate@28383、submit_candidate@31077、submit_candidate@39698、submit_candidate@40668。先知委托 0 次。构建扣费 6/8，剩余 token 39006。设备锁等待 28.04 秒，持有 572.04 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.14 | op_kernel/kernel.cpp:107:18: error: no matching member function for call to 'ReleaseEventID' |
| 2 | 14.48 | fatal error: error in backend: Cannot select: 0x55de1e582668: bf16 = fneg 0x55de1dcc87d0 |
| 3 | 30.47 | op_host/host.cpp:26:30: error: ‘empty_like’ is not a member of ‘torch’ |
| 4 | 30.77 | completed |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- full · 候选 `01ec4d717e6c`，记录 `records/timeout-41fa39dc-e7cc-4a3f-8d50-3dfa2c59f3a3.json`。
- full · 候选 `01ec4d717e6c`，记录 `records/timeout-b5986336-f6ea-4aca-ac18-c89085f93c50.json`。
- fast · 候选 `01ec4d717e6c`，记录 `records/timeout-ee938ca2-d7ec-4328-aa1f-364d8901684b.json`。

未生成完整观测的目录 `probes/fast-0cbc59c4069948e9960e5f2c2eab5d4f`。原始记录 0/3 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-80aabf51e9854d2185a1c469655b3c55/eval-479eef8a9d56499a8dff61e7080e598c`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-80aabf51e9854d2185a1c469655b3c55/eval-73649e2c9410440ea481b9e8766551c3`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/batches/subset-vJfDvVKC/results/level1/Abs/trial-AaCpZPWY/`。详细索引为同目录 `summary.json`。

## trial-XjzBI51z · level1/Add · 6144 / 默认 / 80K

- 环境 cann83，工作流包 `0b3d260f52d57ea6f20703b28b53dbd222df8467dc65d39878ac96610ec3b3b0`，代码差异 SHA-256 `9fc43fe25b174ac873a4241d3a6801d96d8ed4a1d61da95abe57b3594b477b07`。同条件分组 `505426bee018`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 55，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `028115085165`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: controlled_token_budget_exhausted`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 2 次，实际持卡 2 × 2，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.2 秒。首个请求输入 17411，生成 6234。23 次请求，峰值输入 121460，按角色扣费 developer × 76006、oracle × 3994。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 23。请求输出速度 59.84 token/s，解码 71.86 token/s，可独立归属的解码样本 7。首 token 中位数 0.981 秒，排队中位数 0.00319 秒。报告思考量 59130，单次峰值 6143，携带思考历史 21 次，结束类型 length × 1、stop × 3、tool_calls × 19。
- 工具 19 轮，服务端发起 23 次，累计工具时间 1.31 秒。开发者 edit × 4、lookup × 11、write × 7。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1。
- 查询 11 次，同会话同查询重复 0 次，当轮记录零新增 3 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@13043、submit_candidate@51863、submit_candidate@56215、submit_candidate@72033。先知委托 1 次。构建扣费 3/8，剩余 token 0。设备锁等待 16.64 秒，持有 82.27 秒。
- 先知 `commission-c1ecf12b-f658-4947-8454-0532a1bc6073` 在累计 76,006、剩 5 次构建时因 repeated_failure 介入。1 次请求，共 3,994 token、61.0 秒。判定 generation_truncated，越界引用 0/0，交还原因 `commission_budget_exhausted`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 30.84 | op_host/host.cpp:18:22: error: ‘const class at::Tensor’ has no member named ‘is_npu’; did you mean ‘is_cpu’? |
| 2 | 33.55 | completed |
| 3 | 32.78 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 39.81 | 0/5 | INCORRECT_NUMERICAL × 5 | Add-001 correctness、Add-002 correctness、Add-004 correctness、Add-005 correctness、Add-006 correctness |
| fast | 42.44 | 0/5 | INCORRECT_NUMERICAL × 5 | Add-001 correctness、Add-002 correctness、Add-004 correctness、Add-005 correctness、Add-006 correctness |

原件位于 `integration/live/batches/subset-H1F1ZLzg/results/level1/Add/trial-XjzBI51z/`。详细索引为同目录 `summary.json`。

## trial-hynGBdm8 · level1/Sum · 6144 / 默认 / 80K

- 环境 cann83，工作流包 `0b3d260f52d57ea6f20703b28b53dbd222df8467dc65d39878ac96610ec3b3b0`，代码差异 SHA-256 `9fc43fe25b174ac873a4241d3a6801d96d8ed4a1d61da95abe57b3594b477b07`。同条件分组 `9d2f7908d966`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 57，技术卡片段 10，声明行未找到符号 0。研究资料 SHA-256 前缀 `2a6d72c15445`。
- 结束状态 failed，budget_exhausted。记录的原因 `Pi turn ended: length`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.2 秒。首个请求输入 17812，生成 6212。27 次请求，峰值输入 118206，按角色扣费 developer × 80000。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 27。请求输出速度 62.69 token/s，解码 68.21 token/s，可独立归属的解码样本 14。首 token 中位数 0.652 秒，排队中位数 8e-05 秒。报告思考量 56997，单次峰值 6143，携带思考历史 26 次，结束类型 length × 1、stop × 2、tool_calls × 24。
- 工具 24 轮，服务端发起 32 次，累计工具时间 0.56 秒。开发者 edit × 10、lookup × 5、read × 8、write × 8。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 1 次，按会话去重后零新增 1 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@34890。先知委托 0 次。构建扣费 1/8，剩余 token 0。设备锁等待 0.00 秒，持有 0.00 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.34 | op_kernel/kernel.cpp:69:43: error: no matching function for call to 'min' |

原件位于 `integration/live/batches/subset-sRKh2NM4/results/level1/Sum/trial-hynGBdm8/`。详细索引为同目录 `summary.json`。

## trial-EMBEPAPs · level3/BatchMatmul · 6144 / 默认 / 80K

- 环境 cann83，工作流包 `0b3d260f52d57ea6f20703b28b53dbd222df8467dc65d39878ac96610ec3b3b0`，代码差异 SHA-256 `9fc43fe25b174ac873a4241d3a6801d96d8ed4a1d61da95abe57b3594b477b07`。同条件分组 `ba9e76519ffb`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 63，技术卡片段 12，声明行未找到符号 0。研究资料 SHA-256 前缀 `07e46f802c32`。
- 结束状态 failed，generation_truncated。记录的原因 `The model hit an output limit. Retry with smaller edits or a larger generation allowance.`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.3 秒。首个请求输入 19945，生成 6253。6 次请求，峰值输入 39864，按角色扣费 developer × 46183。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 6。请求输出速度 56.71 token/s，解码 62.34 token/s，可独立归属的解码样本 2。首 token 中位数 1.1735 秒，排队中位数 0.02403 秒。报告思考量 18956，单次峰值 6143，携带思考历史 5 次，结束类型 length × 1、tool_calls × 5。
- 工具 5 轮，服务端发起 12 次，累计工具时间 0.89 秒。开发者 lookup × 8、read × 4。先知 无。拒绝 无。
- 查询 8 次，同会话同查询重复 0 次，当轮记录零新增 5 次，按会话去重后零新增 5 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@7145、no_new_evidence@13415。先知委托 0 次。构建扣费 0/8，剩余 token 33817。设备锁等待 0.00 秒，持有 0.00 秒。

原件位于 `integration/live/batches/subset-gCnow5d2/results/level3/BatchMatmul/trial-EMBEPAPs/`。详细索引为同目录 `summary.json`。

## trial-FjSo6UA6 · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `bd77689ca91c729e175463e4eb270f5ae4e19d7cb6a746e13ed67028b22f9438`，代码差异 SHA-256 `c2976ca56831390fe6d182f31b5910429f04f10104424ed6b9976111c0bb41a2`。同条件分组 `3d6fa550b958`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 55，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `1348c39bef1f`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: wall time or verification reserve`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 4 次，实际持卡 2 × 4，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.3 秒。首个请求输入 16567，生成 6213。40 次请求，峰值输入 172025，按角色扣费 developer × 100437。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 40。请求输出速度 51.82 token/s，解码 67.87 token/s，可独立归属的解码样本 19。首 token 中位数 0.8845 秒，排队中位数 0.01501 秒。报告思考量 63686，单次峰值 6143，携带思考历史 39 次，结束类型 stop × 10、tool_calls × 30。
- 工具 30 轮，服务端发起 36 次，累计工具时间 103.04 秒。开发者 edit × 10、evidence × 1、lookup × 4、read × 6、replay × 1、write × 10。先知 无。拒绝 Submit by replying with the final JSON object {"action":"submit","summary":"...","branches":[]}. Do not call a tool. × 4。
- 查询 4 次，同会话同查询重复 0 次，当轮记录零新增 3 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@17983、no_new_evidence@19942、submit_candidate@25507、submit_candidate@31285、submit_candidate@44646、submit_candidate@45944、submit_candidate@55115、submit_candidate@61652、submit_candidate@82217、submit_candidate@85558、submit_candidate@99635。先知委托 0 次。构建扣费 9/12，剩余 token 19563。设备锁等待 480.69 秒，持有 52.04 秒。
- 调用未注册的 submit 工具被拒后，#28 到 candidate_frozen 为 2 次请求 / 877 token、#31 到 candidate_frozen 为 1 次请求 / 419 token、#41 到 candidate_frozen 为 1 次请求 / 318 token、#104 到 candidate_frozen 为 1 次请求 / 361 token。区间用量可能包含其他开发操作。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.06 | op_kernel/kernel.cpp:11:20: error: expected unqualified-id |
| 2 | 14.65 | op_kernel/kernel.cpp:21:37: error: no matching member function for call to 'Get' |
| 3 | 14.87 | op_kernel/kernel.cpp:118:39: error: static_cast from '__gm__ uint8_t *' (aka '__gm__ unsigned char *') to '__gm__ float *' is not allowed |
| 4 | 14.47 | op_kernel/kernel.cpp:29:23: error: no member named 'M3' in 'AscendC::TPosition' |
| 5 | 14.76 | fatal error: error in backend: Cannot select: 0x5618cadda440: bf16 = fneg 0x5618cadd9f60 |
| 6 | 13.94 | op_kernel/kernel.cpp:65:33: error: no matching constructor for initialization of 'GlobalTensor<float>' |
| 7 | 31.69 | completed |
| 8 | 14.84 | op_kernel/kernel.cpp:174:1: error: extraneous closing brace ('}') |
| 9 | 31.47 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 16.35 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness |
| replay | 10.95 | 0/1 | INCORRECT_NUMERICAL × 1 | Abs-001 correctness |
| fast | 12.50 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| diagnose | 12.19 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |

原件位于 `integration/live/batches/subset-OmJSw9Zi/results/level1/Abs/trial-FjSo6UA6/`。详细索引为同目录 `summary.json`。

## trial-gFHNEotF · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `bd77689ca91c729e175463e4eb270f5ae4e19d7cb6a746e13ed67028b22f9438`，代码差异 SHA-256 `c2976ca56831390fe6d182f31b5910429f04f10104424ed6b9976111c0bb41a2`。同条件分组 `3d6fa550b958`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 55，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `1348c39bef1f`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: wall time or verification reserve`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 4 次，实际持卡 7 × 4，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.5 秒。首个请求输入 16564，生成 6249。14 次请求，峰值输入 87784，按角色扣费 developer × 51235。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 14。请求输出速度 59.0 token/s，解码 67.32 token/s，可独立归属的解码样本 7。首 token 中位数 2.1545 秒，排队中位数 0.02427 秒。报告思考量 38663，单次峰值 6143，携带思考历史 13 次，结束类型 stop × 4、tool_calls × 10。
- 工具 10 轮，服务端发起 17 次，累计工具时间 0.58 秒。开发者 edit × 7、lookup × 5、read × 1、write × 4。先知 无。拒绝 无。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 3 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@13557、submit_candidate@23050、submit_candidate@39454、submit_candidate@41598、submit_candidate@50604。先知委托 0 次。构建扣费 6/12，剩余 token 68765。设备锁等待 1038.31 秒，持有 720.14 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.78 | op_kernel/kernel.cpp:19:10: error: no member named 'UB' in 'AscendC::TPosition'; did you mean simply 'UB'? |
| 2 | 14.26 | op_kernel/kernel.cpp:144:26: error: reinterpret_cast from 'const __gm__ bfloat16_t *' (aka 'const __gm__ __bf16 *') to '__gm__ bfloat16_t *' (aka '__gm__ __bf16 *') casts away qualifiers |
| 3 | 30.96 | completed |
| 4 | 33.00 | completed |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `8320f3bd2e96`，记录 `records/timeout-0139fc39-ccaa-4654-823f-4cf136f1ecf8.json`。
- fast · 候选 `21b45c37c0fc`，记录 `records/timeout-473c3428-b8cf-4459-b8bc-39d8781854e4.json`。
- full · 候选 `8320f3bd2e96`，记录 `records/timeout-79b90c07-8d5c-4b2c-93c8-b78365dbf6c0.json`。
- full · 候选 `8320f3bd2e96`，记录 `records/timeout-96714d39-d7e0-42df-99c8-ee87b8ca800f.json`。

未生成完整观测的目录 `probes/fast-801e5c35586a402a8fd6884e5015f62e`。原始记录 0/3 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `probes/fast-c6cf5529f8084415807a5cf92c26a99c`。原始记录 0/3 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-80f4dea5da954193bee7f7927169f4ef/eval-08c6fb695e604d50aa2d7ef775ee9c53`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-80f4dea5da954193bee7f7927169f4ef/eval-e068c580f02c4ef0b776f4ec343367d8`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/batches/subset-aQyHeOc5/results/level1/Abs/trial-gFHNEotF/`。详细索引为同目录 `summary.json`。

## trial-Av8k5MlU · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `b2fff9b566e1e2f8b9214d35c02d5945f3e2f7abadcecf69d6490eeb3e2903b9`，代码差异 SHA-256 `f48cced0a553e78788549bbb9baf7c2f847ad45a7bac2ae67a068ed9be58c9e6`。同条件分组 `88c39c06965a`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 failed，no_verifiable_solution。记录的原因 `The operation was aborted due to timeout`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 4 次，实际持卡 7 × 4，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.5 秒。首个请求输入 17018，生成 6261。16 次请求，峰值输入 88042，按角色扣费 developer × 84079。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 1 次。
- 后端 8003 × 15。请求输出速度 48.27 token/s，解码 72.79 token/s，可独立归属的解码样本 10。首 token 中位数 1.881 秒，排队中位数 8e-05 秒。报告思考量 41326，单次峰值 6143，携带思考历史 14 次，结束类型 stop × 4、tool_calls × 11。
- 工具 11 轮，服务端发起 16 次，累计工具时间 0.55 秒。开发者 edit × 1、evidence × 3、lookup × 5、read × 1、write × 5。先知 无。拒绝 Error: wall time or verification reserve × 1。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 4 次，按会话去重后零新增 4 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@16581、request_decision@17182、submit_candidate@19562、submit_candidate@38133、no_new_evidence@51311。先知委托 0 次。构建扣费 5/12，剩余 token 35921。设备锁等待 939.65 秒，持有 616.00 秒。
- 第 16 个请求在 8003 上中止，记录 AbortError。没有最终用量，按预留上限扣 32,768。未计入实报输出、思考占比或速度。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 29.80 | op_host/host.cpp:14:18: error: ‘kFloat16’ is not a member of ‘at’ |
| 2 | 31.46 | completed |
| 3 | 32.26 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 15.90 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `3a119e72329c`，记录 `records/timeout-66919de0-957d-4fdc-be5b-66e280f79486.json`。
- full · 候选 `3a119e72329c`，记录 `records/timeout-72fb0aad-a4db-4810-8fea-1585afe0baf9.json`。
- full · 候选 `3a119e72329c`，记录 `records/timeout-a49bf5b8-1f4c-4b69-96e9-483c8eef477c.json`。

未生成完整观测的目录 `probes/fast-7af87bdd959f49bc98f3beb39238043a`。原始记录 0/3 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-7cdd3d04cfdf4230930dc3af036e6010/eval-2532d76c2524471fa15a99a0ff22b56d`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-7cdd3d04cfdf4230930dc3af036e6010/eval-966ea304e3464a9890383050883ef8c8`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/batches/subset-1OLBygAN/results/level1/Abs/trial-Av8k5MlU/`。详细索引为同目录 `summary.json`。

## trial-rUo0LNdb · level1/Abs · 6144 / 0.65 / 120K

- 环境 cann83，工作流包 `b2fff9b566e1e2f8b9214d35c02d5945f3e2f7abadcecf69d6490eeb3e2903b9`，代码差异 SHA-256 `f48cced0a553e78788549bbb9baf7c2f847ad45a7bac2ae67a068ed9be58c9e6`。同条件分组 `88c39c06965a`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 failed，no_verifiable_solution。记录的原因 `The operation was aborted due to timeout`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 5 次，实际持卡 2 × 5，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.3 秒。首个请求输入 17014，生成 6214。35 次请求，峰值输入 124070，按角色扣费 developer × 95424、oracle × 24576。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 1 次。
- 后端 8002 × 34。请求输出速度 55.86 token/s，解码 73.77 token/s，可独立归属的解码样本 17。首 token 中位数 1.09 秒，排队中位数 7e-05 秒。报告思考量 79426，单次峰值 6143，携带思考历史 32 次，结束类型 length × 1、stop × 5、tool_calls × 28。
- 工具 28 轮，服务端发起 46 次，累计工具时间 1.21 秒。开发者 edit × 4、evidence × 6、lookup × 6、read × 3、write × 7。先知 evidence × 6、lookup × 5、read × 4。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 2、Error: Unknown evidence file. Omit file to read the record. Use an exact artifact key or a supplied card source_path. × 3。
- 查询 11 次，同会话同查询重复 0 次，当轮记录零新增 6 次，按会话去重后零新增 6 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@18442、no_edit@22986、no_new_evidence@25593、submit_candidate@30136、submit_candidate@48472、submit_candidate@85910。先知委托 1 次。构建扣费 4/12，剩余 token 0。设备锁等待 865.47 秒，持有 68.22 秒。
- 第 35 个请求在 8002 上中止，记录 AbortError。没有最终用量，按预留上限扣 27,207。未计入实报输出、思考占比或速度。
- 先知 `commission-884b3fa5-1415-4871-a37a-1a597dc5db6d` 在累计 49,809、剩 9 次构建时因 repeated_failure 介入。6 次请求，共 24,576 token、421.7 秒。判定 generation_truncated，越界引用 0/0，交还原因 `commission_budget_exhausted`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.15 | impl/kernel_tpipe_impl.h:330:13: error: no member named 'isTbufPool' in 'AscendC::TBuf<AscendC::TPosition::VECCALC>' |
| 2 | 31.40 | completed |
| 3 | 31.12 | completed |
| 4 | 32.20 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 13.18 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| diagnose | 12.85 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |
| fast | 12.26 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| diagnose | 13.57 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |
| fast | 16.30 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness |

原件位于 `integration/live/batches/subset-HzFzFrXT/results/level1/Abs/trial-rUo0LNdb/`。详细索引为同目录 `summary.json`。

## trial-AJHjWdOn · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `b2fff9b566e1e2f8b9214d35c02d5945f3e2f7abadcecf69d6490eeb3e2903b9`，代码差异 SHA-256 `f48cced0a553e78788549bbb9baf7c2f847ad45a7bac2ae67a068ed9be58c9e6`。同条件分组 `88c39c06965a`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: wall time or verification reserve`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 6 次，实际持卡 2 × 6，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.2 秒。首个请求输入 17018，生成 6355。26 次请求，峰值输入 125864，按角色扣费 developer × 61647。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 26。请求输出速度 45.92 token/s，解码 72.86 token/s，可独立归属的解码样本 12。首 token 中位数 2.3355 秒，排队中位数 0.0182 秒。报告思考量 43529，单次峰值 6143，携带思考历史 25 次，结束类型 stop × 8、tool_calls × 18。
- 工具 18 轮，服务端发起 22 次，累计工具时间 0.50 秒。开发者 edit × 8、evidence × 1、lookup × 4、write × 8。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1。
- 查询 4 次，同会话同查询重复 0 次，当轮记录零新增 2 次，按会话去重后零新增 2 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@14081、submit_candidate@23602、submit_candidate@24825、submit_candidate@33623、submit_candidate@49103、submit_candidate@50500、submit_candidate@52743、submit_candidate@61334。先知委托 0 次。构建扣费 7/12，剩余 token 58353。设备锁等待 1059.38 秒，持有 85.63 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.20 | op_kernel/kernel.cpp:61:23: error: no member named 'A' in 'AscendC::TPosition' |
| 2 | 14.37 | op_kernel/kernel.cpp:119:13: error: no matching function for call to 'DataCopyPad' |
| 3 | 31.66 | completed |
| 4 | 31.84 | completed |
| 5 | 14.65 | op_kernel/kernel.cpp:52:10: error: no matching member function for call to 'InitBuffer' |
| 6 | 32.71 | completed |
| 7 | 32.88 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 13.38 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| diagnose | 13.89 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |
| fast | 16.45 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness |
| fast | 12.29 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-006 reference、Abs-007 reference |
| diagnose | 13.25 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |
| fast | 16.30 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-006 correctness、Abs-007 correctness |

原件位于 `integration/live/batches/subset-k55Sx3Qy/results/level1/Abs/trial-AJHjWdOn/`。详细索引为同目录 `summary.json`。

## trial-A3hyqVmI · level1/Abs · 6144 / 0.65 / 120K

- 环境 cann83，工作流包 `b2fff9b566e1e2f8b9214d35c02d5945f3e2f7abadcecf69d6490eeb3e2903b9`，代码差异 SHA-256 `f48cced0a553e78788549bbb9baf7c2f847ad45a7bac2ae67a068ed9be58c9e6`。同条件分组 `88c39c06965a`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: wall time or verification reserve`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 4 次，实际持卡 7 × 4，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.2 秒。首个请求输入 17014，生成 6195。15 次请求，峰值输入 113796，按角色扣费 developer × 61244。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 15。请求输出速度 53.25 token/s，解码 77.24 token/s，可独立归属的解码样本 6。首 token 中位数 1.804 秒，排队中位数 0.00639 秒。报告思考量 52557，单次峰值 6143，携带思考历史 14 次，结束类型 stop × 3、tool_calls × 12。
- 工具 12 轮，服务端发起 14 次，累计工具时间 0.46 秒。开发者 evidence × 4、lookup × 4、write × 4。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1、Error: wall time or verification reserve × 1。
- 查询 4 次，同会话同查询重复 0 次，当轮记录零新增 3 次，按会话去重后零新增 3 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@18247、submit_candidate@27901、submit_candidate@41184、submit_candidate@60905。先知委托 0 次。构建扣费 4/12，剩余 token 58756。设备锁等待 935.62 秒，持有 440.19 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.52 | op_kernel/kernel.cpp:54:30: error: value of type 'AscendC::TPosition' is not implicitly convertible to 'int32_t' (aka 'int') |
| 2 | 32.04 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| full | 70.10 | 0/7 | INCORRECT_NUMERICAL × 7 | Abs-001 correctness、Abs-002 correctness、Abs-003 correctness、Abs-004 correctness、Abs-005 correctness、Abs-006 correctness、Abs-007 correctness |
| diagnose | 9.71 | 0/1 | INCORRECT_NUMERICAL × 1 | Abs-001 correctness |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- full · 候选 `ee5dbbc3db6a`，记录 `records/timeout-915cf0bf-62f2-4a7e-8d18-2305d78a5fbc.json`。
- fast · 候选 `ee5dbbc3db6a`，记录 `records/timeout-b364efb4-2959-44df-b90e-0d560cbe641d.json`。

未生成完整观测的目录 `probes/fast-2e979ee89d714fe0bd3d372712b47533`。原始记录 0/3 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-331eeebe7b3143d58d46a0653f93543b/eval-726fc2481a2d4b35918a17b215478b6f`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/batches/subset-hWYJihzp/results/level1/Abs/trial-A3hyqVmI/`。详细索引为同目录 `summary.json`。

## trial-giWePnYJ · level1/Sum · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `51c1597ef420075a31aa144895cb752e86e97fe2284bc7c7b9420c796836d75e`，代码差异 SHA-256 `49957be68b509980f709e7df0b8f67f781dc64472bf635fad78497c350d16612`。同条件分组 `f120f0d63e37`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 60，技术卡片段 10，声明行未找到符号 0。研究资料 SHA-256 前缀 `579796c8ee80`。
- 结束状态 failed，budget_exhausted。记录的原因 `wall time exhausted`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 4 次，实际持卡 7 × 4，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.3 秒。首个请求输入 18270，生成 6368。16 次请求，峰值输入 134144，按角色扣费 developer × 77891。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 16。请求输出速度 47.62 token/s，解码 53.61 token/s，可独立归属的解码样本 5。首 token 中位数 2.1785 秒，排队中位数 0.01872 秒。报告思考量 52010，单次峰值 6143，携带思考历史 15 次，结束类型 stop × 4、tool_calls × 12。
- 工具 12 轮，服务端发起 29 次，累计工具时间 1.02 秒。开发者 edit × 9、evidence × 4、lookup × 9、write × 7。先知 无。拒绝 无。
- 查询 9 次，同会话同查询重复 0 次，当轮记录零新增 5 次，按会话去重后零新增 5 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@19393、submit_candidate@32204、request_decision@48725、submit_candidate@53065、submit_candidate@62161、submit_candidate@77492。先知委托 0 次。构建扣费 6/12，剩余 token 42109。设备锁等待 271.79 秒，持有 525.75 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.34 | op_kernel/kernel.cpp:343:5: error: use of class template 'TBuf' requires template arguments; argument deduction not allowed in non-static class member |
| 2 | 14.98 | op_kernel/kernel.cpp:31:14: error: use of undeclared identifier 'GetTiling' |
| 3 | 34.05 | completed |
| 4 | 33.11 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 7.08 | failure，退出 139，记录 0/7 行 | 无 | 无 |
| fast | 38.61 | 0/7 | RUNTIME_ERROR × 7 | Sum-001 candidate、Sum-002 candidate、Sum-003 candidate、Sum-004 candidate、Sum-005 candidate、Sum-006 candidate、Sum-007 candidate |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- full · 候选 `a260a8b0d1b7`，记录 `records/timeout-a779b76b-0dfb-471d-85d7-3dedbc6b8d82.json`。
- full · 候选 `a260a8b0d1b7`，记录 `records/timeout-b5c7d90d-586a-42ed-84dc-d99a08576e6c.json`。

未生成完整观测的目录 `evaluations/iteration-full-6d8b2b47d25143c082243beeb61ba025/eval-64cc0268fe844801954347a0f906cab7`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-6d8b2b47d25143c082243beeb61ba025/eval-a7db585efe5844de93d2b4bcbaa2a2fc`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/batches/subset-pi3PfhhC/results/level1/Sum/trial-giWePnYJ/`。详细索引为同目录 `summary.json`。

## trial-23sJjwNB · level3/BatchMatmul · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `51c1597ef420075a31aa144895cb752e86e97fe2284bc7c7b9420c796836d75e`，代码差异 SHA-256 `49957be68b509980f709e7df0b8f67f781dc64472bf635fad78497c350d16612`。同条件分组 `381f4db7234e`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 70，技术卡片段 12，声明行未找到符号 0。研究资料 SHA-256 前缀 `502b7faf1657`。
- 结束状态 failed，no_verifiable_solution。记录的原因 `The operation was aborted due to timeout`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 2 次，实际持卡 2 × 2，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.1 秒。首个请求输入 20963，生成 6195。32 次请求，峰值输入 179015，按角色扣费 developer × 120000。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 1 次。
- 后端 8001 × 31。请求输出速度 50.59 token/s，解码 55.71 token/s，可独立归属的解码样本 15。首 token 中位数 1.116 秒，排队中位数 0.01184 秒。报告思考量 76708，单次峰值 6143，携带思考历史 30 次，结束类型 stop × 7、tool_calls × 24。
- 工具 24 轮，服务端发起 36 次，累计工具时间 1.59 秒。开发者 edit × 5、evidence × 5、lookup × 14、read × 2、write × 8。先知 无。拒绝 Error: Unknown evidence file. Omit file to read the record. Use an exact artifact key or a supplied card source_path. × 1、Tool return not found × 1。
- 查询 14 次，同会话同查询重复 0 次，当轮记录零新增 8 次，按会话去重后零新增 8 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@8122、submit_candidate@36003、submit_candidate@39499、submit_candidate@42477、submit_candidate@51338、request_decision@69640、submit_candidate@81066、submit_candidate@91683。先知委托 0 次。构建扣费 6/12，剩余 token 0。设备锁等待 515.81 秒，持有 29.24 秒。
- 第 32 个请求在 8001 上中止，记录 AbortError。没有最终用量，按预留上限扣 21,677。未计入实报输出、思考占比或速度。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 12.07 | op_kernel/kernel.cpp:2:10: fatal error: 'kernel_tiling.h' file not found |
| 2 | 11.81 | op_kernel/kernel.cpp:2:10: fatal error: 'highlevel_api/kernel_tiling/kernel_tiling.h' file not found |
| 3 | 11.67 | op_kernel/kernel.cpp:2:10: fatal error: 'matmul_intf.h' file not found |
| 4 | 14.73 | op_kernel/kernel.cpp:26:10: error: use of undeclared identifier 'QuePos' |
| 5 | 14.53 | op_kernel/kernel.cpp:64:52: error: no matching function for call to 'i64min' |
| 6 | 32.62 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 14.56 | 0/2 | RUNTIME_ERROR × 2 | BatchMatmul-001 candidate、BatchMatmul-003 reference |
| diagnose | 14.66 | 0/1 | RUNTIME_ERROR × 1 | BatchMatmul-001 candidate |

原件位于 `integration/live/batches/subset-wmcwUVuv/results/level3/BatchMatmul/trial-23sJjwNB/`。详细索引为同目录 `summary.json`。

## trial-e19if6jg · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `51c1597ef420075a31aa144895cb752e86e97fe2284bc7c7b9420c796836d75e`，代码差异 SHA-256 `49957be68b509980f709e7df0b8f67f781dc64472bf635fad78497c350d16612`。同条件分组 `99fe331c9592`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 failed，budget_exhausted。记录的原因 `Insufficient budget for a new implementation and two full evaluations`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 3 次，实际持卡 2 × 3，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.2 秒。首个请求输入 17017，生成 6253。18 次请求，峰值输入 80588，按角色扣费 developer × 45400。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 18。请求输出速度 55.31 token/s，解码 55.19 token/s，可独立归属的解码样本 11。首 token 中位数 1.268 秒，排队中位数 0.02143 秒。报告思考量 35979，单次峰值 6143，携带思考历史 17 次，结束类型 stop × 3、tool_calls × 15。
- 工具 15 轮，服务端发起 23 次，累计工具时间 1.01 秒。开发者 edit × 2、lookup × 9、read × 4、write × 6。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 2。
- 查询 9 次，同会话同查询重复 0 次，当轮记录零新增 5 次，按会话去重后零新增 5 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@15427、submit_candidate@19302、submit_candidate@36316。先知委托 0 次。构建扣费 5/12，剩余 token 74600。设备锁等待 1061.76 秒，持有 600.17 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 12.05 | op_kernel/kernel.cpp:2:10: fatal error: 'kernel_operator_tpipe.h' file not found |
| 2 | 14.63 | op_kernel/kernel.cpp:76:10: error: no matching member function for call to 'InitBuffer' |
| 3 | 32.97 | completed |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `14b9293ea9e3`，记录 `records/timeout-356dcc81-3a71-4947-8428-8d440fbd5ec3.json`。
- full · 候选 `14b9293ea9e3`，记录 `records/timeout-acc1accc-23c4-474a-8d95-76e7f2fd24e8.json`。
- full · 候选 `14b9293ea9e3`，记录 `records/timeout-fefc6bbe-ccb8-4af7-af6f-16ebc0f07c23.json`。

未生成完整观测的目录 `probes/fast-2c521b5eebca43bb8cdeb3684b2d1b50`。原始记录 0/3 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-96795e9cfe024f7282e47a511ec90118/eval-2af3cfefccd84101b1964f9b9ec863fb`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-96795e9cfe024f7282e47a511ec90118/eval-7b230be7671949a4b8df29558d73f918`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/batches/subset-3LppfZYb/results/level1/Abs/trial-e19if6jg/`。详细索引为同目录 `summary.json`。

## trial-3By160oB · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `51c1597ef420075a31aa144895cb752e86e97fe2284bc7c7b9420c796836d75e`，代码差异 SHA-256 `49957be68b509980f709e7df0b8f67f781dc64472bf635fad78497c350d16612`。同条件分组 `99fe331c9592`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 failed，no_verifiable_solution。记录的原因 `The operation was aborted due to timeout`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 4 次，实际持卡 7 × 4，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.1 秒。首个请求输入 17020，生成 6196。24 次请求，峰值输入 134007，按角色扣费 developer × 109193。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 1 次。
- 后端 8001 × 23。请求输出速度 49.84 token/s，解码 67.12 token/s，可独立归属的解码样本 8。首 token 中位数 1.018 秒，排队中位数 0.01725 秒。报告思考量 64178，单次峰值 6143，携带思考历史 22 次，结束类型 stop × 5、tool_calls × 18。
- 工具 18 轮，服务端发起 22 次，累计工具时间 0.93 秒。开发者 edit × 3、evidence × 1、lookup × 8、read × 2、write × 6。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1、Error: wall time or verification reserve × 1。
- 查询 8 次，同会话同查询重复 0 次，当轮记录零新增 5 次，按会话去重后零新增 5 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@14347、submit_candidate@23918、no_new_evidence@24423、submit_candidate@29926、submit_candidate@50899、submit_candidate@57938、submit_candidate@64977。先知委托 0 次。构建扣费 6/12，剩余 token 10807。设备锁等待 759.38 秒，持有 236.71 秒。
- 第 24 个请求在 8001 上中止，记录 AbortError。没有最终用量，按预留上限扣 32,768。未计入实报输出、思考占比或速度。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 15.26 | op_kernel/kernel.cpp:15:90: error: no member named 'MTE2_V' in 'AscendC::TPosition' |
| 2 | 14.86 | op_kernel/kernel.cpp:31:11: error: no member named 'WaitRead' in 'AscendC::TQue<AscendC::TPosition::VECIN, 2, 0>' |
| 3 | 15.05 | op_kernel/kernel.cpp:104:9: error: use of undeclared identifier 'SetLocalTensor' |
| 4 | 33.17 | completed |
| 5 | 31.25 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| full | 88.50 | 5/7 | PASSED × 5、RUNTIME_ERROR × 2 | Abs-006 runtime、Abs-007 runtime |
| fast | 14.32 | 0/3 | RUNTIME_ERROR × 3 | Abs-006 candidate、Abs-001 reference、Abs-007 reference |
| diagnose | 13.34 | 0/1 | RUNTIME_ERROR × 1 | Abs-006 candidate |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `53f8d21566db`，记录 `records/timeout-216852e8-9e23-4058-a563-2b643598c5b5.json`。

未生成完整观测的目录 `probes/fast-39a9e0fa5cf54c07be50f7834d36638f`。原始记录 0/3 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/batches/subset-0K9S90QG/results/level1/Abs/trial-3By160oB/`。详细索引为同目录 `summary.json`。

## trial-7bRGfjb5 · level1/GELU · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `76670b275361b403f6d073ca4edcddf4c23f9036457ad753c7c6288cec54df5d`，代码差异 SHA-256 `4a4380cc7445218c2cb9a91771bfb32cf87e8766289c07364badac985479f2d6`。同条件分组 `d212ab5d7504`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 57，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `629e7ecdba4d`。
- 结束状态 complete，verified_twice。记录的原因 `无`。已发布 True，交付复核 True。
- 评测配置 2，申请租约 3 次，实际持卡 2 × 3，未取得设备 无。外部脚本退出码 0。
- Prepare 用时 30.3 秒。首个请求输入 16974，生成 6225。20 次请求，峰值输入 93828，按角色扣费 developer × 47352。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8002 × 20。请求输出速度 44.19 token/s，解码 63.46 token/s，可独立归属的解码样本 12。首 token 中位数 0.945 秒，排队中位数 0.02036 秒。报告思考量 36877，单次峰值 6143，携带思考历史 19 次，结束类型 stop × 4、tool_calls × 16。
- 工具 16 轮，服务端发起 26 次，累计工具时间 0.91 秒。开发者 edit × 6、evidence × 2、lookup × 8、read × 2、write × 7。先知 无。拒绝 Error: edit requires exactly one match × 1。
- 查询 8 次，同会话同查询重复 0 次，当轮记录零新增 1 次，按会话去重后零新增 1 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@13241、submit_candidate@22233、submit_candidate@37046、submit_candidate@45134、submit_candidate@47045。先知委托 0 次。构建扣费 6/12，剩余 token 72648。设备锁等待 1028.96 秒，持有 231.83 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 15.01 | op_kernel/kernel.cpp:82:14: error: no member named 'SetFlag' in 'AscendC::TPipe' |
| 2 | 14.78 | op_kernel/kernel.cpp:80:13: error: no matching function for call to 'LoadTile' |
| 3 | 31.72 | op_host/host.cpp:34:35: error: ‘aclSuccess’ was not declared in this scope; did you mean ‘access’? |
| 4 | 31.85 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 26.57 | 3/3 | PASSED × 3 | 无 |
| full | 102.00 | 7/7 | PASSED × 7 | 无 |
| verify | 102.20 | 7/7 | PASSED × 7 | 无 |

原件位于 `integration/live/batches/subset-45ydwTS4/results/level1/GELU/trial-7bRGfjb5/`。详细索引为同目录 `summary.json`。

## trial-7t9Zr73E · level1/Add · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `76670b275361b403f6d073ca4edcddf4c23f9036457ad753c7c6288cec54df5d`，代码差异 SHA-256 `4a4380cc7445218c2cb9a91771bfb32cf87e8766289c07364badac985479f2d6`。同条件分组 `4c18fd51a028`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `07f9467a3965`。
- 结束状态 failed，no_verifiable_solution。记录的原因 `Exhausted wall/commission budget with the core numerical bug still unresolved and no remaining time to isolate it deterministically. All 7 workloads remain INCORRECT_NUMERICAL (~94`。已发布 False，交付复核 False。
- 评测配置 7，申请租约 2 次，实际持卡 7 × 2，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.2 秒。首个请求输入 17868，生成 6249。43 次请求，峰值输入 186415，按角色扣费 developer × 114292。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8001 × 43。请求输出速度 50.58 token/s，解码 50.88 token/s，可独立归属的解码样本 22。首 token 中位数 1.241 秒，排队中位数 0.01915 秒。报告思考量 94129，单次峰值 6143，携带思考历史 42 次，结束类型 stop × 10、tool_calls × 33。
- 工具 33 轮，服务端发起 44 次，累计工具时间 1.23 秒。开发者 edit × 12、evidence × 3、lookup × 11、read × 13、write × 4。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1。
- 查询 11 次，同会话同查询重复 0 次，当轮记录零新增 8 次，按会话去重后零新增 8 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@16056、submit_candidate@51709、no_new_evidence@64225、submit_candidate@72778、submit_candidate@85440、submit_candidate@101516。先知委托 1 次。构建扣费 4/12，剩余 token 5708。设备锁等待 154.62 秒，持有 63.99 秒。
- 先知 `commission-e1883677-04fb-472a-b425-e7321109343f` 在累计 107,422、剩 8 次构建时因 repeated_failure 介入。0 次请求，共 0 token、0.0 秒。判定 phase_error，越界引用 0/0，交还原因 `commission_budget_exhausted`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.79 | op_kernel/kernel.cpp:110:30: error: no matching function for call to 'YRowOffset' |
| 2 | 14.94 | fatal error: error in backend: not support bf16 type cast |
| 3 | 33.04 | completed |
| 4 | 32.16 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 32.31 | 0/6 | INCORRECT_NUMERICAL × 6 | Add-005 correctness、Add-003 correctness、Add-002 correctness、Add-001 correctness、Add-004 correctness、Add-006 correctness |
| fast | 31.65 | 0/6 | INCORRECT_NUMERICAL × 6 | Add-005 correctness、Add-003 correctness、Add-002 correctness、Add-001 correctness、Add-004 correctness、Add-006 correctness |

原件位于 `integration/live/batches/subset-dM8VICgO/results/level1/Add/trial-7t9Zr73E/`。详细索引为同目录 `summary.json`。

## trial-HEs74h8M · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `b594f38ca6a2a193b500ee1877f16431db714e33a46eb4318299696541c51a4d`，代码差异 SHA-256 `84e5af9661d80385489a859b69ed4fbec32409f693ff95d382caeafe2e95f3f8`。同条件分组 `0d8f5ce856c6`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: wall time or verification reserve`。已发布 False，交付复核 False。
- 评测配置 2，申请租约 4 次，实际持卡 2 × 4，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.1 秒。首个请求输入 17018，生成 6196。9 次请求，峰值输入 65735，按角色扣费 developer × 32488。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 9。请求输出速度 45.95 token/s，解码 51.52 token/s，可独立归属的解码样本 3。首 token 中位数 2.597 秒，排队中位数 0.01384 秒。报告思考量 25039，单次峰值 6143，携带思考历史 8 次，结束类型 stop × 2、tool_calls × 7。
- 工具 7 轮，服务端发起 11 次，累计工具时间 0.23 秒。开发者 evidence × 3、lookup × 2、read × 1、write × 4。先知 无。拒绝 Error: Unknown evidence file. Omit file to read the record. Use an exact artifact key or a supplied card source_path. × 1。
- 查询 2 次，同会话同查询重复 0 次，当轮记录零新增 1 次，按会话去重后零新增 1 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@23041、submit_candidate@31847。先知委托 0 次。构建扣费 5/12，剩余 token 87512。设备锁等待 689.14 秒，持有 720.11 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 31.54 | completed |
| 2 | 30.77 | completed |

宿主单次时限用尽，无该次评测判定。下列路径相对于本轮 controlled 目录。
- fast · 候选 `2d54b76bca34`，记录 `records/timeout-0b5e480d-9035-4ea4-b719-16d7b9ff7d7e.json`。最后进入 Abs-006 的 evaluation 阶段。
- full · 候选 `3d50826e3443`，记录 `records/timeout-5621ea07-b378-48ba-9a98-22479aeb573a.json`。
- fast · 候选 `3d50826e3443`，记录 `records/timeout-5d6277b2-e8df-451d-9abc-dfd1fb8dec71.json`。最后进入 Abs-006 的 evaluation 阶段。
- full · 候选 `3d50826e3443`，记录 `records/timeout-76129633-131b-4ec9-a77d-2516fafb3f58.json`。
- full · 候选 `2d54b76bca34`，记录 `records/timeout-c48910ce-4d74-4f46-b223-8eee81c15843.json`。

未生成完整观测的目录 `probes/fast-2fd4e5a168d8412bb01f5d159f239c6c`。原始记录 1/3 行，Abs-001 PASSED。仅作故障定位，不计通过。

未生成完整观测的目录 `probes/fast-32759dcbd221433d821d96f97ed6107b`。原始记录 1/3 行，Abs-001 PASSED。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-a82d00a876454d6c924106baf9b22207/eval-ea417597f1e248bf9469a35f818e4836`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-eeb33c37cc8740a09370180ddef62d65/eval-02c5dfc47a4848798bfdbb000d7dfeeb`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

未生成完整观测的目录 `evaluations/iteration-full-eeb33c37cc8740a09370180ddef62d65/eval-fe6f7b9a5927445d8d554314c88b9069`。原始记录 0/7 行，无完整行。仅作故障定位，不计通过。

原件位于 `integration/live/batches/subset-FrthqIfZ/results/level1/Abs/trial-HEs74h8M/`。详细索引为同目录 `summary.json`。

## trial-DhZw60z1 · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `b594f38ca6a2a193b500ee1877f16431db714e33a46eb4318299696541c51a4d`，代码差异 SHA-256 `84e5af9661d80385489a859b69ed4fbec32409f693ff95d382caeafe2e95f3f8`。同条件分组 `0d8f5ce856c6`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 complete，verified_twice。记录的原因 `无`。已发布 True，交付复核 True。
- 评测配置 7，申请租约 4 次，实际持卡 7 × 4，未取得设备 无。外部脚本退出码 0。
- Prepare 用时 31.7 秒。首个请求输入 17018，生成 6317。10 次请求，峰值输入 62917，按角色扣费 developer × 33273。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 10。请求输出速度 45.63 token/s，解码 86.72 token/s，可独立归属的解码样本 3。首 token 中位数 2.1225 秒，排队中位数 7e-05 秒。报告思考量 25794，单次峰值 6143，携带思考历史 9 次，结束类型 stop × 3、tool_calls × 7。
- 工具 7 轮，服务端发起 11 次，累计工具时间 0.42 秒。开发者 edit × 2、evidence × 1、lookup × 4、write × 3。先知 无。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 1。
- 查询 4 次，同会话同查询重复 0 次，当轮记录零新增 4 次，按会话去重后零新增 4 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@21497、no_new_evidence@24069、submit_candidate@25812、submit_candidate@32985。先知委托 0 次。构建扣费 5/12，剩余 token 86727。设备锁等待 814.65 秒，持有 245.51 秒。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 30.82 | op_host/host.cpp:18:35: error: ‘aclSuccess’ was not declared in this scope; did you mean ‘access’? |
| 2 | 31.80 | completed |
| 3 | 32.57 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 15.29 | 0/3 | INCORRECT_NUMERICAL × 3 | Abs-001 correctness、Abs-007 correctness、Abs-006 correctness |
| fast | 27.38 | 3/3 | PASSED × 3 | 无 |
| full | 100.90 | 7/7 | PASSED × 7 | 无 |
| verify | 100.80 | 7/7 | PASSED × 7 | 无 |

原件位于 `integration/live/batches/subset-haEt6zSa/results/level1/Abs/trial-DhZw60z1/`。详细索引为同目录 `summary.json`。

## trial-0OpyLh0N · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `a74a5738f0c8a266c2e02034891cb35f0d63b52c36cbd30cac0b8c1397457151`，代码差异 SHA-256 `efd04b7d2e50723144bdb448b501d6df322635e0c29e86d1a684cd7a90d469ea`。同条件分组 `9b8b3d71548a`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 failed，no_verifiable_solution。记录的原因 `The operation was aborted due to timeout`。已发布 False，交付复核 False。
- 评测配置 auto，申请租约 6 次，实际持卡 7 × 6，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.9 秒。首个请求输入 17018，生成 6170。28 次请求，峰值输入 109255，按角色扣费 developer × 54381、oracle × 24576。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 1 次。
- 后端 8002 × 27。请求输出速度 53.95 token/s，解码 76.16 token/s，可独立归属的解码样本 20。首 token 中位数 1.518 秒，排队中位数 8e-05 秒。报告思考量 49700，单次峰值 6143，携带思考历史 25 次，结束类型 stop × 6、tool_calls × 21。
- 工具 21 轮，服务端发起 48 次，累计工具时间 1.64 秒。开发者 edit × 21、evidence × 3、lookup × 11、read × 1、write × 2。先知 evidence × 4、lookup × 2、read × 3。拒绝 Submit by replying with the final JSON object {"action":"submit","summary":"...","branches":[]}. Do not call a tool. × 1。
- 查询 13 次，同会话同查询重复 0 次，当轮记录零新增 8 次，按会话去重后零新增 8 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@12900、submit_candidate@24097、submit_candidate@25935、submit_candidate@28253、submit_candidate@38833、submit_candidate@46555、submit_candidate@52681。先知委托 1 次。构建扣费 6/12，剩余 token 41043。设备锁等待 654.48 秒，持有 75.06 秒。
- 第 28 个请求在 8002 上中止，记录 AbortError。没有最终用量，按预留上限扣 13,464。未计入实报输出、思考占比或速度。
- 先知 `commission-5603af91-4abd-41e9-8bb4-6a2922a7f749` 在累计 54,381、剩 6 次构建时因 repeated_failure 介入。3 次请求，共 24,576 token、未记录交还时间。判定 无，越界引用 0/0，交还原因 `未交还`。
- 调用未注册的 submit 工具被拒后，#100 到 candidate_frozen 为 1 次请求 / 440 token。区间用量可能包含其他开发操作。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.64 | op_kernel/kernel.cpp:33:17: error: use of undeclared identifier 'GetTPipe' |
| 2 | 32.63 | op_host/host.cpp:55:23: error: assignment of read-only variable ‘coreCount’ |
| 3 | 33.13 | completed |
| 4 | 14.73 | op_kernel/kernel.cpp:249:23: error: unknown type name '__aiv__' |
| 5 | 33.67 | completed |
| 6 | 33.23 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 12.02 | 0/4 | RUNTIME_ERROR × 4 | Abs-004 candidate、Abs-007 reference、Abs-006 reference、Abs-001 reference |
| diagnose | 12.16 | 0/1 | RUNTIME_ERROR × 1 | Abs-004 candidate |
| fast | 13.35 | 0/4 | RUNTIME_ERROR × 4 | Abs-004 candidate、Abs-007 reference、Abs-006 reference、Abs-001 reference |
| diagnose | 12.50 | 0/1 | RUNTIME_ERROR × 1 | Abs-004 candidate |
| fast | 12.50 | 0/4 | RUNTIME_ERROR × 4 | Abs-004 candidate、Abs-007 reference、Abs-006 reference、Abs-001 reference |
| diagnose | 12.44 | 0/1 | RUNTIME_ERROR × 1 | Abs-004 candidate |

原件位于 `integration/live/batches/subset-Z0uxtrWj/results/level1/Abs/trial-0OpyLh0N/`。详细索引为同目录 `summary.json`。

## trial-2NVRbOu8 · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `a74a5738f0c8a266c2e02034891cb35f0d63b52c36cbd30cac0b8c1397457151`，代码差异 SHA-256 `efd04b7d2e50723144bdb448b501d6df322635e0c29e86d1a684cd7a90d469ea`。同条件分组 `9b8b3d71548a`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 failed，no_verifiable_solution。记录的原因 `The operation was aborted due to timeout`。已发布 False，交付复核 False。
- 评测配置 auto，申请租约 3 次，实际持卡 2 × 2、7 × 1，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 30.3 秒。首个请求输入 17017，生成 6247。29 次请求，峰值输入 92782，按角色扣费 developer × 45493、oracle × 49152。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 1 次。
- 后端 8001 × 28。请求输出速度 50.71 token/s，解码 60.71 token/s，可独立归属的解码样本 18。首 token 中位数 1.313 秒，排队中位数 0.00767 秒。报告思考量 61465，单次峰值 6143，携带思考历史 25 次，结束类型 length × 1、stop × 8、tool_calls × 19。
- 工具 19 轮，服务端发起 34 次，累计工具时间 463.49 秒。开发者 edit × 5、evidence × 3、lookup × 2、read × 1、write × 3。先知 evidence × 9、lookup × 3、oracle_probe × 1、read × 5。拒绝 Error: Unknown evidence file. Omit file to read the record. Use an exact artifact key or a supplied card source_path. × 2。
- 查询 5 次，同会话同查询重复 0 次，当轮记录零新增 1 次，按会话去重后零新增 1 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@15988、submit_candidate@20865、submit_candidate@22595、no_new_evidence@29234、submit_candidate@35963。先知委托 2 次。构建扣费 4/12，剩余 token 25355。设备锁等待 517.08 秒，持有 63.12 秒。
- 第 29 个请求在 8001 上中止，记录 AbortError。没有最终用量，按预留上限扣 21,004。未计入实报输出、思考占比或速度。
- 先知 `commission-121d9ef4-7346-4bf0-a20a-076bdb6e5f56` 在累计 37,737、剩 8 次构建时因 repeated_failure 介入。4 次请求，共 24,576 token、898.7 秒。判定 generation_truncated，越界引用 0/0，交还原因 `commission_budget_exhausted`。
- 先知 `commission-6a468f81-62bc-4d5c-b428-74e0956d137c` 在累计 70,069、剩 8 次构建时因 consult 介入。3 次请求，共 24,576 token、未记录交还时间。判定 无，越界引用 0/0，交还原因 `未交还`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.77 | op_kernel/kernel.cpp:31:67: error: __global__ function parameter dtypeCode is not allowed to be a reference type |
| 2 | 30.63 | op_host/host.cpp:48:38: error: ‘aclSuccess’ was not declared in this scope; did you mean ‘access’? |
| 3 | 31.69 | completed |
| 4 | 30.95 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 24.78 | 2/3 | INCORRECT_NUMERICAL × 1、PASSED × 2 | Abs-006 correctness |
| fast | 23.99 | 2/3 | INCORRECT_NUMERICAL × 1、PASSED × 2 | Abs-006 correctness |
| oracle_probe | 14.30 | 0/1 | INCORRECT_NUMERICAL × 1 | Abs-006 correctness |

原件位于 `integration/live/batches/subset-28EnhyXK/results/level1/Abs/trial-2NVRbOu8/`。详细索引为同目录 `summary.json`。

## trial-aZFiVW9E · level3/BatchMatmul · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `e48f15422192f0a239f8d0e91b2b051a5175635fb5d86b0c7213880b0b0aae1a`，代码差异 SHA-256 `add7d556abe5e86b6b96ac3d7e0906ee28a3d0e92e8a5cc15bce1ac38e287a36`。同条件分组 `e8a6d18e0527`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 70，技术卡片段 12，声明行未找到符号 0。研究资料 SHA-256 前缀 `502b7faf1657`。
- 结束状态 failed，budget_exhausted。记录的原因 `Error: wall time or verification reserve`。已发布 False，交付复核 False。
- 评测配置 auto，申请租约 0 次，实际持卡 无，未取得设备 无。外部脚本退出码 1。
- Prepare 用时 31.3 秒。首个请求输入 20964，生成 6236。58 次请求，峰值输入 179222，按角色扣费 developer × 90626、oracle × 24576。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 58。请求输出速度 49.16 token/s，解码 64.6 token/s，可独立归属的解码样本 34。首 token 中位数 1.0165 秒，排队中位数 0.00818 秒。报告思考量 95530，单次峰值 6143，携带思考历史 56 次，结束类型 length × 1、stop × 12、tool_calls × 45。
- 工具 45 轮，服务端发起 66 次，累计工具时间 3.97 秒。开发者 edit × 7、evidence × 1、lookup × 16、write × 11。先知 evidence × 6、lookup × 18、read × 3。拒绝 Error: Evidence not in this commission × 1、Error: Path outside authorized scope. Read workspace sources or public task files only. Use lookup for SDK interfaces. × 2、Validation failed for tool "lookup":   - mode: expected "example" × 1。
- 查询 34 次，同会话同查询重复 0 次，当轮记录零新增 22 次，按会话去重后零新增 22 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 no_edit@6751、submit_candidate@16097、submit_candidate@21978、submit_candidate@24732、submit_candidate@26449、submit_candidate@29768、submit_candidate@32068、submit_candidate@34406、no_new_evidence@37939、submit_candidate@70699、submit_candidate@78572、submit_candidate@96514、submit_candidate@105196。先知委托 1 次。构建扣费 10/12，剩余 token 4798。设备锁等待 0.00 秒，持有 0.00 秒。
- 先知 `commission-a75f7f4e-8655-400d-99d8-b23a17b0c521` 在累计 38,827、剩 5 次构建时因 consult 介入。17 次请求，共 24,576 token、445.4 秒。判定 generation_truncated，越界引用 0/0，交还原因 `commission_budget_exhausted`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.79 | op_kernel/kernel.cpp:9:34: error: unknown type name 'MM_ADDR' |
| 2 | 14.32 | op_kernel/kernel.cpp:46:17: error: no template named 'Matmul' |
| 3 | 11.82 | op_kernel/kernel.cpp:2:10: fatal error: 'highlevel_api/lib/matrix/matmul/matmul.h' file not found |
| 4 | 14.57 | op_kernel/kernel.cpp:48:24: error: template argument for template type parameter must be a type |
| 5 | 14.83 | op_kernel/kernel.cpp:49:24: error: use of undeclared identifier 'MM_CFG_DEFAULT' |
| 6 | 14.53 | lib/matmul/matmul_client.h:48:36: error: no type named 'T' in 'AscendC::TPosition' |
| 7 | 14.80 | op_kernel/kernel.cpp:25:17: error: too many arguments to function call, expected at most 2, have 5 |
| 8 | 15.03 | op_kernel/kernel.cpp:18:34: error: reinterpret_cast from '__gm__ uint8_t *' (aka '__gm__ unsigned char *') to 'const AscendC::tiling::TCubeTiling *' is not allowed |
| 9 | 14.54 | op_kernel/kernel.cpp:73:21: error: cannot initialize a parameter of type 'const AscendC::tiling::TCubeTiling *' with an lvalue of type '__gm__ AscendC::tiling::TCubeTiling *' |
| 10 | 15.81 | op_kernel/kernel.cpp:19:10: error: no member named 'L0C' in 'AscendC::TPosition'; did you mean simply 'L0C'? |

原件位于 `integration/live/batches/subset-IXZvT3Lj/results/level3/BatchMatmul/trial-aZFiVW9E/`。详细索引为同目录 `summary.json`。

## trial-t4fEi6iS · level1/Abs · 6144 / 默认 / 120K

- 环境 cann83，工作流包 `e48f15422192f0a239f8d0e91b2b051a5175635fb5d86b0c7213880b0b0aae1a`，代码差异 SHA-256 `add7d556abe5e86b6b96ac3d7e0906ee28a3d0e92e8a5cc15bce1ac38e287a36`。同条件分组 `482234cf5c54`。
- 索引 8.3.0.1.200，目标 SDK 8.3.0.1.200，声明 target_header × 58，技术卡片段 9，声明行未找到符号 0。研究资料 SHA-256 前缀 `14c5f16f3935`。
- 结束状态 complete，verified_twice。记录的原因 `无`。已发布 True，交付复核 True。
- 评测配置 auto，申请租约 6 次，实际持卡 2 × 3、7 × 3，未取得设备 无。外部脚本退出码 0。
- Prepare 用时 30.9 秒。首个请求输入 17019，生成 8525。40 次请求，峰值输入 149498，按角色扣费 developer × 74966、oracle × 24576。摘要 0 次，已包含 0 个 token。已报告请求的分词计数不一致 0 次，用量缺失 0 次。
- 后端 8003 × 40。请求输出速度 50.71 token/s，解码 54.81 token/s，可独立归属的解码样本 20。首 token 中位数 1.4145 秒，排队中位数 0.02256 秒。报告思考量 74156，单次峰值 6143，携带思考历史 38 次，结束类型 length × 1、stop × 9、tool_calls × 30。
- 工具 30 轮，服务端发起 48 次，累计工具时间 1.85 秒。开发者 edit × 15、evidence × 3、lookup × 9、read × 1、write × 6。先知 evidence × 3、lookup × 7、read × 1。拒绝 Error: Path outside authorized scope. Only sources/... and solution_spec.json are editable. Submit with a final JSON reply, never a file. × 2、Error: Unknown evidence file. Omit file to read the record. Use an exact artifact key or a supplied card source_path. × 1。
- 查询 16 次，同会话同查询重复 0 次，当轮记录零新增 4 次，按会话去重后零新增 4 次，完全重复但当时算作有新增 0 次。
- 进度信号和当时累计扣费为 submit_candidate@27780、no_new_evidence@28502、submit_candidate@31211、submit_candidate@37371、submit_candidate@48540、submit_candidate@74756、submit_candidate@75739、submit_candidate@88136、submit_candidate@99150。先知委托 1 次。构建扣费 10/12，剩余 token 20458。设备锁等待 12.59 秒，持有 287.09 秒。
- 先知 `commission-d6d47e9e-054e-4ef2-b081-0d0cb0f392b2` 在累计 48,936、剩 8 次构建时因 repeated_failure 介入。5 次请求，共 24,576 token、361.9 秒。判定 generation_truncated，越界引用 0/0，交还原因 `commission_budget_exhausted`。

| 编译 | 秒 | 首错或结果 |
| --- | --- | --- |
| 1 | 14.14 | op_kernel/kernel.cpp:212:9: error: no matching function for call to 'AbsCore' |
| 2 | 14.60 | op_kernel/kernel.cpp:70:10: error: use of undeclared identifier 'QuePos' |
| 3 | 14.13 | impl/kernel_tquebind_impl.h:278:5: error: static assertion failed due to requirement '2 == 0': can not DeQue tensor in place while tque's depth is non zero |
| 4 | 14.89 | impl/kernel_tquebind_impl.h:278:5: error: static assertion failed due to requirement '2 == 0': can not DeQue tensor in place while tque's depth is non zero |
| 5 | 31.00 | op_host/host.cpp:58:68: error: invalid conversion from ‘const void*’ to ‘void*’ [-fpermissive] |
| 6 | 31.36 | completed |
| 7 | 30.97 | completed |
| 8 | 31.96 | completed |

| 评测 | 秒 | 通过 | 状态 | 失败 UUID 与归因阶段 |
| --- | --- | --- | --- | --- |
| fast | 13.37 | 0/3 | RUNTIME_ERROR × 3 | Abs-001 candidate、Abs-007 reference、Abs-006 reference |
| diagnose | 13.46 | 0/1 | RUNTIME_ERROR × 1 | Abs-001 candidate |
| fast | 24.58 | 2/3 | INCORRECT_NUMERICAL × 1、PASSED × 2 | Abs-006 correctness |
| fast | 34.47 | 3/3 | PASSED × 3 | 无 |
| full | 100.40 | 7/7 | PASSED × 7 | 无 |
| verify | 99.80 | 7/7 | PASSED × 7 | 无 |

原件位于 `integration/live/batches/subset-7WjLhzOU/results/level1/Abs/trial-t4fEi6iS/`。详细索引为同目录 `summary.json`。
