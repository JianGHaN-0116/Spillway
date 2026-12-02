# CASA 与 Bouncer：E4/E5 归档压力画像的 TCP 实测

本实验回答：**在相同合法请求计划上叠加源自 E4/E5 的低成本和高成本压力，CASA 风格的加权槽和 Bouncer 的 SLO 准入门分别怎样影响客户端？** 这是真实的客户端 → TCP 代理 → PostgreSQL → TCP 客户端测量。压力来自归档的粗粒度到达计数，**不是原始攻击载荷、身份或会话的网络重放**。它独立于 [良性 TCP 实验](e2e_benchmark_runbook.md) 和 E4/E5 归档的回顾性分析，三者不互相补数。

## 设计

- 三个种子（100、200、300）；每种子有无额外压力、E4 画像、E5 画像三组。首轮四策略为 FIFO、CASA-inspired weighted slots、Bouncer adaptation、Spillway core。看到 CASA 本地 8 虚拟槽设定在无额外压力时也严重掉速后，追加 16 虚拟槽版本作为事后敏感性对照（两版仍各自上限 8 物理槽）。补跑全部策略，沿用首轮的冻结校准和计划；每组所有策略用同一计划并轮换执行顺序。
- 读取对应种子的三个归档日志，只按 `atk` 标记和相对时间聚合第 30–90 秒的八个计数。归档 SQL、模板参数、身份和历史结果不进入网络输入。按八桶权重分配固定 192 个测试请求，每桶至多 36 个，在 2.4 秒的窗口内均匀放置；E4 只用内置索引点查，E5 只用内置分组聚合。每个画像内的预算相同，CPU 需求未刻意做等量归一化。压力身份与普通身份分离；策略只见合成身份和查询分类，不见用于统计的 `cohort`。
- 仅连接专用本机环回数据库，客户端只连接环回代理；固定 8 个连接/槽和同一个经过验证的只读快照。每次预热并重置策略状态。超时和排程重试门槛沿用 [前一轮协议](e2e_benchmark_runbook.md)。正式运行记录普通/压力队列分别结算的发送数、验证成功数、按时完成率、失败分类和成功 P99。按时完成率分母是该类计划请求，节拍门槛按整次运行，拒绝与超时分别统计。

## 原文规则与适配差异

