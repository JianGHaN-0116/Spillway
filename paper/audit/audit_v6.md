# `main.tex` 审计报告 v6

- 被审文件：`paper/main.tex`（16:38）、`paper/tables.tex`、`paper/numbers.tex`、`paper/references.bib`
- 复核数据：`results/summary_primary.csv`、`results/summary.csv`、`results/summary_mysql.csv`、`results/paper_repeats.csv`
- 构建：**15 页，EXIT=0，无 LaTeX Warning，无 Overfull/Underfull 正文警告**
- 页数上限 **16 页（全 PDF 含参考文献）**，当前 15 页，余量 ≤ 1 页
- 审计日期：2026-11-24

---

## 零、本轮修订核实

| v5 问题 | 状态 | 证据 |
|---|---|---|
| X1 附录内容内联后冗长 | **已修** | 证明压缩为 `\paragraph{Trust monotonicity.}`（4 行）与 `\paragraph{Allowance bound.}`（8 行）；参数段与 Metrics 拆开 |
| X2 "Extended controller" 残留 6 处 | **已修** | `tables.tex:98,120` 改为 `Extended \sys`；正文 main.tex:482 "Extended \sys reaches"；图 5 caption main.tex:543 "extended \sys" |
| X3 §5 "Online configuration" 吞并指标定义 | **已修** | 新增独立 `\paragraph{Metrics.}`（main.tex:386） |
| X4 §4 标题硬编码 "Spillway Design" | **已修** | 改为 `\section{\texorpdfstring{\sys}{Spillway} Design}`，同时修正 PDF 书签 |
| X5 表头两处硬编码 | **已修** | `tab:fairness` 用 `\textbf{\sys}`；`tab:published-baselines` 末行 `\sys (proposed)` |
| X7 浮动体 16 个偏多 | **部分修** | `tab:portability` 并入 `tab:shared-scenarios` 并新增 Cost-fair 行；表数仍为 10，但信息密度提高 |
| X8 §5 段落过多 | **已修** | "Run archives" 与 "Run artifacts" 合并为一段 |

数据核对：`tab:fairness` 的 7 场景 × 6 策略共 84 个完成率与 `summary_primary.csv` 的 `cheap_SQR`/`costly_SQR` **逐项吻合**；`tab:shared-scenarios` 的 10 行与 `summary_primary.csv` / `summary.csv` / `summary_mysql.csv` 的 DR、FPR、SQR、hiSQR、P99、n_A、n_hi **全部一致**。

---

## 一、11 条逐项复审

| # | 要求 | v5 | v6 | 说明 |
|---|---|---|---|---|
| 1 | 三集划分 | 部分符合 | **部分符合** | 在线超参无验证集，已披露 |
| 2 | ≥2 数据集 | 符合（偏弱） | **符合（偏弱）** | MySQL 两场景，已披露 |
| 3 | 对比别人的完整方法 + 模块消融 | 部分符合 | **部分符合（有推进）** | 新增 Cost-fair 实测行；仍无已发表系统实测；消融仍单次 |
| 4 | 起名 + 简称 | 符合 | **符合** | — |
| 5 | 摘要四段 | 符合 | **符合** | — |
| 6 | 引言/相关工作分工 | 符合 | **符合** | — |
| 7 | 方法只有公式参数、无数值无引用 | 符合 | **符合** | 复核 §4 全文仍无外部数值与 `\cite` |
| 8 | 先环境后分析 | 符合 | **符合** | — |
| 9 | 结论一段 | 符合 | **符合** | — |
| 10 | BibTeX | 符合 | **符合** | 22 条全部被引用 |
| 11 | 附录 | 不适用 | **不适用** | 16 页上限下不可行，已正确处理 |

---

## 二、新发现的问题

### Y1【重要】MySQL 分析型到达数相差一倍，且正文未披露

`tab:shared-scenarios` 首次把 $n_{\rm hi}$（合法分析型到达数）列了出来，于是暴露出：

