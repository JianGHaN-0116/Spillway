# `main.tex` 审计报告 v2

- 被审文件：`paper/main.tex`（改动于 12:30）、`paper/tables.tex`、`paper/numbers.tex`、`paper/references.bib`
- 对照标准：投稿要求 11 条
- 复核数据：`results/summary_primary.csv`、`results/paper_repeats.csv`
- 构建结果：**14 页，EXIT=0，无未定义引用、无 LaTeX Warning**；仅有 1 处 Underfull vbox（main.tex:420）和 1 处 bbl 的 underfull hbox，可忽略
- 审计日期：2026-11-24

---

## 零、本轮修订核实

| v1 问题 | 状态 | 证据 |
|---|---|---|
| 摘要用 82.72% 均值掩盖 E10 | **已修** | 改为 "77.1%–98.5% across six scenarios" + 单列 27.3% |
| 摘要未提开销 | **已修** | 加入 0.64 ms |
| E5 离线弱于 IF 被藏起来 | **已修** | 新增 Discussion "Offline score transfer" 段，摘要也点明 |
| 引言无贡献列表 | **已修** | 三条 itemize（main.tex:99–109） |
| 相关工作漏引 DB DoS 文献 | **已修** | peng2007、kul2021 已引入（main.tex:116–117） |
| 方法无伪代码 | **已修** | Algorithm 1（main.tex:272–294） |
| 架构图是手画的、且未被引用 | **已修** | 换成 `fig_architecture_svg.pdf`，并在 main.tex:179 引用 |
| 方法段结尾混入评测内容 | **已修** | 原句已删 |
| E1–E3 无数字 | **已修** | 新增 Table `tab:benign` |
| 主结果单次运行 | **部分修复** | 5 个场景 × 3 种子，Table `tab:seed-repeats` |
| 消融单次运行 | **未修**（已在正文承认） | 仍为 E10 单次 |
| PCA 基线无出处 | **已修** | jackson1979pca |
| 表格风格不统一 | **已修** | 全部改用 booktabs |
| 数字手抄 | **已修** | `numbers.tex` 由 `analysis/paper_numbers.py` 生成 |
| 测量窗口/超时缺失 | **已修** | main.tex:307–312 |
| 424 与 E14 的 N 不一致 | **已修** | main.tex:469–470 说明 N 只计攻击身份 |
| P99 278.6 vs 435.8 矛盾 | **已修** | Appendix Artifacts 解释为不同 trace |
| 未引用 bib 条目 | **已修** | 22 条全部被引用 |
| 局限未独立 | **已修** | §7 改名 "Discussion and Threats to Validity" |
| 无已发表准入系统对比 | **未修**（已在正文承认） | 仍是最大风险 |
| 命名撞 GreenSQL | **未修** | — |

净效果：文档层面的问题基本清干净了。剩下的问题从"写作"转到了"数据能不能支撑结论"。

---

## 一、11 条逐项复审

| # | 要求 | v1 | v2 | 说明 |
|---|---|---|---|---|
| 1 | 三集划分 | 部分符合 | **部分符合** | 诚实披露了"无在线验证集"，但没有补 |
| 2 | ≥2 数据集 | 符合（偏弱） | **符合（偏弱）** | 未变 |
| 3 | 对比 + 消融 | 不符合 | **仍不符合** | 消融仍单次，仍无已发表方法 |
| 4 | 命名 | 符合 | **符合** | 未改名 |
| 5 | 摘要四段 | 符合 | **符合（优）** | 现在很诚实 |
| 6 | 引言/相关工作分工 | 基本符合 | **符合** | 贡献列表补上后完整 |
| 7 | 方法只有公式参数 | 符合 | **符合** | 算法加入后更饱满，仍零数值零引用 |
| 8 | 先环境后分析 | 符合 | **符合** | 补充了窗口与超时 |
| 9 | 结论一段 | 符合 | **符合** | — |
| 10 | BibTeX | 符合 | **符合** | 22 条全部被引用 |
| 11 | 附录 | 符合 | **符合** | 新增 E1–E3 表和 revision baselines 定义 |

