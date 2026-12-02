# `main.tex` 审计报告 v4

- 被审文件：`paper/main.tex`（13:37）、`paper/tables.tex`、`paper/numbers.tex`、`paper/references.bib`
- 复核数据：`results/summary_primary.csv`、`results/paper_repeats.csv`
- 构建：**15 页，EXIT=0，无未定义引用，无 LaTeX Warning**；3 处 Underfull hbox（626 行的 p 列宽表 2 处、bbl 1 处），均为外观问题
- 审计日期：2026-11-24

---

## 零、本轮修订核实

| v3 问题 | 状态 | 证据 |
|---|---|---|
| V1 E5/E6 分析型完成率低于无防御 | **已修** | §6.2 明确写出 0.760→0.560、0.833→0.642，并称 "The observed trade-off favors OLTP"；摘要补 55.1% |
| V2 `tab:class-tail` 无基线列 | **已修** | 改为 FIFO / Cost-based / Controller 三组，各含 Mean 与 P99 |
| V3 摘要 "reaches 41.2–45.6 s" | **已修** | 改为 "spans ... with the controller and 6.3–6.9 s with shedding" |
| V4 缺均值列 | **已修** | 同时给出 mean 与 P99，数值与 CSV 逐项吻合 |
| V5 未联系 40 s 排队上限 | **已修** | "The 40 s limit applies to queue waiting, while end-to-end latency includes execution." |
| V6 `tab:mitigation` 在附录 | **部分修** | 已移回 §6.1，但 `tab:fairness` 被换进了附录（见 W2） |
| V7 页数吃紧 | 未变 | 仍 15 页 |
| V8 Underfull vbox | **已修** | 加 `\raggedbottom` 后 vbox 问题消失，只剩 hbox |
| V9 Algorithm 是 figure 浮动体 | **已修** | 改用 `algorithm` 宏包 |
| V10 局限未提分析型延迟 | **已修** | "provides no end-to-end latency guarantee for analytical requests" |
| Bouncer/CASA/SafeLoad/OMMA 无对比 | **部分修** | 新增设计对比表 `tab:published-baselines` |
| 消融单次 | 未修（已披露） | — |
| 在线超参无验证集 | 未修（已披露） | — |
| 命名撞 GreenSQL | **已修（但方式有代价）** | 直接删掉名字，见 W1 |

v3 的 P0/P1 项全部处理，且数字与原始 CSV 完全对得上。这一轮的改动质量很高。

---

## 一、11 条逐项复审

| # | 要求 | v3 | v4 | 说明 |
|---|---|---|---|---|
| 1 | 三集划分 | 部分符合 | 部分符合 | 未变，已披露 |
| 2 | ≥2 数据集 | 符合（偏弱） | 符合（偏弱） | 未变 |
| 3 | 对比 + 消融 | 仍不符合 | **部分符合** | 新增设计对比表；仍无实测对比；消融仍单次 |
| 4 | 方法起名 + 简称 | 符合 | **不符合（回退）** | 标题与方法名被整体删除 |
| 5 | 摘要四段 | 符合 | **符合** | 现在写得很完整 |
| 6 | 引言/相关工作 | 符合 | **符合** | — |
| 7 | 方法只有公式参数 | 符合 | **符合** | — |
| 8 | 先环境后分析 | 符合 | **符合** | — |
| 9 | 结论一段 | 符合 | **符合** | — |
| 10 | BibTeX | 符合 | **符合** | — |
| 11 | 附录 | 符合 | **符合** | — |

---

## 二、新发现的问题

### W1【重要】方法名被整体删除，直接违反要求 4

> 本节已给出选定方案：**Spillway**，完整论证与落地改动见第六节。

对比 v3 与 v4：

```diff
-\title{GuardSQL: Trust- and Cost-Aware Admission Control for Database Query Flooding}
+\title{Trust- and Cost-Aware Admission Control for Database Query Flooding}
```

`\sys` 宏已删除，全文 `GuardSQL` 出现 0 次，"the controller" 出现 12 次。你原本的要求是"题目最好给自己的方法起个名，来个简称"，现在回到了没有名字的状态。

这带来三个实际损失：

1. **辨识度**：摘要现在是 "We present an admission controller that combines..."——任何一篇准入控制论文都能写这句。审稿人在 200 篇投稿里记不住一篇没有名字的文章。
2. **引用与复述**：相关工作、实验对比、讨论里反复出现 "the controller"，读者无法用简称指代你的方法，写得越多越像在描述一个通用对象而不是一个系统。
3. **要求 4 本身**：这是你列的 11 条里唯一一条从"符合"退成"不符合"的。

删名是为了避开 GreenSQL，但代价过大。更合理的做法是**换一个不撞车的名字**，而不是不要名字。可选方向（都需自行检索确认无同名系统）：

- 体现 trust + cost 两个信号：`TrustCost`、`CoTrust`、`TCA`（Trust-Cost Admission）
- 体现准入语义：`AdmitOne`、`SlotGuard`、`GateKeeper`（偏泛，慎用）
- 造词：`Altus`、`Freno`（西语"刹车"，短且易记）、`Dique`（西语"堤坝"）

