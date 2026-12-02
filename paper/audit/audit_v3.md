# `main.tex` 审计报告 v3

- 被审文件：`paper/main.tex`（13:10）、`paper/tables.tex`、`paper/numbers.tex`、`paper/references.bib`
- 复核数据：`results/summary_primary.csv`、`results/paper_repeats.csv`
- 构建：**15 页，EXIT=0，无未定义引用，无 LaTeX Warning**；两处 Underfull vbox（main.tex:392、458，badness 约 4200）
- 审计日期：2026-11-24

---

## 零、本轮修订核实

| v2 问题 | 状态 | 证据 |
|---|---|---|
| N1 分析型延迟从未报告 | **已修** | 新增 Table `tab:class-tail`；§6.2 专段；摘要与结论均写入 |
| N2 分析型样本量小 | **已修** | 重复表加 $n_{hi}$ 列；§5 "Run archives" 说明 68–120 |
| N3 两个档案混用 | **已修** | §5 "Run archives" 明确各表取自哪个档案；§6.1 直接列出 0.560 vs 0.475 |
| N4 重复表措辞像覆盖全部场景 | **已修** | caption 改为 "for E4, E5, E6, E7, and E10" |
| N5 E10 P99 标准差大于均值 | **已修** | 改为中位数 [min, max] |
| N6 E7 隐藏尾延迟 | **已修** | §6.1 加入 "pooled P99 of 3.69 s" |
| N7 良性对照开销埋在附录 | **已修** | §6.6 给出 E1/E2/E3 具体数字，含 E2 +47% |
| N8 良性表缺 anomaly 行 | **已修** | E3 IF 行已加，§6.6 引用 2.9% FPR |
| N9 E1 请求数不同未说明 | **已修** | caption 注明 "arrival counts differ by trace" |
| N10 §6.1 仍用含 E10 的均值 | **已修** | 改为 E4–E9 = 92.0%，E10 单列 27.3% |
| 消融单次运行 | 未修 | 仍未补 3 种子 |
| 无已发表系统实测对比 | 未修（已披露） | §5 明确 "neither published system has an end-to-end measurement" |
| 在线超参无验证集 | 未修（已披露） | §5 "Online configuration" |
| MySQL 两个场景 | 未修（已披露） | — |
| 命名撞 GreenSQL | 未修 | — |

v2 提出的 10 条数据呈现问题**全部处理**。这一轮的主线是"把不利数据摆到台面上"，完成度很高。

---

## 一、11 条逐项复审

| # | 要求 | v2 | v3 | 说明 |
|---|---|---|---|---|
| 1 | 三集划分 | 部分符合 | **部分符合** | 在线超参仍无验证集，但已明文披露 |
| 2 | ≥2 数据集 | 符合（偏弱） | **符合（偏弱）** | 未变 |
| 3 | 对比 + 消融 | 仍不符合 | **仍不符合** | 消融仍单次；仍无已发表系统实测 |
| 4 | 命名 | 符合 | **符合** | — |
| 5 | 摘要四段 | 符合 | **符合** | 但新增的分析型尾延迟表述有语法与策略问题 |
| 6 | 引言/相关工作 | 符合 | **符合** | — |
| 7 | 方法只有公式参数 | 符合 | **符合** | 未变 |
| 8 | 先环境后分析 | 符合 | **符合** | 增加了 "Run archives" 段 |
| 9 | 结论一段 | 符合 | **符合** | 已加入分析型尾延迟的限定 |
| 10 | BibTeX | 符合 | **符合** | — |
| 11 | 附录 | 符合 | **符合** | — |

写作与规范层面已经基本没有可挑的了。剩下的全是数据与对比层面的问题。

---

## 二、新发现的问题

### V1【严重】E5 和 E6 的分析型完成率低于"无防御"

`tab:fairness` 里可以直接读出：

| 场景 | No defense ($hi$) | GuardSQL ($hi$) | 变化 |
|---|---|---|---|
| E4 | 1.000 | 1.000 | 持平 |
| **E5** | **0.760** | **0.560** | **−0.200** |
| **E6** | **0.833** | **0.642** | **−0.191** |
| E7 | 0.060 | 1.000 | +0.940 |
| E8 | 0.102 | 1.000 | +0.898 |
| E10 | 0.245 | 0.451 | +0.206 |

