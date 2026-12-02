# Spillway 的证据复核入口

论文主张是：用身份信任修正风险判断，用查询代价隔离执行资源，在查询洪泛下限制恶意数据库工作、保护合法业务。这里区分可归因的良性 TCP 控制实验、既有攻击归档和归档派生的有界压力实验。不把后三者互相补数，也不把三种子下的请求视为独立重复。

## 良性 TCP：因子消融与强基线

- [运行器](../analysis/benchmark_evidence_mechanisms.py)、[代理消融](../analysis/evidence_mechanism_proxy.py)、[Bouncer AA/HtU 实现与自测](../analysis/evidence_bouncer.py)、[独立对账与因子差值](../analysis/e2e_mechanism_summary.py)。同一代理、8 个物理数据库连接、500 ms 排队超时、1.5 s SQL 超时、50/400 ms 客户端类目标；所有成功结果在客户端做完整内容校验。队列中位数从入队到分派或未分派终止，保留排队超时但不把拒绝当成零等待。
- 四组因子是成本分池开/关 × 实际风险/信任拒绝开/关。旁路时保留每条请求的风险分带算法、反馈、带内顺序及队列深度上限；仍计算门控并记录如果处于当前状态会否触发。后续队列和系统压力会因策略改变，因此是同规则而非强制相同分带轨迹。关闭成本隔离保留 H/M/L 分带，不把昂贵请求送到独立 slow 池。另有只把 anomaly 信任折扣系数置零的组；行为特征、信任更新、令牌桶等仍保留。二者不等于关闭全部信任信号。
- 统计按种子聚合；`interaction = full − no_gates − no_isolation + neither`；因子差值分别报告有/无另一机制的条件差，`trust_discount = full − no_discount`。区分“门评估”“实际拒绝”“旁路下的影子触发”和队列深度拒绝。若门几乎未触发，近零差异既不是证明跨负载等效，也不是证明互补。
- 种子 42 单独做 DB 代价/拟合参考；种子 41、43 的良性突发用于在线参数选择。留出种子 100、200、300 同时测稳态和良性聚合突发；不看留出表现再调阈值。每个校准候选共享计划和同类对照，按类等权按时率、最差类按时率、等权最终完成率依次判定，最终同分取第一个预设候选。候选及冻结参数在归档中。
- Bouncer 用 [§3/4 原文](https://arxiv.org/html/2312.15123v1#S4) 的 FIFO P50/P90 规则及 AA/HtU 类级防饥饿变体。先选择基础服务统计窗口，再分别选择 AA 和 HtU 的扩展参数；各变体共用已经冻结的服务统计窗口。分位数以本地成功请求的样本窗估计、无样本保留上次估计；本地目标和名义窗与论文系统不必等同。

```powershell
$pg = "$PWD\tex-toolchain\live-postgres\pgsql\bin"
& "$pg\pg_isready.exe" -h 127.0.0.1 -p 55439
$env:PYTHONPATH = "$PWD\tex-toolchain\bench-python"
python -B analysis/benchmark_evidence_mechanisms.py --libpq "$pg\libpq.dll" --out results/evidence_mechanism_replay
python -B analysis/e2e_mechanism_summary.py results/evidence_mechanism_replay
```

## 实测结果与复核

- [校准候选、目标与得分](../results/evidence_mechanisms_20261125_retry/calibration_selection.json)、[冻结设置](../results/evidence_mechanisms_20261125_retry/frozen_online.json)、[版本与 22 个源码指纹](../results/evidence_mechanisms_20261125_retry/manifest.json)、[留出组索引和顺序](../results/evidence_mechanisms_20261125_retry/heldout_groups.json)。在线选中分带阈值 0.40/0.65、信任折扣 0.50；Bouncer 服务样本窗 0.25 s，AA allowance 0.10，HtU alpha 0.30，两种防饥饿变体的历史窗均为 1 s。
- [逐种子服务、排队、分带和拒绝](../results/evidence_mechanisms_20261125_retry/paired_service.csv)、[逐种子因子差值](../results/evidence_mechanisms_20261125_retry/paired_effects.csv)、[均值与范围](../results/evidence_mechanisms_20261125_retry/summary.json)。六组 × 九种策略＝54 次留出实测，67,338 条计划请求均发送且逐条对账；50,922 成功、9,680 拒绝、6,736 排队超时。第一轮启动尝试因本机 PostgreSQL 未运行，在校准前终止；此处只索引完成的独立实验目录。
- 三种子良性突发中，有门控时，成本隔离的 OLTP 按时率增益为 +33.0～+33.1 个百分点，OLAP 为 −16.7～−15.7。无一次实际风险/信任拒绝或影子触发，因子交互差值的几个百分点不是正向互补的证据。只关闭信任折扣使三种子 OLAP 按时率上升 2.9–4.2 点；历史攻击消融的反方向变化不与其合并。
- 良性突发中 Bouncer 基础/AA/HtU 的 OLTP 按时率为 61.0%/61.2%/60.6%，成功 P99 的逐种子均值分别为 23.7/294.6/110.8 ms；OLAP 按时率分别为 39.5%/38.5%/40.7%。覆盖拒绝使一部分请求可以排队，但成功 P99 和按时率未一起改善。逐种子分组保留在 CSV。

## 信任折扣 × 硬拒绝门

新增配对试验固定代价隔离、连接和超时。代理端在身份首次出现时设置初始信任（0.10 或 0.90）和身份桶（有令牌或第一次求值时为零）。之后沿用正常更新。状态按身份配对分配，四组使用相同状态表。旁路组评估并记录门控，继续入队且保留队列深度限制。独立种子 41 验证有令牌放行、空桶触发两条路径，正式结果只取 100/200/300 三个留出突发计划，共 12 次，14,964 个请求全部发送并通过逐条对账。

| 种子 | 开折扣且开门 | 开折扣且旁路 | 无折扣且开门 | 无折扣且旁路 | 交互（百分点） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 100 | 27.76% | 24.82% | 25.06% | 22.11% | 0.00 |
| 200 | 28.01% | 26.29% | 24.82% | 23.10% | 0.00 |
| 300 | 27.27% | 25.06% | 24.57% | 21.62% | −0.74 |

表中是 OLAP 按时完成率。各组 OLTP 都为 100%。有折扣时开门让 OLAP 每种子的队列中位数降低约 2.1–6.9 ms，但三种子最终完成率均值由 48.57% 降为 47.83%。这里的队列指标包含排队超时，仅对入队请求取中位数，两策略的入队人群可不同。触发的是身份桶，低优先反馈门没有触发。折扣开启/关闭时，开门组合实际分别拒绝 244/265 个 OLAP，旁路组合的影子计数为 245/261。每种子有六个相同的身份首条 OLAP 请求，关闭折扣使其由 H 转入 M，随后因空桶被拦下。该变化在两组日志的固定状态替代分带中也一致。

- [运行器](../analysis/benchmark_evidence_trust.py)、[四组逐种子数据](../results/evidence_trust_fixture_20261125/cells.csv)、[逐种子差值](../results/evidence_trust_fixture_20261125/paired_effects.csv)、[首请求分带和门控复核](../results/evidence_trust_fixture_20261125/first_request_check.json)。
- [E10 固定状态日志复核](evidence_trust_archive.md)含特征覆盖、舍入区间及无法从既有记录恢复的逐决策状态。当前同名 raw core 与论文 45.1% 所据主表汇总属于不同记录，保持分开。
- 攻击条件下的系统级因果证据仍需独立配对且外部条件一致的运行，同时报告合法业务按时率、恶意请求未分派率、完成的数据库工作。已有攻击归档用于核对评分环节，受控 TCP 试验用于核对门控与服务环节。

## 归档证据

- 攻击回复 [终态分解](../results/evidence_archive_attack.csv)、[数据库调用时间](../results/evidence_archive_db.csv)、[合法 OLTP/OLAP 最终率、按时率、成功 P99](../results/evidence_archive_legit.csv)；[口径与来源索引](../results/evidence_archive_index.json)、[分析器](../analysis/evidence_archive.py)。50/400 ms 为后置描述性阈值，不是旧运行配置。成功尾延迟只对成功请求，不衡量失败、排队丢失或未归档请求；数据库调用秒数也不是 CPU 使用量。发现 primary 和 revision 的同名原始分片不一致时仍单列，缺失派发证据不记为零。
- [CASA 队首诊断](../results/evidence_casa_diag.csv)、[可绕行队首示例](../results/evidence_casa_witnesses.json)、[时间线重建脚本](../analysis/evidence_casa_diag.py)：用完成边界上下界证明物理连接闲置时虚拟预算不许队首派发，以及仍有后继本可装入的更严格队首阻塞。8/16 虚拟槽与 FIFO 只按同轮同种子比较；两轮不合并。该实现是依据公开摘要的本地适配，非原版 CASA，也不是论文优越性证据。
- [E4/E5 派生 TCP 压力](e2e_pressure_runbook.md)单列：保留 E5 下本地 Spillway core 的普通 OLTP 100% 与 OLAP 21.5%（FIFO 100%、基础 Bouncer 99.2% OLAP）。它是读取型压力代理，不等同于攻击回放。