| 引擎/场景 | Shedding $n_{\rm hi}$ | \sys $n_{\rm hi}$ | 比值 |
|---|---|---|---|
| PostgreSQL E4 | 119 | 119 | 1.00 |
| PostgreSQL E5 | 119 | 91 | 0.76 |
| **MySQL E4** | **91** | **47** | **0.52** |
| **MySQL E5** | **118** | **67** | **0.57** |

同一场景、同一合法负载（`n_legit` 分别为 12234 vs 12309、13318 vs 13265，差异 <1%），但分析型到达数差了近一半。这说明**分析型的 cheap/costly 划分在两个 run 之间不一致**，而不是负载总量不同。

后果：§6.4 的两处核心对比是在**不同分母**上算的：

- MySQL E4：0.298 × 47 ≈ **14 个** vs 0.011 × 91 ≈ **1 个**
- MySQL E5：0.119 × 67 ≈ **8 个** vs 0.025 × 118 ≈ **3 个**

绝对完成数（14 vs 1、8 vs 3）的方向与结论一致，甚至更强；但正文只写比值，读者会以为分母相同。

E5 PostgreSQL 的差异（91 vs 119）在 main.tex:472 有披露（"arrival counts differ across policies"），MySQL 没有任何说明。

**建议**：在 §6.4 加一句同性质的披露，并给出绝对完成数：

> "Analytical arrival counts differ between policies in both MySQL runs (47 vs 91 in E4, 67 vs 118 in E5), so we report the underlying completions: 14 vs 1 and 8 vs 3."

同时值得在 §5 的 Metrics 或 Run archives 里说明**为什么**划分会不一致——如果是因为 $C_{\rm ref}$ 按 run 标定，一句话讲清楚即可；如果查不出原因，就更要写明这是已知限制。

### Y2【已修】§6.4 "Cross-workload systems results" 失去了自己的表

v5 中 `tab:portability` 位于 §6.4；v6 把它并入 `tab:shared-scenarios` 后放在了 **§6.2**（main.tex:466）。于是 §6.4 只有一段文字，开头回指两页之前的表。

**处理**：已将 `\sharedscenariostable` 与 "Fixed slot reservations" 段整体移入 §6.4（main.tex:497–509），并补 `\label{sec:rq4}`。§6.2 现在为 `tab:fairness` → `tab:class-tail` → `tab:strong_baselines` 三张表；§6.4 成为"表 + E4/E5 逐 run 对比 + MySQL 段"的完整小节。

### Y3【中】Cost-fair 的假阳性率（9.4% / 9.8%）未提

§6.2 说：

> "\sys completed all legitimate analytical requests, versus 7 of 118 for Cost-fair, with lower pooled P99."

但 `tab:shared-scenarios` 中 Cost-fair 在 E4 的 FPR 是 **0.094**、在 E5 是 **0.098**——它拒绝了近 10% 的合法请求。正文没有提，读者会疑惑一个只是"按类分优先级、不加异常门"的策略为什么丢掉 93% 的分析型请求。

**注意（本报告初稿此处有误，已修正）**：FPR 是**全类汇总**口径，不等于分析型的损失率。E4 中 Cost-fair 的分析型失败是 111/118，而全类失败约为 9.4% × 总合法数；分析型失败只占其中很小一部分。所以正确写法是把两个事实并列陈述，而不是说"FPR 解释了分析型损失"：前者是整体误伤，后者由固定预留的类间竞争造成。

### Y4【低】`tab:shared-scenarios` 的 caption 未说明各行来自不同 trace

caption 写了 "Cost-fair uses the PostgreSQL revision archive. Other rows use the primary PostgreSQL or MySQL archive."——**来源**说明了，但没说明这些 run 的**负载是闭环的**，所以慢的策略看到更少到达。$n_A$ 列已经暴露了这一点（E5：900 vs 882 vs 741），但 caption 里点一句会更清楚。

