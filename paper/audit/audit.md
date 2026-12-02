# `main.tex` 审计报告

- 被审文件：`paper/main.tex`（3380 words 正文，另有 `paper/tables.tex`、`paper/references.bib`）
- 对照标准：投稿要求 11 条
- 审计日期：2026-11-24

## 总览

| # | 要求 | 结论 | 关键问题 |
|---|---|---|---|
| 1 | 训练/验证/测试三集，验证调参、准确率图线、测试出表 | 部分符合 | 只对"离线分类阈值"做了三集划分；在线策略超参无验证 |
| 2 | ≥2 个数据集看泛化 | 符合（偏弱） | MySQL 只跑 E4/E5，单次运行，无消融 |
| 3 | 对比别人的完整方法 + 按模块消融 | **不符合（最严重）** | 对比全是自造变体，未复现任何已发表方法；消融只跑 E10 单次 |
| 4 | 方法起名 + 简称 | 符合 | "GuardSQL" 与开源 SQL 防火墙 GreenSQL 过于接近 |
| 5 | 摘要四段式 | 符合（写得好） | 数字选取有掩盖弱项的嫌疑 |
| 6 | 引言重"为什么"，相关工作重"别人做了什么、还缺什么" | 基本符合 | 引言缺贡献列表；相关工作遗漏了已有的 DB DoS 文献 |
| 7 | 方法段只放公式和参数，无数值、无引用 | 符合 | 方法段偏薄，结尾混入评测内容 |
| 8 | 先环境/数据集，后分析，末尾讨论不足 | 符合 | 建议局限性独立成 Threats to Validity |
| 9 | 结论一段 | 符合 | — |
| 10 | BibTeX 引用 | 符合 | 7 条 bib 条目从未被引用；PCA 基线无出处 |
| 11 | 附录放配置/补充实验/证明 | 符合 | 可再收一批被砍掉的结果 |

---

## 一、逐条详审

### 1. 三集划分（部分符合）

正文 §5 的做法是正确的：

- **训练**：benign-only 标定跑，为每个引擎拟合 Isolation Forest 与 normalizer（51,522 PostgreSQL / 51,079 MySQL 样本）
- **验证**：PostgreSQL E4 repeat `s02`，扫阈值最大化 balanced accuracy，平局按低 FPR、再按低 cutoff 打破
- **测试**：`s03`（另一个 E4 重复）、PostgreSQL E5、MySQL E4/E5，共 4 次运行，与验证集无请求记录重叠
- **图线**：`fig_validation_accuracy.pdf` 给出 accuracy / balanced accuracy 随 cutoff 变化
- **表格**：`tab:risk-test` 给出冻结阈值下的测试集指标

这一点比多数投稿规范，且正文主动披露 "The score audit is retrospective, including the choice to validate on E4"。

缺口：

1. **只有分类器阈值被验证过。** 策略主参数——$\theta_L=0.35$、$\theta_H=0.65$、$w_A=0.45/w_B=0.40/w_S=0.15$、$\rho_H=0.50/\rho_M=0.35$、$\phi=0.40$、$\theta_C=0.35$——在附录 "Core defaults" 里直接给出，**没有任何"如何选定"的说明**。审稿人必问。
2. **在线系统没有验证集。** 所有在线 DR/FPR/SQR 都是单次运行（E10 除外，3 个种子）。`results/confidence_intervals.csv` 绝大多数行 `n=1`、无 std，这张表目前无法支撑统计结论。
3. E4 是低成本洪水场景，用它选阈值是高风险选择：向 E5 高成本场景的迁移直接失败（见第三部分第 2 条）。

**建议**：补一小节说明策略超参的选择依据（哪怕只是"在验证跑上做粗网格 + 冻结"），并把主要结果扩展到 ≥3 种子。

### 2. 泛化性（符合但偏弱）

