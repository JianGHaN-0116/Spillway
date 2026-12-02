# Spillway

Spillway is a trust- and cost-aware database admission-control prototype for the DASFAA 2027 paper. The repository contains the research code and manuscript; datasets and experiment results are kept separately.

## [论文（PDF）](DASFAA.pdf)

[直接下载 PDF 文件](https://raw.githubusercontent.com/JianGHaN-0116/Spillway/main/DASFAA.pdf)

## Directory layout

| Path | Contents |
| --- | --- |
| `dbdefense/` | Admission controller, proxy, risk detection, query parsing, and database adapters |
| `experiments/` | Experiment matrices, calibration, and workload runners |
| `analysis/` | Aggregation, statistical analysis, validation, and plotting |
| `traffic/` | Query workload and client implementation |
| `setup/` | Database schemas, data generation, and loading scripts |
| `paper/` | Current LaTeX manuscript |
| `paper_revisions/` | Revision material |
| `paper_archive_20261119/` | Manuscript archive dated 2026-11-19 |
| `runtime/` | Local virtual environment and toolchain; not versioned |

The original working tree uses these directory links so existing scripts keep working:

- `data` → `../数据集/data`
- `results` → `../数据集/results`
- `models` → `../数据集/models`
- `logs` → `../数据集/logs`

Git ignores these links and all dataset contents. On Linux/macOS, create equivalent symbolic links to your data location. Alternatively, set `DASFAA_ROOT` to the directory containing your data/results layout; note that some standalone analysis scripts use paths relative to this repository.

## Setup

Python 3.12 was used for the existing local environment.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Set database credentials through environment variables rather than editing them into source files:

```bash
export DASFAA_ENGINE=mysql
export DASFAA_MYSQL_HOST=127.0.0.1
export DASFAA_MYSQL_PORT=3306
export DASFAA_MYSQL_USER=dasfaa
export DASFAA_MYSQL_PASSWORD='your-password'
# Optional: export DASFAA_MYSQL_DATABASE=oltp
```

PostgreSQL remains the default engine (`DASFAA_ENGINE=pg`). Review the scripts in `setup/` before running them: they modify database configuration and load substantial datasets.

## Manuscript

Build `paper/main.tex` with a TeX distribution providing LNCS and the packages imported by the manuscript. Figures and generated tables are read from the separately managed results directory.
