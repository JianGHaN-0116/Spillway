# `main.tex` 审计报告 v5

- 被审文件：`paper/main.tex`（14:05）、`paper/tables.tex`、`paper/numbers.tex`、`paper/references.bib`
- 复核数据：`results/summary_primary.csv`、`results/paper_repeats.csv`
- 构建：**15 页，EXIT=0，无未定义引用，无 LaTeX Warning**；仅 1 处 Underfull hbox（bbl 第 73–77 行，参考文献排版，可忽略）
- **页数上限：16 页（含参考文献，全 PDF 计）**。当前 15 页，余量 ≤ 1 页，且末页已包含参考文献尾部，实际可支配空间约 0.6–0.8 页
- 审计日期：2026-11-24

---

## 零、本轮修订核实

| v4 问题 | 状态 | 证据 |
|---|---|---|
| W1 方法名被整体删除 | **已修（彻底）** | `\DeclareRobustCommand{\sys}{\textsc{Spillway}\xspace}`（main.tex:15）；标题、页眉、摘要、§1、§2、§4、图 1、6 张表的列名全部替换；全文 `GuardSQL` 0 次 |
| W2 `tab:fairness` 在附录 | **已修** | 回到 §6.2（main.tex:474），且列名改为 **Spillway** |
| W3 设计对比表在附录 | **已修** | 移入 §2（main.tex:139），紧接引用它的段落 |
| W4 "OMMA" 简称来源不明 | **已修** | 改为 `Wu et al.~\cite{wu2025multiresource}`，正文同步 |
| W5 "compares" 略超实际 | **已修** | 改为 "contrasts the admission signals and objectives of four published methods" |
| W7 列宽不匀 | **已修** | 改为 0.18/0.30/0.45 + `\raggedright`，626 行两处 underfull 消失 |

命名落地得很干净：`\sys` 已是唯一入口，正文再无 "the controller" 式的泛指指代（0 次）。参考文献 22 条全部被引用，无缺失、无未用。

---

## 一、11 条逐项复审

| # | 要求 | v4 | v5 | 说明 |
|---|---|---|---|---|
| 1 | 三集划分 | 部分符合 | **部分符合** | 在线超参仍无验证集，已明文披露 |
| 2 | ≥2 数据集 | 符合（偏弱） | **符合（偏弱）** | 未变 |
| 3 | 对比别人的完整方法 + 模块消融 | 部分符合 | **部分符合** | 设计对比表已入正文；仍无实测对比，消融仍单次 |
| 4 | 起名 + 简称 | 不符合 | **符合** | Spillway 已全篇落地 |
| 5 | 摘要四段 | 符合 | **符合** | — |
| 6 | 引言/相关工作分工 | 符合 | **符合** | — |
| 7 | 方法只有公式参数、无数值无引用 | 符合 | **符合** | 复核 §4 全文，除公式内标量外无任何数值字面量，无 `\cite` |
| 8 | 先环境后分析 | 符合 | **符合** | — |
| 9 | 结论一段 | 符合 | **符合** | — |
| 10 | BibTeX | 符合 | **符合** | — |
| 11 | 附录放配置/补充实验/证明 | 符合 | **不适用** | 页数已达硬上限，无法保留附录；内容已全部内联，见 X1 |

---

## 二、新发现的问题

### X1【重要】附录无法保留，正文必须自己承担压缩

**前提已修正**：全文上限 16 页（含参考文献），当前 15 页，余量不足 1 页。在这个预算下附录实际不可行——装回一个像 v4 那样含参数表、两个证明、三张表的附录需要约 1.5 页，超出上限。因此"把配置/证明/补充实验放附录"这条要求在本篇不适用，v5 把它们全部内联（`\appendix` 出现 0 次，`Appendix` 字样 0 次）是**正确且唯一可行的处理方式**，不构成回退。

原附录内容的去向：

| 原附录内容 | 现位置 | 评价 |
|---|---|---|
| Core defaults（参数全表） | §5 "Online configuration" 段首 | 合适 |
| Trust sensitivity（E5 折扣扫描） | §6.5 末尾 | 合适 |
| Trust 单调性证明 | §4.2 末尾 | 位置可接受 |
| Allowance bound 证明 | §4.3 末尾 | 位置可接受 |
| Revision baselines 定义 | §5 独立段 | **最该压缩** |
| Artifacts | §5 "Run artifacts" 段 | **最该压缩** |
| `tab:mitigation` / `tab:benign` / `tab:published-baselines` | §6.1 / §6.6 / §2 | 合适 |

真正的问题不是"少了附录"，而是**没有缓冲了**：15 页已满，而第三节列的"补一个已发表系统的实测对比"至少需要半页到一页。既然不能靠附录扩容，就只能从正文里换空间。