其中短小的造词最适合做系统名。选定后只需恢复 `\renewcommand{\sys}{...}` 并做全局替换，正文数字与结构完全不用动。

### W2【重要】核心对比表 `tab:fairness` 被移进附录

为了给 `tab:mitigation` 腾位置，`\fairnesstable` 被移到了附录（main.tex:624）。但它是 §6.2 的**主要证据**：E4–E10 共 7 个场景 × 6 种策略的事务型/分析型完成率，也是 V1 那段取舍论述的全部依据。

现在 §6.2 读作 "Table 8 separates OLTP and analytical traffic"（附录编号），审稿人要在正文论证最关键的段落里跳页找表。

建议：**把 `tab:fairness` 和 `tab:mitigation` 都放正文，把 `tab:strong_baselines` 或 `tab:portability` 移到附录**。后者在正文里已有完整文字描述（§6.2 末段、§6.4），移走损失最小。

如果页数确实不够，另一个选择是把 `tab:fairness` 的 6 列策略压缩为 4 列（FIFO / IF / Cost-based / Controller），QPS 与 PCA 只保留在正文文字里。

### W3【中】设计对比表在 §2 被引用，但排在附录

main.tex:133：

> "Table~\ref{tab:published-baselines} compares four published admission methods with the proposed controller."

而 `\publishedbaselinestable` 在 main.tex:626，属于附录。Related Work 里引用一张附录表，读者翻页成本高，而且会让"我们没法实测所以只能列表"这件事显得更突出。

两个选择：

1. 把该表移入 §2（它只有 5 行，约 1/3 列）；
2. 保留在附录，但把 §2 的引用改为 "Appendix Table X contrasts ..."，并弱化 "compares" 一词。

### W4【中】"OMMA" 这个简称需要核实

`tab:published-baselines` 写 `OMMA~\cite{wu2025multiresource}`，但 bib 条目的标题是 "Multi-Resource-Aware Admission Control for Online Data Processing"，**标题里没有 OMMA**。

如果原文确实把系统命名为 OMMA，没问题；如果没有，这就是给别人的系统安了一个不存在的名字，审稿人一查就会发现。

建议：要么确认原文命名，要么改成 `Wu et al.~\cite{wu2025multiresource}`，并在 "Admission basis" 列描述其机制。同理，Bouncer / CASA / SafeLoad 三个名字都在标题里，可以放心用。

### W5【低】§2 的 "compares" 略微超出实际内容

表里只有 "Admission basis" 和 "Primary objective" 两列，是**设计层面对比**，不是结果对比。用 "compares" 容易让读者以为有数据。

建议改为："Table~\ref{...} contrasts the admission signals and objectives of four published methods with the proposed controller."

### W6【低】页数仍为 15 页，W1/W2 的修改没有余量

恢复方法名不占篇幅；但把 `tab:fairness` 挪回正文、再把 `tab:portability` 挪去附录，净变化大致为零。真正需要预留空间的是"补 3 种子消融"的判断——如果要做，需要腾出约半页。

### W7【低】626 行的 Underfull hbox

`tab:published-baselines` 用了三个 p 列（0.23 / 0.32 / 0.38 行宽，合计 0.93）。第一列 "Method" 只有 4 个字母却占了 23%，而第三列文字较长，产生两处 underfull（badness 3930 / 1028）。视觉上是右侧留白不匀。

建议改为 `p{.14\linewidth} p{.34\linewidth} p{.42\linewidth}`，或在第三列用 `\raggedright`。

---

## 三、仍未解决（三轮一致）

1. **无已发表系统的实测对比。** 现在是"设计对比 + 长段解释为什么没测"。这个处理是诚实的，但对 DASFAA 的审稿人来说，"我们在 40 核机器上跑了两套负载，但没有跑任何现有系统"仍然是明显的说服力缺口。CASA 的 class-based slot 分配与你最接近，复现成本也最低——哪怕只跑 E4/E5 两个场景、单次，也胜过一张设计表。
2. **消融仍为 E10 单次。** 框架已就绪。
3. **在线超参无验证集。** 已披露。
4. **MySQL 只有两场景。** 已披露。

---

## 四、优先级

### P0

1. **给方法重新起名并恢复简称**（W1）。这是唯一一条从符合退回不符合的要求。**已选定：Spillway**，见第六节。
2. **把 `tab:fairness` 放回正文**（W2），换成移走 `tab:portability`。

### P1

3. 核实 OMMA 是否为原文系统名（W4）。
4. §2 的 "compares" 改为 "contrasts"（W5）。
5. 决定 `tab:published-baselines` 放正文还是附录，并统一引用措辞（W3）。

### P2

6. 修 `tab:published-baselines` 的列宽（W7）。
7. 补一个已发表系统的实测（CASA 优先）。
8. 消融补 3 种子。

---

## 五、结论