### 1. 三集划分（部分符合）

现在 §5 明确写了：

> "We have no separate online validation split or recorded joint search for these defaults."（main.tex:352–353）

这是加分项——主动披露比藏着好。但它仍是**未解决的方法论缺口**：所有在线策略参数（$\theta_L,\theta_H,\theta_C,\rho,\phi,w_A,w_B,w_S$）都没有验证集支撑。审稿人读到这里会问"那这些数是怎么来的"。

**建议**：哪怕补一段"在 E1/E2 良性跑 + E4 验证跑上做过粗网格，冻结后未再调整"，也比现在的空白好。若确实没有记录，就明确写"chosen from pilot runs on the calibration host and frozen before the archived runs"，给一个可核查的说法。

### 2. 泛化性（符合但偏弱）

未变。MySQL 仍只有 E4/E5 各一次，无重复、无消融。正文已诚实限定（main.tex:448–452、521–524）。

### 3. 对比与消融（仍不符合，最大风险）

**对比**：`tab:strong_baselines` 仍是 4 行，其中 3 行是自造策略。现在已经定义了（Appendix "Revision baselines", main.tex:592–603），可复现性大幅提升——这一条本身做得不错。但**仍没有任何已发表准入系统的实测**。§5 的辩护是：

> "Published anomaly algorithms are used as components; the online policies run through our common proxy."（main.tex:347–348）

这句话只回答了"为什么 IF/PCA 用你的代理跑"，没回答"为什么不跟 CASA/Bouncer 比"。

**消融**：结构依然正确（四个模块移除 + 一个换策略），但仍是 E10 单次。现在正文有了重复实验框架（`paper_repeats.py`），把消融跑成 3 种子是**成本最低、收益最高**的一项改动。

### 4. 命名（符合，风险未消）

"GuardSQL" 与开源数据库防火墙 **GreenSQL** 仍然高度相似。DASFAA 的审稿人未必知道 GreenSQL，但检索时会撞。若还想改，现在是最后窗口。

### 5. 摘要（符合，本轮写得最好）

四段齐全，且现在把负面结果写进了摘要：

> "An offline cutoff selected on low-cost traffic yields lower high-cost flood recall than the underlying Isolation Forest."（main.tex:66–67）

这在投稿里很少见，是加分项。

两处小瑕疵：

- "analytical completion is 29.79% and 11.94%"（main.tex:65）与 Table `tab:portability` 的 0.298/0.119 精度不一致，看起来像从别处抄来的两位小数。
- "mitigation ranges from 77.1% to 98.5% across six scenarios" 取自**主档案单次运行**；而重复实验给出的 E6 是 76.8%、E7 是 98.6%。两个档案给出的区间略有出入，见第三部分 N3。

### 6. 引言与相关工作（符合）

三条贡献（main.tex:99–109）写得具体，且第 2 条直接对应附录的证明，第 3 条对应负面结果——这是好写法。

相关工作的三段分工清晰，新引入的 peng2007/kul2021 补上了数据库层 DoS 的背景。仍缺：

- 排队/公平调度（WFQ、优先级队列）的经典文献——你用了 per-class 预留和 borrowing，这是有渊源的；
- "query flooding" 这个词本身在文献里的用法出处。

### 7. 方法（符合）

§4（main.tex:172–294）依然**零数值、零 `\cite`**，只有一个 appendix 交叉引用。Algorithm 1 加进来后，方法段从"公式堆叠"变成了"可执行的流程"，这是本轮质量提升最大的一处。

小问题：Algorithm 1 是用 `figure` + `\fbox` + `minipage` + 手工 `\newcounter` 实现的。编译没问题，但它：

- 本质是浮动图，会参与图的浮动顺序，`[!ht]` 允许它插在正文中间；
- 若最终要用 LNCS 常见的 `algorithm`/`algorithmic` 排版，需要重做。