- 两个引擎：PostgreSQL 16.15（TPC-H 3.3 GB + 事务表）与 MySQL 8.0.46（8 表、约 561 MB CSV 的商事 schema）。
- MySQL 侧只有 **E4/E5 各一次运行**，没有 MySQL 上的消融，没有 E7/E10，没有种子重复。
- 正文自己承认 "supports adapter reuse and limited cross-workload evidence"——诚实，但不足以支撑标题级的"泛化"主张。
- 另一处不一致：§5 说"424 identities"，而 E14 扫描用 $N=200/500/1000$，正文未解释两者关系。

**建议**：补 MySQL 的 E7 或 E10；解释 424 与 E14 的 $N$ 的关系。

### 3. 对比与消融（最大短板）

**对比**：

- **没有任何已发表的完整方法被实际对比。** `xu2024`（Bouncer）、`zeyl2024casa`（CASA）、`wu2025`（SafeLoad）、`wu2025multiresource` 都只在 Related Work 出现一句，实验里完全不出现。
- `tab:strong_baselines` 四行中三行（Cost-rate / Cost-fair / Cost-anomaly）是自造策略，§5 对其定义只有一句 "meter predicted cost, isolate capacity by cost, or combine a cost budget with anomaly scoring"，**无法复现**。
- **术语前后不一致**：Table 1 列名 "Cost-aware"，Table 2 是 "Cost-rate / Cost-fair / Cost-anomaly"，摘要说 "cost-aware shedding"，§5 又说 "Additional reference policies..."。读者无法把名字对上。
- 唯一算"别人的方法"的是 Isolation Forest + PCA 重建，但 **PCA 基线在 bib 里没有任何出处**。

**消融**：结构是对的——逐个移除 trust discount / allowance / feedback / cost isolation，外加 "Allowance only" 作为换策略对照，完全符合"移除模块或换策略"的要求。问题在于：

- 只跑 E10，且是单次运行。
- "Without cost isolation" 一行 DR 从 0.273 跳到 0.845、FPR 从 0.005 跳到 0.070、P99 从 0.310 s 跳到 12.675 s，这种量级的变化用单次运行支撑太薄。

**建议**：至少复现一个已发表方法（CASA 的 class-based slot 分配最接近、也最容易实现）；统一定义三个自造基线并给出伪代码；消融扩到多种子、至少覆盖 E4 与 E10。

### 4. 命名（符合）

`GuardSQL: Trust- and Cost-Aware Admission Control for Database Query Flooding`，有名字、有副标题、有 running title，结构规范。

风险点：**GreenSQL** 是知名的开源数据库防火墙，拼写与发音高度相似，检索时容易撞车。另外名字本身没有体现 "cost / trust" 两个卖点。可接受，但若要改，越早越好。

### 5. 摘要（符合，但数字有风险）

四段齐全、顺序正确：

1. **背景**：Query flooding 耗尽执行槽，延迟 OLTP/OLAP 工作
2. **不足**："Request-rate limits overlook the work imposed by costly queries, while anomaly-only policies can reject legitimate reports with unusual access patterns."
3. **方法**：融合 planner cost / query semantics / identity behavior / system pressure，trust 折扣异常分，按风险与代价分级分配槽位，低优先级队列加 per-identity allowance
4. **指标**：82.72% DR @ 0.15% FPR；84.05% vs 14.79% 分析型完成率；MySQL 99.72%/99.56% 总体、29.79%/11.94% 分析型

问题：

- **82.72% 是 E4–E10 的算术平均，其中 E10 只有 27.3%。** §7 承认了，但摘要把均值放在最显眼位置；审稿人翻到 `tab:mitigation` 会立刻发现落差。建议改为区间或中位数，例如 "0.77–0.99 on six scenarios, 0.27 on the adaptive attacker"。
- 摘要**没有提 0.64 ms 的额外开销**——这是工程类审稿人最想看的正面数字，浪费了。
- `\fprProp` 写 0.0015，但 `tab:mitigation` 七行 FPR 的均值是 0.0014，需核对原始精度。

### 6. 引言与相关工作（基本符合）

分工基本清楚：

