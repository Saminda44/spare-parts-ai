# Spare Parts AI

[![CI](https://github.com/Saminda44/spare-parts-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/Saminda44/spare-parts-ai/actions/workflows/ci.yml) ![Python 3.12](https://img.shields.io/badge/python-3.12-blue) [![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

An end-to-end AI system for a motorcycle spare parts business: from raw ERP extracts to a
monthly order proposal. It is split into nine repositories, one per problem, that connect
through files. This repository is the hub. It runs the whole chain on one dataset, builds
the KPI marts in SQL, and renders a dashboard.

![Dashboard](docs/dashboard.png)

*Every figure on this page comes from synthetic demo data. The design comes from a system I
built on real dealer data at AMW (Yamaha distributor, Sri Lanka). That code and data stay
private. These repositories are clean re-implementations.*

## How the projects connect

```
LAYER 0  DATA        spare-parts-ml-data-pipeline     raw → bronze → silver → GOLD (+ quality checks)
                                   │ gold tables (contract)
LAYER 1  ANALYTICS   spare-parts-ai  (this repo)      SQL KPI marts · fulfilment & lost sales · dashboard
                                   │
LAYER 2  ML          1 catalogue-pdf-llm-extraction   catalogue PDFs → feat_part_catalogue
                     2 parts-text-classification      descriptions → feat_part_type
                     3 vehicle-parc-forecasting       unit sales → feat_uio_by_age
                     4 intermittent-demand-forecasting orders → feat_forecast, feat_abc_xyz_fsn
                     5 inventory-rl                   orders → learned ordering policy
                     6 forecast-monitoring-mlops      watches forecasts after they ship
                     7 inventory-simulation-optimisation orders + stock + feat_forecast
                                                       → feat_buffers, feat_order_proposal
```

- **One contract.** The gold tables and the `feat_*` hand-off tables are defined once, in
  [`contracts/gold_tables.yaml`](contracts/gold_tables.yaml): columns, types, which project
  produces each table and which ones read it. Each project reads only the columns it needs
  and checks them before it runs.
- **Each project runs on its own.** Every repo has its own demo data, tests and README, so it
  can be cloned and run alone. Together they hand results to each other as files: the demand
  forecast feeds the stock optimiser, and the part types and segments feed the marts.
- **Demo mode and real mode share one code path.** Without arguments each project generates
  synthetic data. Pointed at published gold tables (`--data`), it runs the same code on real
  data and writes to a git-ignored `real_results/` folder. Personal data (VIN, customer IDs)
  is dropped when the data is read.

| # | Project | What it does | Demo headline |
|---|---|---|---|
| 0 | [spare-parts-ml-data-pipeline](https://github.com/Saminda44/spare-parts-ml-data-pipeline) | Databricks medallion pipeline; data-quality checks, quarantine, supersession chains | Planted bad rows quarantined; supersession loops and conflicts found |
| 1 | [catalogue-pdf-llm-extraction](https://github.com/Saminda44/catalogue-pdf-llm-extraction) | Parts catalogue PDFs → validated part table; geometry first, LLM fallback; part search | Search: recall@5 0.92, MRR 0.75 |
| 2 | [parts-text-classification](https://github.com/Saminda44/parts-text-classification) | Part type from short descriptions with weak supervision | 91.0% accuracy at full coverage; 87% accepted automatically at 95% accuracy |
| 3 | [vehicle-parc-forecasting](https://github.com/Saminda44/vehicle-parc-forecasting) | Unit sales forecast + survival → bikes on the road by age | Sales WAPE 3.1% vs 4.9% (last year); censored median life 14.0 y (true 13.3) |
| 4 | [intermittent-demand-forecasting](https://github.com/Saminda44/intermittent-demand-forecasting) | Croston/SBA/TSB, LightGBM, GRU; rolling-origin backtest; ABC–XYZ–FSN | RMSSE −9.2% vs 6-month moving average |
| 5 | [inventory-rl](https://github.com/Saminda44/inventory-rl) | Gymnasium env; DQN from scratch and PPO vs (s,S) | DQN within 1.4% of tuned (s,S), beats the rule of thumb |
| 6 | [forecast-monitoring-mlops](https://github.com/Saminda44/forecast-monitoring-mlops) | Drift detection, shadow challenger, MLflow registry, FastAPI | Post-drift WAPE 33.2% vs 37.1% (scheduled), 0 false alarms |
| 7 | [inventory-simulation-optimisation](https://github.com/Saminda44/inventory-simulation-optimisation) | Fill-rate buffers tested in a Monte Carlo simulator; monthly order proposal | Same service per class with 19% less stock |

## Run the whole chain

Clone every repository into one folder, side by side, and install each one:

```bash
mkdir portfolio && cd portfolio
for r in spare-parts-ai spare-parts-ml-data-pipeline catalogue-pdf-llm-extraction \
         parts-text-classification vehicle-parc-forecasting intermittent-demand-forecasting \
         inventory-rl forecast-monitoring-mlops inventory-simulation-optimisation; do
  git clone https://github.com/Saminda44/$r
done
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
for r in */; do pip install -e "$r"; done

cd spare-parts-ai
python -m hub.run_all                  # demo: about 15 seconds
python -m hub.run_all --full           # adds LightGBM and the GRU to the forecast backtest
python -m hub.run_all --with-rl        # also trains the RL agents (about 10 minutes)
python -m hub.run_all --gold D:/gold   # your own published gold tables instead of the demo
```

`run_all` runs each project in its own folder, as a separate process, and collects the
hand-off tables in `run/features`. Then it builds the marts and writes
`run/dashboard.html`. Open that file in any browser; it needs no server.

To rebuild only the analytics layer:

```bash
python -m hub.marts --run run          # run/marts.duckdb + one CSV per mart
python -m hub.dashboard --run run      # run/dashboard.html
```

## The marts (DuckDB SQL)

All SQL is in [`hub/marts.sql`](hub/marts.sql). Only sales lines count as demand; returned
lines do not.

| Mart | Question it answers |
|---|---|
| `mart_fulfilment_monthly` | What did dealers order each month, what was confirmed, and what did unfilled orders cost? |
| `mart_dealer_performance` | Which dealers order most, how well are they served, and how do they rank within their province? |
| `mart_lost_sales_parts` | Which parts lose the most value to unfilled orders, and what segment and part type are they? |
| `mart_abc_xyz` | How many parts, and how much demand value, sit in each ABC × XYZ cell? |
| `mart_order_plan` | What does this month's order proposal buy, by part type and ABC class? |
| `mart_fleet_by_age` | How many bikes are on the road at each age (base survival scenario)? |
| `mart_quality` | Which data-quality checks failed on the gold tables? |

## Repository layout

```
hub/
  run_all.py     runs the projects in order and collects the feat_* tables
  marts.sql      the KPI marts
  marts.py       loads gold + feature tables into DuckDB and runs marts.sql
  dashboard.py   static HTML dashboard: inline SVG charts, tooltips, a table view under each chart
tests/           marts checked against hand-worked numbers; dashboard build
```

```bash
pip install -e ".[dev]"
pytest
```

## License

MIT