建议补："Arrival counts differ because the load generator is closed-loop."

### Y5【低】记号不统一：$n_A$ vs $M_W$

表格 caption 用 $n_A$ 表示恶意到达数，而 §3 与摘要一直用 $M_W$ 表示恶意请求集合。$A$ 在本页还同时是异常分 $A(q)$ 的符号，容易混淆。

建议改为 $n_{\rm m}$（与 $n_{\rm hi}$ 对称），或直接写成 "n_atk"。

### Y6【低】"Fixed slot reservations" 段位置尴尬

该段（main.tex:467–475）现在位于 §6.2，内容却在讲 E4/E5 上三种策略的横向对比，并预告了 §6.4 的跨引擎主题。建议整体挪到 §6.4 开头，与表同处。

### Y7【低】浮动体密度仍偏高

15 页 10 表 + 5 图 + 1 算法 = 16 个浮动体。本轮把两张表合并成一张（净减 0，因为新增了 Cost-fair 行），密度没有实质变化。在 16 页上限下这是可接受的，但如果有 1 页余量，优先给 Y1 的说明而不是新表。

### Y8【低】仍有约 1 页余量，但不宜再扩充

15/16 页。建议把余量留给 Y1/Y3 的补句（约 5–8 行），不新增表或图——一旦触发分页，可能连带把浮动体重排到第 17 页。

---

## 三、仍未解决（五轮一致）

1. **无已发表系统的实测对比（要求 3 的核心）。** 本轮新增的 Cost-fair 是自造代理，且 §5 明确写了 "Cost-fair isolates fixed class reservations, whereas CASA adjusts slots by class"——诚实，但它不能替代 CASA。结论句 "more than fixed slot reservations in the two archived comparisons" 措辞准确，没有被误读成"SOTA 对比"。
2. **消融仍为 E10 单次。**
3. **在线超参无验证集。** 已披露。
4. **MySQL 仅两场景。** 已披露。

---

## 四、优先级

### P0

1. **补 MySQL 分析型到达数差异的披露与绝对完成数**（Y1）。这是本轮新表自己暴露出来的问题，不解释会被审稿人当成"跨引擎结果不可比"。
2. **补 Cost-fair 的 FPR 说明**（Y3），半句话即可，且对本文有利。

### P1

3. 解决 `tab:shared-scenarios` 的双重引用位置（Y2）：表移到 §6.4，或 §6.4 改名为 MySQL 结果。
4. `tab:shared-scenarios` caption 补 "closed-loop" 一句（Y4）。

### P2

5. $n_A$ → $n_{\rm m}$ 记号统一（Y5）。
6. "Fixed slot reservations" 段随表移动到 §6.4（Y6）。
7. 若有余力再考虑补一个已发表系统的实测——但需新实验，且会挤占最后 1 页，风险高于收益。

---

## 五、结论

这一轮把 v5 的 7 条全部落地：证明压缩成两个小段、参数与指标分段、`\texorpdfstring` 修好 PDF 书签、"Extended \sys" 全篇统一、Run archives 与 artifacts 合并。数据核对通过了 84 个完成率单元格和 10 行 shared-scenarios，**无一处与原始 CSV 不符**。构建 15 页、零警告。

新问题集中在一处：`tab:shared-scenarios` 新增的 $n_{\rm hi}$ 列把 MySQL 分析型到达数减半的事实摆到了台面上（47 vs 91、67 vs 118），而正文对此只字未提。绝对完成数（14 vs 1、8 vs 3）其实比比值更好看，所以这是一次**本该主动披露、结果被表格抢先披露**的情况——补一句话就变成优势。

其余是结构与记号层面的小问题。补完 Y1 和 Y3，这篇在数据呈现上就没有可攻击点了；剩下的实测对比属于内容层面的加分项，在 16 页上限下需要新实验才做得到。