不影响评审，但影响观感。

### 8. 结构与局限（符合）

§5 现在有测量窗口（15–90 s / 30–90 s）、攻击起始时刻（25 s）、排队上限（40 s）、语句超时（60 s）——可复现性补齐了。

§7 "Discussion and Threats to Validity"（main.tex:503–529）三条：timeout 与 DR 的混淆、离线分数迁移失败、范围与不确定性（含 trust 累积未被评估）。这一节现在写得比多数投稿扎实。

### 9. 结论（符合）

一段五句，限定在 "in the measured workloads"。可以加半句 future work。

### 10. 引用（符合）

22 条 bib，全部被引用，无未来刊期的垃圾条目。`splncs04` + 数字引用，符合 LNCS/DASFAA。

仍缺：TPC-C（正文已正确回避，说没有证据，这是对的）、排队调度经典文献。

### 11. 附录（符合）

新增内容：E1–E3 对照表、revision baselines 的完整定义、P99 口径说明、脚本名。这是很负责任的附录。

---

## 二、新发现的问题（由新数据暴露）

以下全部基于 `results/summary_primary.csv` 与 `results/paper_repeats.csv` 的原始行。

### N1【严重】分析型延迟从未报告，而真实值是 40–46 秒

全文没有任何地方报告 analytical P99。原始数据：

| 场景 | 整体 P99 | **分析型 P99** | 分析型 SQR |
|---|---|---|---|
| E4 | 278.6 ms | **5,755 ms** | 1.000 |
| E5 | 27.2 ms | **45,609 ms** | 0.560 |
| E6 | 27.0 ms | **41,186 ms** | 0.642 |
| E7 | 3,693 ms | **7,256 ms** | 1.000 |
| E8 | 410 ms | **6,965 ms** | 1.000 |
| E10 | 310 ms | **44,969 ms** | 0.451 |

§5 说代理最多允许 40 s 排队（main.tex:310），所以 E5/E6/E10 的"分析型完成率 0.56/0.64/0.45"**几乎全部是在接近超时上限时才完成的**。

正文与摘要的核心卖点之一是"对比 cost-based shedding，分析型完成率 84.05% vs 14.79%"。但如果在 84% 里，E5 的那部分平均等了 40 秒，这个对比的含义就变了：你不是更好地服务了分析查询，而是把它们排到了超时边缘。

审稿人拿到代码或补充材料后一定会算出来。**必须主动报告**：在 `tab:fairness` 里加一列 `hi` P99，或在 §6.2 加一句 "analytical requests that complete do so after up to 45 s of queueing in E5"。主动写出来是强度，被审稿人翻出来是致命伤。

### N2【严重】分析型样本量只有 68–120 条

`n_costly` 实际值：E4 = 119/119/120，E5 = 77/88/74，E6 = 72/78/68，E7 = 119/120/119，E10 = 113/110/109。

E5 重复实验的 ±0.121 标准差就来自 74–88 个样本。用 ~80 个样本的完成率去支撑"analytical SQR"这一整条结论，统计基础很薄。

**建议**：在 `tab:seed-repeats` 加一列 `n_hi`，或至少在 §5 说明 "the analytical class contains about 100 requests per run, so analytical SQR estimates carry roughly ±0.10 sampling error"。写出来反而显得严谨。

### N3【中】两个档案混用，同一指标给出不同数字

- `tab:fairness`（主档案，单次）E5 分析型 SQR = **0.560**
- `tab:seed-repeats`（重复档案，3 种子均值）E5 分析型 SQR = **0.475 ± 0.121**

两者差 8.5 个百分点。摘要的 84.05% 用的是主档案（E4–E8 单次），但重复档案已经存在。类似地，摘要的 DR 区间 77.1–98.5 也来自主档案。