- §1 讲"为什么"：限流看不见查询代价、纯异常会误杀正常报表、代价剪枝会牺牲分析型负载
- §2 讲"别人做了什么、还缺什么"：三段分别覆盖应用/数据库异常检测、资源感知准入、查询代价估计，每段结尾都指向"仍未解决的问题"

重复只有一处：§1 第 1 段与 §2 第 1 段都在说"昂贵报表可能合法"，可删引言那句。

真正的问题是**引言没有贡献列表**。§1 结尾是 "Our evaluation measures mitigation, legitimate completion by cost class, and tail latency..."，读起来像摘要，不像贡献。建议改成 3 条 bullet：

1. 首个把 planner cost + identity trust + system pressure 联合用于数据库准入的机制；
2. trust-discounted risk 的单调性与 allowance 上界（公式已有，正好用）；
3. PostgreSQL/MySQL 双引擎评估 + 离线阈值跨负载迁移的负面结果。

另外，相关工作**漏掉了自己 bib 里的文献**：`peng2007`（DDoS 综述）与 `kul2021`（insider attack 复杂度）从未被引用，而这两篇恰恰是"数据库层 DoS"最相关的背景，放在 §2 第一段非常合适。

### 7. 方法（符合，但偏薄）

**确认干净**：§4 全段**没有任何数值字面量，也没有任何 `\cite`**，只引用了一个 appendix 交叉引用（允许）。这一条完全达标。

但"方法是最重要的"精神没达到：

- §4 只有约 1.3 页，**没有算法伪代码**。准入决策流程（算 $R(q)$ → 定带 → 扣 token → 反馈门 → 派发）完全适合写成 Algorithm 1，是最省页数、最能体现"这是你的方法"的做法。
- **图 1 是手画的**：用 `tabular` + `\fbox` 拼的框图，而 `figures/fig_architecture_svg.pdf` 就在目录里**未被使用**。
- **`fig:arch` 全文没有任何 `\ref`**——一张没被正文引用的图。
- §4 结尾 "The evaluation also considers an extended configuration..." 是评测内容混进方法段，应移走。

### 8. 结构与局限（符合）

§5 顺序正确：平台（40 核 / 62 GB / 16 backend）→ 数据集 → 三集划分 → 基线 → 指标定义 → 结果 → 讨论。

不足：

- **各场景的测量时长、warm-up 长度、超时阈值都没写**，不可复现。
- §7 Discussion 只有两段，建议拆成 Threats to validity 四条：构造性（合成负载）、内部（单次运行）、外部（两个引擎、424 identity）、结论（均值掩盖 E10）。

### 9. 结论（符合）

一段 5 句，已限定 "in the measured workloads"，并点明 MySQL、离线高成本召回损失、identity-pool 扫描三处收益收窄。可加半句 future work（如跨引擎自适应阈值）。

### 10. 引用（符合，但有垃圾条目）

`\bibliographystyle{splncs04}` + `\bibtex`，符合 LNCS/DASFAA 要求，数字式引用 `[1]`，风格正确。

问题：

- **26 条 bib 中 7 条从未被引用**：`kul2021`、`peng2007`、`lin2025`、`schmidt2026querybrew`、`li2024nl2sql`、`salihoglu2026ceg`、`kakkar2025aero`。
- 其中 `schmidt2026querybrew`（PVLDB 19(12), 2026）与 `salihoglu2026ceg`（CACM 69(2), 2026）是未来刊期，留在 bib 里有被质疑"凑数"的风险，建议删除或真正用上。
- 必须补的引用：PCA 重建基线的方法出处、TPC-C（OLTP 侧）、以及在实验里真正对比的 CASA/Bouncer。

### 11. 附录（符合）

现有内容：Core defaults（全部参数值）、trust 单调性与 allowance 上界的两个证明、trust 折扣敏感性（0 / 0.5 / 1）、artifacts 说明。结构很好。

建议再塞入：E1–E3 无攻击对照的完整数据、每场景完整表格、种子方差、extended config 的参数表。

---

