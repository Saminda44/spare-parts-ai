"""Hub tests on a tiny hand-made run folder: the SQL is checked against numbers worked out by hand."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from hub import dashboard, marts


@pytest.fixture
def run(tmp_path):
    gold = tmp_path / "gold" / "published"
    feats = tmp_path / "features"
    gold.mkdir(parents=True)
    feats.mkdir()
    orders = pd.DataFrame({
        "Sales_Document": [1, 2, 3, 4, 5],
        "Material": ["P1", "P1", "P2", "P2", "P1"],
        "Order_Quantity_Item": [10, 5, 4, 2, 3],
        "Confirmed_Quantity_Item": [8, 5, 4, 0, 3],
        "Net_Price": [100.0, 100.0, 50.0, 50.0, 100.0],
        "Sales_Type": ["Sale", "Credit", "Cash", "Sale", "Returned"],
        "Sold-to_Party": ["D1", "D1", "D2", "D9", "D1"],
        "Province": ["Western", "Western", "Uva", "Uva", "Western"],
        "Document_Date": ["2026-01-05", "2026-02-10", "2026-02-11", "2026-02-12", "2026-02-13"],
    })
    orders.to_parquet(gold / "gld_mc_spareparts_orders.parquet")
    pd.DataFrame({"Material": ["P1", "P2"], "Material_description": ["PLATE, FRICTION", "FILTER, OIL"]}).to_parquet(
        gold / "gld_stock_position.parquet")
    pd.DataFrame({"Dealer_Code": ["D1", "D2"], "Dealer_Name": ["Demo 1", "Demo 2"], "Province": ["Western", "Uva"],
                  "Type": ["dealer", "dealer"]}).to_parquet(gold / "dealers.parquet")
    pd.DataFrame({"part": ["P1", "P2"], "month": ["2026-03", "2026-03"], "forecast": [6.0, 2.0],
                  "model": ["TSB", "TSB"], "demand_class": ["smooth", "lumpy"]}).to_csv(feats / "feat_forecast.csv", index=False)
    pd.DataFrame({"part": ["P1", "P2"], "abc": ["A", "B"], "xyz": ["Y", "Z"], "fsn": ["F", "S"],
                  "segment": ["AY-F", "BZ-S"], "plan": ["", ""]}).to_csv(feats / "feat_abc_xyz_fsn.csv", index=False)
    pd.DataFrame({"Material": ["P1", "P2"], "description": ["", ""], "part_type": ["wear", "service"],
                  "confidence": [0.9, 0.8]}).to_csv(feats / "feat_part_type.csv", index=False)
    pd.DataFrame({"part": ["P1", "P2"], "abc": ["A", "B"], "forecast_per_month": [6.0, 2.0],
                  "buffer": [4.0, 1.0]}).to_csv(feats / "feat_buffers.csv", index=False)
    pd.DataFrame({"part": ["P1", "P2"], "on_hand": [2, 5], "projected_at_landing": [0, 1], "order_qty": [10, 0],
                  "order_value": [1000.0, 0.0]}).to_csv(feats / "feat_order_proposal.csv", index=False)
    pd.DataFrame({"scenario": ["base", "base", "short"], "family": ["CITY", "CITY", "CITY"], "when": ["now"] * 3,
                  "age": [0, 1, 0], "uio": [100.0, 90.0, 80.0]}).to_csv(feats / "feat_uio_by_age.csv", index=False)
    (feats / "quality_report.json").write_text(json.dumps({"checks": [
        {"table": "gld_mc_spareparts_orders", "check": "key is unique", "severity": "error", "passed": False,
         "failed_rows": 1, "total_rows": 5, "examples": []}]}))
    return tmp_path


def q(con, sql):
    return con.execute(sql).df()


def test_fulfilment_counts_sales_lines_only(run):
    con = marts.build(run / "gold" / "published", run / "features")
    fm = q(con, "SELECT * FROM mart_fulfilment_monthly ORDER BY month")
    assert len(fm) == 2
    feb = fm.iloc[1]
    # February sales lines: 5/5, 4/4, 0/2; the returned line is not demand.
    assert feb.units_ordered == 11 and feb.units_confirmed == 9
    assert feb.fill_rate == pytest.approx(9 / 11, abs=1e-4)
    assert feb.lost_value == pytest.approx(100.0)  # 2 units x 50
    assert fm.iloc[0].lost_value == pytest.approx(200.0)


def test_unknown_dealer_is_kept_and_named(run):
    con = marts.build(run / "gold" / "published", run / "features")
    d = q(con, "SELECT * FROM mart_dealer_performance")
    assert set(d.dealer) == {"D1", "D2", "D9"}
    assert d.set_index("dealer").loc["D9", "dealer_name"] == "unknown dealer"


def test_lost_parts_join_segments_and_types(run):
    con = marts.build(run / "gold" / "published", run / "features")
    lost = q(con, "SELECT * FROM mart_lost_sales_parts").set_index("Material")
    assert lost.loc["P1", "part_type"] == "wear" and lost.loc["P1", "abc"] == "A"
    assert lost.loc["P1", "lost_value"] == pytest.approx(200.0)
    assert lost.loc["P2", "description"] == "FILTER, OIL"


def test_order_plan_and_fleet(run):
    con = marts.build(run / "gold" / "published", run / "features")
    plan = q(con, "SELECT * FROM mart_order_plan").set_index("part_type")
    assert plan.loc["wear", "order_value"] == 1000.0 and plan.loc["wear", "parts_to_order"] == 1
    fleet = q(con, "SELECT * FROM mart_fleet_by_age")
    assert fleet.uio.sum() == 190.0  # base scenario only


def test_missing_dealers_and_quality_are_optional(run):
    (run / "gold" / "published" / "dealers.parquet").unlink()
    (run / "features" / "quality_report.json").unlink()
    con = marts.build(run / "gold" / "published", run / "features")
    assert len(q(con, "SELECT * FROM mart_quality")) == 0
    assert (q(con, "SELECT dealer_name FROM mart_dealer_performance").dealer_name == "unknown dealer").all()


def test_dashboard_renders(run):
    marts.main(["--run", str(run)])
    out = dashboard.build(run)
    page = out.read_text(encoding="utf-8")
    assert page.startswith("<!DOCTYPE html>")
    assert "Fill rate by month" in page and "spare-parts-ml-data-pipeline" in page
    assert "<svg" in page and "Table view" in page