这一轮的修改质量很高：v3 的 10 条全部落地，`tab:class-tail` 现在把 FIFO、shedding、本方法三者的均值与 P99 并列，E5/E6 的反例也正面写进了正文和摘要。全文的诚实度和自洽性都到位了，构建干净、15 页。

唯一的结构性回退是**方法名被整体删除**——为了躲开 GreenSQL，把名字也一起丢了。这条恰好是你 11 条要求里的第 4 条。恢复一个不撞车的新名字，再把握在附录的 `tab:fairness` 换回正文，这一版在形式与内容上就都完整了。

剩下的实测对比和消融重复是加分项，不影响可读性与自洽性。

---

## 六、方法命名方案（选定）

### 推荐名：**Spillway**

**含义**：Spillway（溢洪道）是水库在超载时把多余流量安全泄走、同时维持蓄水位的结构。它同时做两件事——*控制通过量*和*保护主体不被冲垮*——正好对应本文在做的事：在数据库执行槽过载时决定哪些请求通过、每个身份能通过多少。

**为什么选它而不是别的：**

1. **指向机制，而非威胁。** 名字描述的是"受控泄流"这一机制本身，不绑定某一种攻击。若叫 Floodgate，方法就被挂在 "query flooding" 这一个词上，日后扩展到其他过载形态时名字会失效。
2. **没有负面联想。** Tollgate 的问题在于 "toll" 在英语语境里容易联想成"付费走快车道"，而本文的核心主张恰恰是按代价类公平分配，两者相冲。
3. **对非母语审稿人友好。** DASFAA 的审稿群体跨亚太，需要一个拼写简单、读音明确、不需要解释的词。Spillway 是单义复合词，八个字母，不会读错。
4. **检索面干净。** 在数据库与系统文献中未见同名系统；该词在其他领域主要作土木工程术语使用。投稿前仍建议在 DBLP 再做一次同名确认。
5. **句子测试通过：**
   - "Spillway admits 84.0% of legitimate analytical requests."
   - "Spillway's analytical P99 spans 41.2--45.6 s in three scenarios."
   - "Without cost isolation, Spillway's P99 rises to 12.675 s."

**备选（按推荐度排序，均需自行做同名检索）：**

| 候选 | 优点 | 缺点 |
|---|---|---|
| Floodgate | 与 "query flooding" 直接呼应，最直白 | 名字绑死单一威胁；市面有同名数据工具 |
| Tollgate | 强调按代价分级放行 | "toll" 易被误读为付费优先，与公平性主张冲突 |
| Surety | 学术味最重，强调信任与担保 | 与 cost/flow 无关，脱离上下文辨识度低 |

### 落地改动

**1. 导言区恢复宏（main.tex:23 附近，原来被删掉的那一行）：**

```latex
\newcommand{\sys}{\textsc{Spillway}\xspace}
```

需要 `\usepackage{xspace}`（本轮已被删除，需一并加回）。

**2. 标题与页眉：**

```latex
\title{\sys: Trust- and Cost-Aware Admission Control for Database Query Flooding}
\titlerunning{Spillway: Trust- and Cost-Aware Admission Control}
```

**3. 正文替换点**（当前 "the controller" 共 12 处、"proposed controller" 1 处；建议替换其中 8–9 处，保留少数泛指场景以免重复）：

| 位置 | 现文 | 建议 |
|---|---|---|
| 摘要首句 | "We present an admission controller that combines..." | "We present \sys, an admission controller that combines..." |
| 摘要结果段 | "mean analytical completion is 84.0\% with the controller" | "with \sys" |
| §1 第三段 | "We present a controller that uses those signals" | "We present \sys, which uses those signals" |
| §2 末段 | "with the proposed controller" | "with \sys" |
| §4 首段 | "The controller maintains a per-identity query window" | "Spillway maintains..." |
| §6.2 | "the core controller attains mean analytical SQR" | "core \sys" |
| 图 1 caption | "Admission path and execution budgets." | "Spillway admission path and execution budgets." |
| 表格列名 | `Controller` / `Cost-based` | `Spillway` / `Cost-based` |
| 消融表行名 | "Core controller" | "Core Spillway" |

**4. 表格列名的影响是正面的。** `tab:fairness` 的最后一列从 "Controller"（10 字符）换成 "Spillway"（8 字符），列宽收紧，正好缓解 W2 讨论的排版压力；`tab:class-tail`、`tab:mitigation` 同理。

**5. 不要改的地方：** 附录 "Core defaults" 段是纯参数描述，不必出现名字；`tab:published-baselines` 最后一行的 "Proposed controller" 保持，因为那一列是设计对比，用 "Proposed" 更中性。

**6. 提交前检查清单：**
- [ ] DBLP / Google Scholar 搜 "Spillway" + database/systems，确认无同名系统论文
- [ ] 标题、页眉、摘要、§1、§2、§4、图 1、各表列名已统一
- [ ] 全文再无 "GuardSQL" 残留（当前为 0 次，保持）
- [ ] 重构后重新编译，页数仍为 15 页以内