## 二、11 条之外、但会导致拒稿的问题

### 1. E1–E3 对照从头到尾没有数字

§5 说 "E1--E3 provide benign service controls"，但全文没有任何一张表出现 E1/E2/E3。而 `results/summary_primary.csv` 里明明有（`E1_oltp__none`：16,498 条合法请求、SQR 1.0、P99 2.58 s）。无攻击场景下的 FPR/SQR 是证明"不误伤"的关键证据，白白丢掉。

### 2. §6.3 藏了一个对自己不利的结果

GuardSQL 自己的 risk score 在 PostgreSQL E5 上 balanced accuracy 只有 **0.503**，而底层 Isolation Forest 原始分是 0.783；MySQL E5 是 0.546 vs 0.897。也就是说在**高成本**洪水上，提出的分数**不如直接用它依赖的检测器**。

正文用一句 "the queueing policy and deadlines, which the offline classifier does not use" 带过。这必须在 Discussion 里正面讨论，否则读起来像避重就轻。可行解法：说明 $R(q)$ 的设计目标是在线分带而非离线二分类，并补一个"仅用 $R(q)$ 做二分类"的对照实验。

（原因也可解释：$A(q)$ 只来自异常检测器，cost 仅通过 $B_u$ 的 $c_u$ 项进入；在高成本洪水中异常分本身区分度低。）

### 3. 信任机制可被利用，但没有评估

"先养信任再攻击"（low-and-slow + trust building）是 trust-based 方案的经典攻击面。E10 只是"rotating identities"，不是 "trust poisoning"。建议新增一个场景，或至少在 limitations 里点名。

### 4. P99 数字对不上

正文说 E4 的 GuardSQL P99 是 0.279 s，但 `results/confidence_intervals.csv` 里 `E4_lowcost__proposed` 的 P99 是 435.8 ms。可能是 pooled vs per-class 的口径差异，但需要核对并在表里明确口径。

### 5. 表格风格不统一

`tables.tex` 中 fairness / strong_baselines / portability / mitigation 用 `\hline`，ablation / risk-test 用 `booktabs`。同一篇论文应统一用 booktabs。

### 6. 数字宏是手抄的

`\drProp` 等 macro 的注释声称可从 `results/summary_primary.csv` 重导出，但实际是硬编码。项目里已有 `analysis/key_numbers.py`，建议改为生成 `numbers.tex` 再 `\input`，避免正文与 CSV 漂移（上面 FPR 0.0015 vs 0.0014 就是漂移迹象）。

---

## 三、修复优先级

### P0 — 不做大概率被拒

1. 补一个已发表方法的实际对比（最低成本：复现 CASA 的 class-based slot 分配；或在 Table 2 增加一行有出处的组合并注明来源）。
2. 主要结果与消融从单次运行扩到 ≥3 种子，报告均值 ± std（`confidence_intervals.csv` 框架已有，只是 $n=1$）。
3. 摘要不要用 82.72% 的均值掩盖 E10 的 0.273。
4. 正面讨论 "E5 上离线分数弱于 IF" 这件事。

### P1 — 应该做

5. 补 E1–E3 对照表。
6. 引言加 3 条贡献 bullet。
7. 方法段加 Algorithm 1，换用 `fig_architecture_svg.pdf`，正文引用 `fig:arch`。
8. 统一表格风格；删掉 7 条未引用 bib；补 PCA 出处。
9. 写清测量时长、超时值、warm-up。

### P2 — 可选

10. 考虑改名避开 GreenSQL。
11. 摘要加入 0.64 ms 开销。
12. MySQL 补 E7 或 E10。

---

## 四、可直接开工的低风险改动

1. 引言贡献列表（纯文本）
2. 摘要改写（去均值、加开销）
3. `tables.tex` 统一切 booktabs
4. `references.bib` 删除未引用条目、补 PCA/TPC-C
5. 第 4 节结尾那句话移到第 6 节
6. 把 `figures/fig_architecture_svg.pdf` 接进 `fig:arch` 并在正文引用
