# Spillway 良性 TCP 端到端实测：运行与证据

本页记录 [实验协议](e2e_benchmark_protocol.md) 的落地和 2026-11-24 正式实测。出现在 [论文第 12 页](main_e2e.pdf#page=12) 的表与既有 42 次进程内运行、E4/E5 攻击归档分别记账。

## 复跑

Windows PowerShell，从项目根目录运行。使用专用 PostgreSQL 16.11 实例（只绑定 `127.0.0.1:55439`），需要测试角色 `bench` 能连接数据库 `postgres` 且能读取现有 `spillway_live_sales`。脚本查验 360,000 个 ID 及确定性列值，所有测量连接只读、禁用并行查询；不重建或写入表。`--out` 指定一个新目录。

```powershell
$pg = "$PWD\tex-toolchain\live-postgres\pgsql\bin"
& "$pg\pg_isready.exe" -h 127.0.0.1 -p 55439
# 若专用实例未运行，再执行下一行：
# & "$pg\pg_ctl.exe" -D "$PWD\tex-toolchain\live-postgres\data-live" -l "$PWD\tex-toolchain\live-postgres\server-live.log" -o '-p 55439 -h 127.0.0.1' -w start
$env:PYTHONPATH = "$PWD\tex-toolchain\bench-python"
python -B analysis/e2e_admission_audit.py
python -B analysis/benchmark_e2e_admission.py --libpq "$pg\libpq.dll" --out results/e2e_admission_replay
python -B analysis/summarize_e2e_admission.py results/e2e_admission_replay
```

[运行入口](../analysis/benchmark_e2e_admission.py) 会先做功能检查：逐条验证点查和聚合的整个结果，并检查代理拒绝、排队超时、数据库语句超时和客户端超时。可加 `--smoke-only` 仅做该检查。正式测量使用独立客户端、[TCP 代理](../analysis/e2e_admission_proxy.py) 和 PostgreSQL 三个进程；校准可直连数据库，正式客户端不直连。客户端使用一个流水化 TCP/JSON Lines 连接，端到端时间从发送调用前取样，到全部响应字节读完为止；只有内容校验通过才计成功。代理的响应时间戳是完整响应帧交给 TCP transport 的时刻，不代表客户端已收到。libpq 往返含数据库处理、数据库协议和结果传输，不等同于数据库执行器的纯执行时间。不同进程的时间戳从不直接相减。

正式测量每组使用 8 个数据库执行槽、500 ms 排队超时、1.5 s 语句超时和 2.25 s 客户端硬超时；50/400 ms 是 OLTP/OLAP 服务目标，不是硬超时。独立种子 42 标定两类服务时间和训练行为模型；固定快照、规划器估算和参考参数后启动每组比较。Bouncer 的近期服务采样和 Spillway 的信任等属于策略在线状态，每次运行重置。每次运行按相同顺序预热数据库。每个种子的突发计划只压缩 OLAP 到达偏移，保留 ID、模板参数、身份和类别。每组所有策略共用一个计划并轮换执行顺序。单次运行若发送偏差大于 15 ms 或未发送的请求合计超过 1%，或请求对账失败，则同计划、同顺序整组重跑一次，保留首次产物。发完计划后代理继续排空队列，客户端继续接收并对账。

| 策略 | 实现说明 |
| --- | --- |
| FIFO | 按代理接收顺序调度。 |
| Cost-fair | 按虚拟完成标签调度，两类等权，使用校准的服务中位数作为开销；不同于归档中同名调度配置。 |
| Adaptive slots | CASA-inspired：每 100 ms 按排队估计工作量更新类别配额，每类保留至少一槽，空槽可借；不是 CASA 的完整复现。 |
| Bouncer adaptation | FIFO；以排队服务均值之和除以槽数估算等待，使用每类最多 128 个近期服务样本代替时间窗口直方图。预测的 P50/P90 分别超过半个/整个类目标时拒绝。 |
| Spillway core | 复用项目已有核心行为模型、信任更新、身份桶、低优先反馈门和三带调度器。模板规划器分数预先缓存；行为向量的异常分数批量更新，压力由代理槽占用估算，不读取数据库 CPU。 |

## 正式结果

2 场景 × 3 种子 × 5 策略 = **30 次正式运行、37,290 个计划请求**。六组成对运行首轮均通过。37,290 个请求均发送，未发现大于 15 ms 的发送偏差。结果逐条重算得到 **33,462 个校验成功、1,499 个准入拒绝、2,329 个排队超时**；正式运行无语句超时、客户端超时或其他错误。成功可能迟于类目标，因此成功率与按时完成率不是同一指标。

| 策略 | 稳态 OLTP | 稳态 OLAP | 突发 OLTP | 突发 OLAP |
| --- | ---: | ---: | ---: | ---: |
| FIFO | 100.0% | 100.0% | 46.5% | 43.8% |
| Cost-fair | 100.0% | 100.0% | 100.0% | 41.7% |
| CASA-inspired adaptive slots | 100.0% | 100.0% | 100.0% | 41.1% |
| Bouncer adaptation | 100.0% | 100.0% | 59.4% | 60.6% |
| Spillway core | 100.0% | 31.3% | 100.0% | 7.3% |

每格为 3 个种子的平均值。每个种子每策略各计划 840 次点查、403 次聚合。Spillway core 的聚合按时完成率逐种子范围为稳态 27.5–36.0%、突发 7.2–7.4%。突发中已完成的 Spillway 聚合请求，逐种子代理排队中位数为 497–498 ms，libpq 往返为 26–27 ms，libpq 返回到交付 TCP 响应为 2–3 ms。该分解说明在此本机负载下排队时间是主要差异，未估计跨主机或纯 DB 执行器时延。Spillway 记录到 H/M/L 三带，低反馈门仅检查 1 次且没有拒绝；身份桶和队列深度门也未造成拒绝。这里不据此宣称攻击缓解效果。

## 产物索引

- [配置与版本/源码指纹](../results/e2e_admission_20261124/manifest.json)、[校准样本](../results/e2e_admission_20261124/reference.json)、[成组运行清单](../results/e2e_admission_20261124/groups.json)。
- [逐种子结果、成功 P99 和相对 FIFO 的配对差值](../results/e2e_admission_20261124/paired.csv)、[均值、范围和代理阶段中位数](../results/e2e_admission_20261124/summary.json)、[功能检查对账](../results/e2e_admission_20261124/smoke/audit.json)。
- 每个场景与种子文件夹包含计划和各策略的配置、客户端/代理逐请求日志及验收结果。例如 [burst-200 计划](../results/e2e_admission_20261124/burst-200/plan.json)、[Spillway core 客户端日志](../results/e2e_admission_20261124/burst-200/1-spillway_core/client.json)、[代理日志](../results/e2e_admission_20261124/burst-200/1-spillway_core/proxy.json)、[对账](../results/e2e_admission_20261124/burst-200/1-spillway_core/audit.json)。
- [从原始日志复核并生成表格](../analysis/summarize_e2e_admission.py)、[论文表格源文件](e2e_admission_table.tex)、[论文源稿](main.tex)。
