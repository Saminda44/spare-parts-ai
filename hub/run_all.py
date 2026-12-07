"""Run the whole Spare Parts AI chain on one dataset, end to end.

    python -m hub.run_all                       # demo gold tables from the data pipeline
    python -m hub.run_all --gold D:/gold_clean  # your published gold tables instead

Expects the portfolio layout: every project as a sibling folder of this one. Each step
runs a project's own real mode in its own folder (its own code, its own dependencies);
the steps share nothing but files, exactly as the contract describes.

    0  spare-parts-ml-data-pipeline       demo gold -> checks -> published gold
    1  catalogue-pdf-llm-extraction       PDF catalogue -> feat_part_catalogue
    2  parts-text-classification          parts master -> feat_part_type
    3  vehicle-parc-forecasting           unit sales -> feat_uio_by_age
    4  intermittent-demand-forecasting    orders -> feat_forecast, feat_abc_xyz_fsn
    7  inventory-simulation-optimisation  orders + stock + feat_forecast -> feat_buffers, feat_order_proposal
    5  inventory-rl (optional, slow)      orders -> learned policy for the busiest part

Feature tables are collected in ``<run>/features``; ``hub.marts`` and ``hub.dashboard``
build the analytics layer on top.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # the portfolio folder


def step(name: str, project: str, args: list[str], log: list[dict]) -> Path:
    folder = ROOT / project
    env = {**os.environ, "PYTHONPATH": str(folder / "src"), "MLFLOW_DISABLE_AGENT_HINT": "1"}
    t0 = time.time()
    proc = subprocess.run([sys.executable, "-W", "ignore", "-m", *args], cwd=folder, env=env,
                          capture_output=True, text=True)
    log.append({"step": name, "project": project, "seconds": round(time.time() - t0, 1),
                "ok": proc.returncode == 0, "tail": proc.stdout.strip().splitlines()[-3:]})
    status = "ok" if proc.returncode == 0 else "FAILED"
    print(f"[{status}] {name} ({log[-1]['seconds']} s)")
    if proc.returncode != 0:
        print(proc.stderr[-2000:])
        raise SystemExit(f"step failed: {name}")
    return folder


def collect(src: Path, names: list[str], features: Path) -> None:
    for n in names:
        shutil.copy(src / n, features / n)


def main(argv: list[str] | None = None) -> dict:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, help="published gold tables (default: generate demo)")
    parser.add_argument("--out", type=Path, default=Path("run"))
    parser.add_argument("--full", action="store_true", help="include LightGBM and the GRU in forecasting")
    parser.add_argument("--with-rl", action="store_true", help="also train inventory-rl (about 10 minutes)")
    args = parser.parse_args(argv)
    out = args.out.resolve()
    features = out / "features"
    features.mkdir(parents=True, exist_ok=True)
    log: list[dict] = []

    if args.gold:
        gold = args.gold.resolve()
    else:
        step("0 pipeline: demo gold, quality checks, publish", "spare-parts-ml-data-pipeline",
             ["quality.run_checks", "--demo", "--out", str(out / "gold")], log)
        gold = out / "gold" / "published"
        shutil.copy(out / "gold" / "quality_report.json", features / "quality_report.json")

    cat = step("1 catalogue extraction", "catalogue-pdf-llm-extraction", ["catx.pipeline"], log)
    collect(cat / "results", ["feat_part_catalogue.csv"], features)

    ptc = step("2 part types", "parts-text-classification", ["ptc.run", "--data", str(gold)], log)
    collect(ptc / "real_results", ["feat_part_type.csv"], features)

    parc = step("3 vehicle parc", "vehicle-parc-forecasting", ["parc.run", "--data", str(gold)], log)
    collect(parc / "real_results", ["feat_uio_by_age.csv"], features)

    idf_args = ["idf.run", "--data", str(gold)] + ([] if args.full else ["--fast"])
    idf = step("4 demand forecasting", "intermittent-demand-forecasting", idf_args, log)
    collect(idf / "real_results", ["feat_forecast.csv", "feat_abc_xyz_fsn.csv"], features)

    inv = step("7 inventory simulation-optimisation", "inventory-simulation-optimisation",
               ["invopt.run", "--data", str(gold), "--forecast", str(features / "feat_forecast.csv")], log)
    collect(inv / "real_results", ["feat_buffers.csv", "feat_order_proposal.csv", "comparison.csv"], features)

    if args.with_rl:
        step("5 inventory RL", "inventory-rl", ["inventory_rl.run", "--data", str(gold)], log)

    (out / "run_log.json").write_text(json.dumps({"mode": "real" if args.gold else "demo", "gold": str(gold), "steps": log}, indent=2))
    print("features:", sorted(p.name for p in features.iterdir()))
    from hub import dashboard, marts
    marts.main(["--run", str(out), "--gold", str(gold)])
    print("dashboard:", dashboard.build(out))
    return {"gold": gold, "features": features, "log": log}


if __name__ == "__main__":
    main()