**建议**：在 §5 加一句"Table X reports the primary archived run; Table Y reports a separate repeat archive; the two were collected on the same host at different times."。否则读者会以为其中一个是错的。

### N4【中】重复表只覆盖 5 个场景，但措辞像是全部

`tab:seed-repeats` 的 caption 是 "archived PostgreSQL repeats with three seeds per scenario"，§6.1 写 "three core-policy runs per scenario"。实际只有 E4/E5/E6/E7/E10，**没有 E8 和 E9**。

**建议**：caption 改成 "for five scenarios (E4, E5, E6, E7, E10)"。

### N5【中】E10 的 P99 标准差大于均值

`tab:seed-repeats` E10 行：P99 = **1.681 ± 2.172 s**。标准差比均值大 29%。三行原始值 543 / 4,186 / 314 ms，分布极端偏斜。

现在正文只说了 range（0.314–4.186 s），但表里的 ±2.172 会先被看到，读起来像"这个方法不稳定"。

**建议**：该行改为报中位数与范围（`0.543 [0.314–4.186]`），或加脚注说明三种子分布偏斜。

### N6【中】E7 有 3.7–4.5 秒的隐藏尾延迟，全文未提

`tab:fairness` 里 E7 的分析型和事务型 SQR 都是 1.000，看起来完美。但原始 P99：

- 主档案 E7：**3,693 ms**
- 重复档案 E7：**4,483 ± 869 ms**

对比 E4 的 279 ms，E7 的尾延迟高了 13 倍。E7 是 semantic repetition 攻击——所有请求都"完成"了，但排队严重。正文 §6.1 只说 "E7 reaches DR 0.99 almost entirely by active rejection"，完全没提延迟。

这是"高 SQR 掩盖高延迟"的典型例子，而论文自己一直在强调"聚合指标会掩盖损失"。

### N7【中】良性对照暴露了真实开销，但被埋在附录

原始数据：

| 场景 | 指标 | FIFO | GuardSQL | 变化 |
|---|---|---|---|---|
| E1 OLTP | P50 | 1.58 ms | 1.86 ms | +18% |
| E1 OLTP | P95 | 2.31 ms | 4.74 ms | +105% |
| **E1 OLTP** | **P99** | **2.58 ms** | **24.83 ms** | **+862%** |
| E2 OLAP | P50 | 770 ms | 1,133 ms | **+47%** |
| E3 burst | P95 | 6.10 ms | 19.25 ms | +215% |
| E3 burst | P99 | 25.92 ms | 35.29 ms | +36% |

附录只说了一句 "GuardSQL increases pooled P99 on the OLTP and burst controls"（main.tex:589–590），**没有给数字，也没提 E2 的 47% 中位数回归**。

摘要只报 "0.64 ms at median"，而 E1 的 P99 是 24.83 ms——相差 39 倍。审稿人不会认为是矛盾（不同分位数），但会认为摘要在挑好看的数。

**建议**：在 §6.6 把 E1/E2/E3 的三行直接写出来，说明"中位开销小、尾部开销大，且 OLAP 中位延迟在良性负载下上升 47%"。这是诚实且专业的处理。

### N8【低】良性对照漏掉了最有利于你的那一行

`summary_primary.csv` 里 E3 burst 还有 `E3_burst__anomaly`：SQR 0.971、FPR 0.029。也就是说**在完全无攻击的突发负载下，纯异常检测误杀了 2.9% 的合法请求，而 GuardSQL 是 0**。

这是直接支持你"anomaly-only 会误杀正常流量"论点的证据，却只放了 FIFO 和 GuardSQL 两行。

**建议**：`tab:benign` 增加 QPS 与 anomaly 两行。

### N9【低】E1 两个策略的请求数不同（16498 vs 16499）

`tab:benign` 里 E1 FIFO = 16498、GuardSQL = 16499。同一脚本负载出现 1 条差异，说明两次运行并非同一 trace。表格 caption 只说 "Each row represents one run"，没说来自不同 trace。