**可压缩清单**（按性价比排序，行号指 `main.tex`）：

| 内容 | 行号 | 现占 | 可压到 | 净收益 | 影响 |
|---|---|---|---|---|---|
| Revision baselines 段 | 373–384 | 12 行 | 4–5 行 | ~0.2 页 | 低。三个自造对照的实现细节，正文只需一句"refill rate 取 benign 99 分位，bucket 容量取两倍该速率"，其余移入代码仓库说明 |
| Run artifacts 段 | 421–430 | 10 行 | 3 行 | ~0.15 页 | 低。脚本名与 CSV 名对审稿人价值有限，保留"归档索引见 summary_primary.csv"即可 |
| Baselines 段关于"为什么没测"的解释 | 363–371 | 9 行 | 4 行 | ~0.1 页 | 中。这段坦诚但冗长，可压成两句：列出四项前提（class SLO / slot adjustment / memory telemetry / resource budgets）后一句收尾 |
| Trust sensitivity 段 | 541–545 | 5 行 | 2 行 | ~0.1 页 | 低。单次运行的三点扫描，压成一句"0/0.5/1 得到 0.141/0.544/0.874，P99 分别为 27.0 ms/28.8 ms/13.7 s" |
| Allowance bound 证明 | 297–308 | 12 行 | 6 行 | ~0.1 页 | 中。上界本身是贡献之一（对应 §1 第 2 条 contribution），不要删，但可省掉"burst term accounts for credit present…"那段解释 |

合计可释放约 **0.6–0.7 页**，足以放下一张 4–5 行的实测对比表（CASA 风格：单队列 vs class-based slot 分配 vs Spillway，两三个场景）。

**不建议压的地方**：

- §2 的 `tab:published-baselines`（5 行设计对比）——这是目前唯一回应"与已发表方法关系"的证据，删了会比现在更弱；
- §6.2 关于 E5/E6 取舍的那段——这是 v3 遗留的核心修正，删了会退回"表里出现反例却不解释"的状态；
- `tab:class-tail`——45 秒尾延迟必须留在正文。

### X6【低】证明位于方法主体，但这是页数约束下的合理取舍

§4.2 的求导证明（`\partial R/\partial T_u \le 0`）与 §4.3 的上界推导打断了"设计"的叙述节奏。若有附录，这两段应移出；但现在没有附录，放在这里**优于删掉**——它们对应 §1 第 2 条贡献，是方法新颖性的支撑之一。

如果想改善可读性而不占额外空间：把 §4.2 的求导并入一个 `\paragraph{Property.}` 小段并加一句过渡（"The following property explains why trust is discounted."），读者就不会觉得是突然插入。

### X2【中】"Extended controller" 命名残留 6 处

Spillway 已在正文其它位置统一，但"扩展版"仍然叫 controller：

| 位置 | 现文 | 建议 |
|---|---|---|
| tables.tex:98 | `Extended controller` | `Extended \sys` |
| tables.tex:120 | `Extended controller` | `Extended \sys` |
| main.tex:495 | "The extended controller reaches 0.531 analytical SQR" | "Extended \sys reaches" |
| main.tex:551 | "plots the nine E14 cells for the extended controller" | "for extended \sys" |
| main.tex:560 | caption "E14 deployment boundary for the extended controller" | "for extended \sys" |
| main.tex:492 | "the extended variant adjusts risk bands" | 可保留（"variant" 是泛指，无冲突） |

表格里的两处最扎眼——`tab:mechanism` 第一行写 "Core Spillway"、最后一行写 "Extended controller"，同一张表两种命名体系。

### X3【中】§5 "Online configuration" 段吞并了指标定义

main.tex:386–410 现在是**一个连续的 paragraph**，内容依次是：

1. 参数取值（$W_b$、$\Delta_c$、三组权重、阈值、份额、allowance、$\xi$）；
2. "We have no separate online validation split…"（验证披露）；
3. "The online mitigation rate (DR) is…"（指标定义）；
4. "For the offline classifier, accuracy is…"（指标定义）。

配置、验证披露、在线指标、离线指标四种不同性质的内容挤在一段里，约 25 行。v4 时指标定义还是独立段落，这次合并属于倒退。

**建议**：拆回两段——

```latex
\paragraph{Online configuration.}   % 参数 + 验证披露
\paragraph{Metrics.}                % DR/FPR/SQR/P99/work + 离线四项
```

不需要新增内容，只是分段，页数不变。

### X4【低】§4 标题硬编码，绕过了 `\sys`

```latex
\section{Spillway Design}
```

其余位置都走 `\sys`。这里直接写字面量，日后若改名会漏掉这一处（v5 已经不是第一次出现这类漏改了，见 X2）。