| 策略 | 这次实际启用的规则 | 证据范围与差异 |
| --- | --- | --- |
| CASA-inspired weighted slots | 点查占 1 个虚拟槽，聚合初始占 2 个。每约 100 ms 取各类的最近 libpq 中位时间与隔离标定中位数比值的最大值；大于 1.50 则聚合加 1 槽，小于 1.10 则减 1 槽，限 2–4 槽。正在运行的权重不追溯修改；队头能放入槽预算才调度。 | [CASA 论文](https://doi.org/10.1109/ICDEW61823.2024.00041) 的[作者摘要](https://api.semanticscholar.org/graph/v1/paper/DOI:10.1109/ICDEW61823.2024.00041?fields=title,abstract,openAccessPdf,url,externalIds) 描述基于 SQL 文本的 CPU/内存粗预测、每查询槽权重及反馈调整。本次未取得可核实分类器、控制器和参数细节的原文或实现。此处用两个已知模板、服务时间反馈、固定阈值和严格 FIFO 作为本地决策，未验证与作者策略等价。不同于前一轮按类别拆分槽配额的版本。 |
| Bouncer adaptation (Algorithm 1) | FIFO；队列等待估计为各类队深乘服务均值之和除以 8。对来件类分别计算等待加 P50、P90，任一严格超独立目标就拒绝。点查目标 25/50 ms，聚合为 200/400 ms。 | [Bouncer §3 式 (2)–(4) 和 Algorithm 1](https://arxiv.org/html/2312.15123v1#S3)。本地每约 500 ms 汇总最近 500 ms 成功请求的分派到可发完整响应的时间，用样本分位数替代直方图；冷启动用隔离校准，类别窗口无新样本时保留上次估计。未启用 §4 的防饥饿变体。 |
| FIFO / Spillway core | 共用相同代理、数据库设置和客户端校验。 | Spillway 复用现有核心行为、准入和调度适配；未把 cohort 当作先验标签。 |

## 实测结果

首轮 **36 次**、49,428 个计划请求，9 个成对组首轮通过。下表是普通请求按时完成率，按种子等权平均。

| 策略 | 无压力 OLTP | 无压力 OLAP | E4 OLTP | E4 OLAP | E5 OLTP | E5 OLAP |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| FIFO | 100.0% | 100.0% | 100.0% | 100.0% | 21.0% | 100.0% |
| CASA-inspired（8 虚拟槽） | 4.8% | 13.3% | 4.8% | 13.4% | 2.2% | 7.0% |
| Bouncer adaptation | 100.0% | 100.0% | 100.0% | 100.0% | 11.9% | 99.2% |
| Spillway core | 100.0% | 26.6% | 100.0% | 26.5% | 100.0% | 21.5% |

E5 画像下，Bouncer 对普通 OLTP 的 2,520 个计划请求拒绝 2,221 个，三个种子的按时完成率为 10.4%–13.1%。Bouncer 的普通 OLAP 按时率 99.2%，与 FIFO 的 100.0% 接近；FIFO 不拒绝这些请求，但多数点查迟于 50 ms。Spillway 保住了全部普通 OLTP，但普通 OLAP 仅 21.5% 按时。E5 画像内，压力聚合请求中 FIFO/Bouncer/Spillway 分别有 100.0%/98.3%/7.8% 按时；这是测试请求的处理特征，不是原始攻击检出率。

**事后敏感性对照（另计 45 次）：** 复用校准和计划后，CASA 适配从 8 到 16 个虚拟槽，无额外压力时 OLTP 3.2% → 10.2%、OLAP 9.5% → 40.7%；E5 画像下 OLTP 1.3% → 3.0%、OLAP 4.7% → 10.0%。同一轮中 16 虚拟槽优于 8，仍不足以修复该本地适配的普通业务表现。复跑存在可观的系统性能漂移：例如无压力 FIFO 的已完成聚合 libpq 往返逐种子中位数首轮均约 26.5–26.6 ms，复跑为 26.5/40.2/40.1 ms。保留两轮数据但不合并，也不把此结果外推为原 CASA 的表现。

## 复跑与归档

```powershell
$pg = "$PWD\tex-toolchain\live-postgres\pgsql\bin"
& "$pg\pg_isready.exe" -h 127.0.0.1 -p 55439
$env:PYTHONPATH = "$PWD\tex-toolchain\bench-python"
python -B analysis/benchmark_e2e_pressure.py --libpq "$pg\libpq.dll" --out results/e2e_pressure_replay
python -B analysis/summarize_e2e_pressure.py results/e2e_pressure_replay
# 可选：在相同冻结计划上补测 16 虚拟槽版本
python -B analysis/benchmark_e2e_pressure.py --libpq "$pg\libpq.dll" --out results/e2e_pressure_sensitivity_replay --include-casa16 --frozen-reference results/e2e_pressure_replay
python -B analysis/summarize_e2e_pressure.py results/e2e_pressure_sensitivity_replay
```

- [实测入口](../analysis/benchmark_e2e_pressure.py)、[归档画像转换](../analysis/e2e_pressure_plan.py)、[策略实现](../analysis/e2e_pressure_proxy.py)、[独立复核](../analysis/summarize_e2e_pressure.py)。
- [版本、阈值及源码指纹](../results/e2e_pressure_20261124/manifest.json)、[校准](../results/e2e_pressure_20261124/calibration.json)、[成组验收](../results/e2e_pressure_20261124/groups.json)、[功能测试](../results/e2e_pressure_20261124/smoke/audit.json)。
- [首轮逐种子 CSV：含相对 FIFO 和无额外压力的配对差值](../results/e2e_pressure_20261124/paired.csv)、[首轮汇总](../results/e2e_pressure_20261124/summary.json)、[敏感性逐种子 CSV](../results/e2e_pressure_sensitivity_20261124/paired.csv)、[敏感性汇总](../results/e2e_pressure_sensitivity_20261124/summary.json)。每个组均有计划、画像来源 SHA 和逐条日志。示例：[E5/100 画像](../results/e2e_pressure_20261124/e5_profile-100/profile.json)、[同组 Bouncer 代理日志](../results/e2e_pressure_20261124/e5_profile-100/1-bouncer/proxy.json)。