也就是说，在**高成本洪水**（E5）和**慢速洪水**（E6）这两个场景里，GuardSQL 完成的分析型查询**比什么都不做还少**。同一张表里 OLTP 侧是 0.740→1.000、0.827→1.000，所以真实结论是：

> GuardSQL 在 E5/E6 上用分析型服务换取了事务型服务。

这个取舍本身可能是合理的（OLTP 是主体负载），但论文现在的叙述是"cost fairness / 保护分析型负载"，与表格方向相反。摘要里"mean analytical completion is 84.0% with GuardSQL and 14.8% with cost-based shedding"更没有提 no-defense 的 55.1%。

审稿人打开 Table 2 的第一眼就会看到 E5 那两行。**必须主动解释**，否则会被读成"方法在高成本洪水下反而有害"。

建议在 §6.2 加一段：

> In E5 and E6, analytical SQR is below the no-defense baseline (0.560 vs 0.760 and 0.642 vs 0.833), while OLTP SQR rises from 0.740 to 1.000 and from 0.827 to 1.000. Under a flood of costly queries the policy prioritizes transactional service over analytical service for the same capacity.

同时把 no-defense 的均值也写进摘要（84.0% vs 55.1% vs 14.8%），对比仍然成立，但可信度会高很多。

### V2【严重】`tab:class-tail` 没有基线列，45.6 秒悬空

新表只列了 GuardSQL 自己的分析型 P99。审稿人一定会问"那 cost-based shedding 的分析型 P99 是多少"。原始数据可以回答，而且答案对叙事很关键：

| 场景 | No defense | Cost-based shedding | GuardSQL |
|---|---|---|---|
| E4 | 24,210 ms | 5,494 ms | 5,755 ms |
| E5 | 45,896 ms | **6,313 ms** | 45,609 ms |
| E6 | 45,672 ms | **6,476 ms** | 41,186 ms |
| E7 | 44,027 ms | 无完成 | 7,256 ms |
| E8 | 45,826 ms | 无完成 | 6,965 ms |
| E10 | 46,857 ms | **6,869 ms** | 44,969 ms |

三件事立刻变得清楚：

1. GuardSQL 的 45 秒尾延迟**和完全不防御几乎一样**（45.6 vs 45.9），说明这个尾延迟不是防御引入的，而是高成本查询本身在该负载下的固有排队时间；
2. cost-based shedding 的分析型 P99 只有 6.3 秒，但完成率只有 0.151——它是靠**大量丢弃**换来短尾延迟；
3. GuardSQL 是"多完成 3–4 倍、但完成得很慢"。

把这三列放进表里，原来那段"completion advantage does not establish timely analytical service"就从自我批评变成了一个清晰的取舍说明。**现在这版反而是最不利的写法**：既承认了 45 秒，又没有给出它相对于基线的位置。

### V3【中】摘要 "reaches 41.2–45.6 s" 语法与策略问题

main.tex:63–64：

> "GuardSQL's analytical P99 reaches 41.2--45.6 s in three scenarios."

"reaches A–B" 语法不通，应为 "spans 41.2--45.6 s" 或 "ranges from 41.2 to 45.6 s"。

更重要的是策略判断：把一个 45 秒的 P99 放进摘要，会让审稿人在第一段就形成"这个方法很慢"的印象。诚实是对的，但摘要应该给出**对照**再下判断，例如：

> "Analytical completion is 84.0% versus 55.1% without defense and 14.8% with cost-based shedding; completed analytical queries reach a P99 of 41.2--45.6 s in three high-cost scenarios, against 6.3 s for shedding, which completes far fewer."

这样读者看到的是取舍，不是缺陷。

### V4【中】新表只有 P99，缺均值，浪费了有利信息

分析型平均延迟（`costly_mean`）：E4 1,998 ms、E5 4,012 ms、E6 7,950 ms、E7 2,323 ms、E8 2,246 ms、E10 6,490 ms。

也就是说**典型分析查询在 2–8 秒内完成**，只有尾部很长。现在只报 P99，读者无从判断"是不是每条分析查询都要等 45 秒"。

建议 `tab:class-tail` 增加一列均值（或中位数），并与 P99 并列。这一改会让 45 秒从"普遍很慢"变成"尾部很长、典型很快"，对论文有利且不失实。