**建议**：caption 加一句 "Rows are separate runs; arrival counts differ by trace."。

### N10【低】§6.1 仍以 0.8272 的七场景均值起头

main.tex:382–383： "Across the primary E4–E10 runs, mean DR is 0.8272"。摘要已经改好了，正文这句话仍然是"含 E10 的均值"。虽然没有错（已注明 E4–E10），但和摘要的 77.1–98.5 口径不统一。可改为"E4–E9 mean DR is 0.919; E10 is 0.273"。

### N11【低】Algorithm 1 的排版实现

用 `figure` + `\fbox` 实现算法块。编译通过、编号正确，但它会占用图的浮动位置，且 `[!ht]` 可能让它落在正文中间。不影响评审，但如果之后要转 camera-ready，建议换成 `algorithm` 环境。

### N12【低】main.tex:420 的 Underfull vbox

`warning: main.tex:420: Underfull \vbox (badness 10000) while \output is active`。这是 `\fairnesstable` 与 `\strongbaselinestable` 两张宽表连续插入导致的空白页/大间隙。14 页还有余量，可以接受，但值得看一眼 PDF 那一页是不是有明显空洞。

---

## 三、仍未解决（与 v1 相同）

1. **没有已发表准入系统的实测对比。** 这是唯一一条"不做就可能被拒"的。14 页还有 2 页余量，够加一张对比表。
2. **消融只有 E10 单次。** 现在有了重复框架，补 3 种子成本很低。
3. **MySQL 只有两个场景。** 可以在 limitations 里更明确地写"adapter reuse, not cross-engine generalization"（现在已经接近这个措辞）。
4. **在线超参无验证集。** 已披露，但没补。
5. **trust 累积攻击（先养信任再攻击）未被评估。** 已在 Discussion 点名，属于可接受的披露。
6. **命名撞 GreenSQL。** 未处理。

---

## 四、修复优先级

### P0 — 投稿前必须做

1. **报告分析型 P99**（N1）。这是新发现里最致命的一条：不写出来，审稿人自己算出来后对"分析型完成率"这一整条结论的信任会崩塌。加一列或加一段即可。
2. **补一个已发表方法的实测对比**。复现 CASA 的 class-based slot 分配是最省力的选择。
3. **E4/E10 消融扩到 3 种子**（框架已有）。

### P1 — 强烈建议

4. 在重复表里加 `n_hi`，并在 §5 说明分析型样本量约 100（N2）。
5. 说明两个档案的来源，消除 0.560 vs 0.475 的表面矛盾（N3）。
6. 重复表 caption 改为 "five scenarios"（N4）。
7. E10 的 P99 改用中位数+范围（N5）。
8. 在 §6.1 提一句 E7 的 3.7 s 尾延迟（N6）。
9. 在 §6.6 给出 E1/E2/E3 的具体开销数字，包括 E2 的 +47% 中位延迟（N7）。

### P2 — 可选

10. `tab:benign` 增加 QPS 与 anomaly 两行（N8）。
11. 统一摘要与表格的小数位（N9 相关）。
12. §6.1 的均值改为 E4–E9 均值 + E10 单列（N10）。
13. 考虑改名（GreenSQL）。
14. Algorithm 1 换成 `algorithm` 环境（N11）。

---

## 五、结论

这一轮把 v1 里所有"写作与规范"类问题基本清干净了：摘要诚实、贡献明确、方法有算法、消融结构正确、附录完整、构建干净、14 页有余量。

现在的问题全部集中在**数据呈现的完整性**上。最值得注意的是 N1：论文最核心的服务质量指标（分析型完成率）在数据库里对应的延迟是 40–46 秒，而全文没有报告。这不是造假——数据一直都在 `summary_primary.csv` 里——而是选择性呈现。审稿人一旦发现，"84.05% vs 14.79%"这个卖点的说服力会大打折扣。

补上 N1，再补一个已发表方法的对比，这篇的完成度就足够了。
