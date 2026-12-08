"""Run and score a small, repeatable six-fault RCA experiment under Pytest."""

import json
from pathlib import Path

from serverless_rca.dataset import export_case, load_feature
from serverless_rca.evaluation import run_evaluation
from serverless_rca.faults import FaultConfig, FaultScenario
from serverless_rca.graph import build_graph
from serverless_rca.workload import run_workload


def test_seeded_six_fault_diagnostic_accuracy(local_database: Path, tmp_path: Path):
    """Measure actual local predictions, then independently verify report arithmetic."""
    seeds = (101, 211)
    scenarios = (None, *FaultScenario)
    case_ids = []
    case_dir = tmp_path / "portfolio_cases"
    for seed in seeds:
        for scenario in scenarios:
            fault = FaultConfig(scenario=scenario, seed=seed) if scenario else None
            summary_path = run_workload(count=2, concurrency=1, seed=seed, fault=fault)
            case_id = json.loads(summary_path.read_text(encoding="utf-8"))["experiment_id"]
            paths = export_case(
                case_id,
                database_path=local_database,
                log_path=tmp_path / "application.log",
                output_dir=case_dir,
            )
            feature = load_feature(paths[0])
            trace_by_order = {row["order_id"]: row["trace_id"] for row in feature["orders"]}
            assert all(
                row["trace_id"] == trace_by_order[row["order_id"]]
                for row in feature["logs"]
                if row["order_id"] in trace_by_order
            )
            if scenario is None:
                graph = build_graph(feature)
                kinds = {edge["kind"] for edge in graph["edges"]}
                assert {"enqueue", "consume", "publish", "deliver"} <= kinds
                assert all(edge["evidence"] for edge in graph["edges"])
            case_ids.append(case_id)

    prediction_path, report_path, _, _ = run_evaluation(case_ids, output_dir=case_dir)
    predictions = [
        json.loads(line) for line in prediction_path.read_text(encoding="utf-8").splitlines()
    ]
    labels = {
        case_id: json.loads(
            (case_dir / f"{case_id}.labels.jsonl").read_text(encoding="utf-8")
        )
        for case_id in case_ids
    }
    report = json.loads(report_path.read_text(encoding="utf-8"))
    fault_predictions = [
        prediction for prediction in predictions if labels[prediction["case_id"]]["fault_scenario"]
    ]
    hits = sum(
        prediction["rankings"]["proposed"][0]
        == labels[prediction["case_id"]]["root_component"]
        for prediction in fault_predictions
    )

    assert len(case_ids) == 14 and report["fault_case_count"] == 12
    assert report["healthy_case_count"] == 2
    assert all(report["per_fault"][scenario.value]["cases"] == 2 for scenario in FaultScenario)
    assert report["methods"]["proposed"]["top1"] == hits / 12
    assert all(
        prediction["status"] == "no-observed-incident"
        for prediction in predictions
        if labels[prediction["case_id"]]["fault_scenario"] is None
    )
    assert hits >= 9, "investigate any large drop in local six-fault ranking accuracy"
    print(f"Pytest local RCA experiment: Top-1 {hits}/12 across six faults; seeds={seeds}")