### V5【低】§6.2 没把 45 秒和 40 秒排队上限联系起来

§5 写了"proxy allows up to 40 s of queue waiting"（main.tex:313），§6.2 写了"latency includes both waiting and execution"。两句相隔两页，读者不一定连起来。建议在 §6.2 直接写"close to the 40 s queue-wait bound"，一句话就把数字解释清楚了。

### V6【低】主结果表 `tab:mitigation` 放在附录

`\mitigationtable` 在 main.tex:620，属于附录。但它是 §6.1 的主要证据表（DR / active / timeout 分解），也是全文唯一分解 E4–E10 的表。正文引用它、表却在附录，位置不合理。

建议移到 §6.1 正文（`\tab:seed-repeats` 旁边），把附录留给良性对照和证明。

### V7【低】页数已到 15，余量收窄

v2 是 14 页，现在 15 页。DASFAA 常规论文一般是 16 页（含参考文献，具体以当届 CFP 为准）。目前还有约 1 页余量，但如果再加 V1/V2 建议的段落和列，需要同时压缩别处。

可压缩点：附录的 "Core defaults" 可以改成一行参数表；`tab:fairness` 是 `\scriptsize`，可以考虑移到附录。

### V8【低】两处 Underfull vbox

main.tex:392 与 main.tex:458，badness 约 4200。这是 8 张表 + 5 张图在 15 页里抢浮动位置造成的。不影响评审，但 V6 把 `tab:mitigation` 移回正文后，布局会重新洗牌，届时再看。

### V9【低】Algorithm 1 仍是 figure 浮动体

未变。编译正确、编号正确，但会参与图的浮动顺序。可接受。

### V10【低】Discussion 未把分析型尾延迟列为局限

§7 的 "Scope and uncertainty" 现在列了合成负载、单次消融、trust 累积三点。既然正文已经把 45 秒写出来了，这里应该补一句："analytical completion is achieved with a long queueing tail; the policy does not bound analytical latency." 否则局限清单看起来回避了自己刚承认的问题。

---

## 三、仍未解决（与前两轮相同）

1. **无已发表准入系统的实测对比。** §5 现在明确写了 "neither published system has an end-to-end measurement in this evaluation"——这是诚实披露，但在 DASFAA 仍可能被视为缺少 SOTA 对比。CASA（class-based slot 分配）与你最接近，复现成本也最低。
2. **消融仍为 E10 单次。** 重复框架已经就绪，把四个移除项各跑 3 种子是低成本高收益。
3. **在线超参无验证集。** 已披露，可接受。
4. **MySQL 只有两个场景。** 已披露，可接受。
5. **命名撞 GreenSQL。** 若还想改，现在是最晚窗口。

---

## 四、优先级

### P0 — 投稿前必须处理

1. **解释 E5/E6 分析型完成率低于无防御**（V1）。这是表格里肉眼可见的反例，不解释会被读成方法有害。
2. **`tab:class-tail` 加基线列**（V2）。现在的单边表既承认了问题又没给出参照，是最差的呈现方式。
3. 摘要那句改成"完成率对比 + 尾延迟对比"的完整表述（V3）。

### P1 — 强烈建议

4. `tab:class-tail` 加均值列（V4）。
5. §6.2 一句话点明 45 s 接近 40 s 排队上限（V5）。
6. `tab:mitigation` 移回正文（V6）。
7. §7 补一句分析型延迟不设上界的局限（V10）。

### P2 — 可选

8. 补已发表系统对比（CASA 最省力）。
9. 消融补 3 种子。
10. 压缩附录参数段以控制页数（V7）。
11. 改名（GreenSQL）。

---

## 五、结论

三轮下来，论文的**诚实度**已经远超一般投稿：负面结果进了摘要、45 秒尾延迟单独成表、两个档案的来源逐条说明、无在线验证集明文披露。写作层面没有明显问题了。

现在剩下的问题全部是**比较对象的选择**。最突出的是 V1 和 V2：论文承认了分析型尾延迟，却没有同时给出"无防御"和"cost-based shedding"这两个最关键的参照点。加上之后，45 秒会从"缺陷"变成"用尾延迟换完成率"的取舍说明；不加，它就是一张自我否定表。

补完 V1–V3，这篇论文在数据呈现上就自洽了。剩下的 SOTA 对比和消融重复属于加分项，不影响可读性。