建议改为 `\section{\sys Design}`。

### X5【低】两处表头硬编码

- `tables.tex:40`：`\textbf{Spillway}` 而非 `\textbf{\sys}`
- `tables.tex:20`：末行 `Proposed controller`（v4 我建议保留这是对的，但既然已有名字，改成 `\sys (proposed)` 会更一致）

### X7【低】浮动体密度偏高

15 页里有 10 张表、5 张图、1 个算法，共 16 个浮动体。编译没有报 "Float too large"，也没有 vbox underfull（`\raggedbottom` 起了作用），说明排得下，但读者会感觉"每翻一页都有一张表"。

在无附录的前提下，唯一的缓解办法是**合并同主题的表**：`tab:strong_baselines`（3 个自造对照）与 `tab:portability`（2 引擎 × 2 场景）可以合并成一张"strengthened baselines"表，省掉一个浮动体和一段重复的 caption 文字。

### X8【低】§5 段落数已达 7 个

Platform / Train,validation,test / Baselines / Revision baselines / Online configuration / Run archives / Run artifacts。

其中 "Run archives" 和 "Run artifacts" 内容相邻（都在讲归档文件从哪来），可以合并；"Revision baselines" 更适合挪回附录（它是对照组的实现细节，不是 setup 的必要部分）。

---

## 三、仍未解决（四轮一致）

1. **无已发表系统的实测对比。** 现在是设计对比表 + 一段"为什么没测"的解释，写得很坦诚，但对 DASFAA 而言仍是明显缺口。CASA 的 class-based slot 分配与你最接近，只跑 E4/E5 单次也胜过一张设计表。
2. **消融仍为 E10 单次。** 重复框架（`paper_repeats.py`）已就绪，扩到 3 种子成本很低。
3. **在线超参无验证集。** 已披露。
4. **MySQL 只有两场景。** 已披露。

---

## 四、优先级

### P0 — 在 16 页上限、当前 15 页的前提下

1. **先量准余量再决定是否加内容。** 15/16 意味着最多一页，但末页已有参考文献尾部，实际可支配约 0.6–0.8 页。任何新增都必须以"编译后仍 ≤16 页"为准，不能凭估算。
2. **二选一：**

   - **A（推荐）** 用现有余量补一张紧凑的实测对比表——3 行（CASA 风格 class-based slot、cost-based shedding、Spillway）、2 个场景（E4/E5）、5 列（DR / FPR / SQR / Analyt. SQR / P99），约需 0.35–0.4 页，加 4–5 行正文说明，总计约 0.5 页，能塞进一页余量。
   - **B** 不加任何内容，保持 15 页。此时**不要执行 X1 的压缩清单**——现有排布已自洽，为压缩而压缩只会损失可复现性。

3. **不要试图恢复附录。** 即便把 v4 附录精简到只含参数表 + 两个证明，也需约 0.7 页，会吃掉全部余量，使后续任何修改都无空间。

### P1

4. 统一 "Extended controller" → "Extended \sys"（X2，6 处）。
5. 拆分 §5 的 "Online configuration" 段，恢复独立的 "Metrics" 段（X3）。这一步不改变页数，只是分段。

### P1

3. 统一 "Extended controller" → "Extended \sys"（X2，6 处）。
4. 拆分 §5 的 "Online configuration" 段，恢复独立的 "Metrics" 段（X3）。这一步不改变页数，只是分段。

### P2

4. §4 标题改 `\sys Design`（X4）；表头两处硬编码改宏（X5）。
5. 合并 "Run archives" 与 "Run artifacts"；把 "Revision baselines" 移回附录（X8）。
6. 补一个已发表系统的实测（CASA 优先）。
7. 消融补 3 种子。

---

## 五、结论

这一轮把 v4 的 6 条全部处理，命名落地得最彻底——`\sys` 宏统一入口，全文 0 处 GuardSQL、0 处泛指 "the controller"，`tab:fairness` 已回到正文，设计对比表进了 §2，"Wu et al." 替换了来源不明的 OMMA。构建干净，15 页。

关于附录：在 **16 页上限、当前 15 页** 的预算下，把 v4 的附录精简后装回也要约 0.7 页，会吃掉全部余量。所以"内容全部内联"不是回退，是这个预算下的正确处理，要求 11 不适用。

剩下的动作按价值排序：

1. **用现有余量补一张紧凑的实测对比表**（约 0.5 页，仍在 16 页内）——这是四轮审计里唯一始终没解决的实质缺口；
2. 统一 6 处 "Extended controller"、拆分 §5 那一大段——纯文本改动，不占页数；
3. 消融扩到 3 种子属于加分项，但会与第 1 项争夺同一页预算，二者只能选一个。

如果只能做一件事，做第 1 项。
