#!/usr/bin/env python3
import re

with open('main.tex', 'r', encoding='utf-8') as f:
    content = f.read()

# 找到并移除旧的硬件配置subsection（步骤3插入的）
lines = content.split('\n')
new_lines = []
skip = False
subsection_found = False

for i, line in enumerate(lines):
    # 检查是否到达硬件配置subsection
    if r'\subsection{Hardware Configuration and Resource Bottlenecks}' in line:
        subsection_found = True
        skip = True
        continue
    
    # 如果在跳过模式，检查是否到达下一个subsection或section
    if skip:
        if (r'\subsection{' in line and 'Hardware' not in line) or            (r'\section{' in line and 'Experimental Setup' not in line):
            skip = False
            new_lines.append(line)
        continue
    
    new_lines.append(line)

content = '\n'.join(new_lines)

# 重新插入清理后的硬件配置
hardware_section = r'''
\subsection{Hardware Configuration and Resource Bottlenecks}
\label{sec:hardware}

\paragraph{Server Specification.}
All experiments run on a single machine:
\begin{itemize}[leftmargin=*,nosep]
\item CPU: 16-core Intel Xeon
\item Memory: 64 GB DDR4
\item Storage: 1 TB NVMe SSD
\item OS: Ubuntu 22.04 LTS
\item PostgreSQL 16.0, compiled with default settings
\item Python 3.11 for the proxy
\end{itemize}

\paragraph{Database Configuration.}
PostgreSQL is configured with:
\begin{itemize}[leftmargin=*,nosep]
\item \texttt{max\_connections = 16}: This is the primary capacity bottleneck.
  We choose 16 to match the core count and to stress-test admission control
  under tight capacity. Production systems typically run 50--200 connections;
  our choice makes flooding easier for the attacker and harder for the defence,
  which strengthens the evaluation.
\item \texttt{shared\_buffers = 8 GB}
\item \texttt{effective\_cache\_size = 24 GB}
\item \texttt{work\_mem = 64 MB}
\item \texttt{statement\_timeout = 40000} (40 seconds)
\end{itemize}

The 40-second timeout is a last-resort backstop. It is \emph{not} part of
GuardSQL's active defence; rather, it prevents runaway queries from holding
a connection indefinitely. In the results, we distinguish timeout-based
detection'' from active rejection (Section~\ref{sec:rq2}).

\paragraph{Concurrency Budget Allocation.}
GuardSQL divides the 16 connections as follows:
\begin{itemize}[leftmargin=*,nosep]
\item High-priority queue: 10 connections (6 cheap, 4 expensive)
\item Mid-priority queue: 4 connections (3 cheap, 1 expensive)
\item Low-priority queue: 2 connections (1 cheap, 1 expensive, adjustable by feedback)
\end{itemize}

This allocation reflects the empirical cost distribution of the TPC-H/OLTP
workload: $\sim5\% of legitimate queries are cheap, but the 15\% expensive
ones consume $\sim0\% of execution time. The cheap/expensive split within
each queue prevents a single analytical query from monopolizing all slots
in that queue.

\paragraph{Proxy Performance.}
The Python asyncio proxy saturates at approximately 1,300 queries/second.
This is primarily due to Python's single-threaded event loop. We do not
consider this a fundamental limit: a production proxy could be implemented
in a compiled language (Rust, Go, C++) or use multiple processes. Our
evaluation stays below 1,000 q/s legitimate + attack aggregate to remain
within the proxy's capacity, and we report overhead separately (Section~\ref{sec:rq7}).
'''

# 找到 \section{Experimental Setup} 并在其后插入
lines = content.split('\n')
for i, line in enumerate(lines):
    if r'\section{Experimental Setup}' in line:
        # 跳过空行和注释
        j = i + 1
        while j < len(lines) and (lines[j].strip() == '' or lines[j].strip().startswith('%')):
            j += 1
        lines.insert(j, hardware_section)
        break

content = '\n'.join(lines)

with open('main.tex', 'w', encoding='utf-8') as f:
    f.write(content)

print('✓ 硬件配置section已清理并重新插入')
