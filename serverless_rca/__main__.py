"""PowerShell-friendly command line for the healthy Block 1 flow."""

import argparse
from pathlib import Path

import uvicorn

from .cleanup import preview_generated_file, remove_generated_file
from .dataset import export_case
from .db import connect
from .evaluation import run_evaluation
from .faults import FaultConfig, FaultScenario
from .rca import save_prediction
from .router import drain_outbox
from .settings import DATABASE_PATH
from .worker import drain_work, process_one, request_manual_replay
from .workload import run_workload


def main() -> int:
    parser = argparse.ArgumentParser(prog="serverless-rca")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="create the local SQLite schema")
    serve = commands.add_parser("serve", help="start the local FastAPI interface")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    workload = commands.add_parser(
        "workload", help="run a bounded healthy or single-fault workload"
    )
    workload.add_argument("--count", type=int, default=10)
    workload.add_argument("--concurrency", type=int, default=2)
    workload.add_argument("--seed", type=int, default=17)
    workload.add_argument(
        "--fault",
        choices=[scenario.value for scenario in FaultScenario],
        help="inject exactly one local fault scenario; omitted means healthy control",
    )
    workload.add_argument(
        "--persistent",
        action="store_true",
        help="repeat transient fault on all automatic attempts",
    )
    workload.add_argument("--cold-start-workers", type=int, default=3)
    workload.add_argument("--cold-start-delay-ms", type=int, default=35)
    workload.add_argument("--downstream-delay-ms", type=int, default=150)
    workload.add_argument("--deadline-ms", type=int, default=100)
    workload.add_argument("--throttle-capacity", type=int, default=0)
    commands.add_parser("worker-once", help="process one queued order")
    commands.add_parser("route-once", help="dispatch one local outbox event")
    replay = commands.add_parser("replay", help="explicitly replay one exhausted DLQ message once")
    replay.add_argument("--message-id", required=True)
    replay.add_argument("--operator", required=True)
    replay.add_argument("--reason", required=True)
    dataset = commands.add_parser(
        "dataset", help="export one completed experiment as label-isolated cases"
    )
    dataset.add_argument("--experiment-id", required=True)
    rca = commands.add_parser("rca", help="rank components from a feature JSONL file")
    rca.add_argument("--features", required=True)
    evaluation = commands.add_parser(
        "evaluate", help="seal predictions, then score completed feature/label cases"
    )
    evaluation.add_argument("--case-id", action="append", required=True)
    cleanup = commands.add_parser(
        "cleanup", help="preview one selected generated file; deletion needs an exact digest"
    )
    cleanup.add_argument("--file", required=True, help="one generated filename under outputs")
    cleanup.add_argument("--execute", action="store_true", help="delete only this reviewed file")
    cleanup.add_argument("--confirm-sha256", help="SHA-256 shown by the prior preview")
    args = parser.parse_args()

    if args.command == "init":
        connection = connect(DATABASE_PATH)
        connection.close()
        print(f"Initialized local simulation database: {DATABASE_PATH}")
    elif args.command == "serve":
        uvicorn.run("serverless_rca.api:app", host=args.host, port=args.port)
    elif args.command == "workload":
        fault = (
            FaultConfig(
                scenario=FaultScenario(args.fault),
                seed=args.seed,
                persistent=args.persistent,
                cold_start_workers=args.cold_start_workers,
                cold_start_delay_ms=args.cold_start_delay_ms,
                downstream_delay_ms=args.downstream_delay_ms,
                deadline_ms=args.deadline_ms,
                throttle_capacity=args.throttle_capacity,
            )
            if args.fault
            else None
        )
        path = run_workload(
            count=args.count, concurrency=args.concurrency, seed=args.seed, fault=fault
        )
        print(f"Workload complete. Summary: {path}")
    elif args.command == "worker-once":
        result = drain_work(max_messages=1)
        print(f"Worker result: {result}")
    elif args.command == "route-once":
        result = drain_outbox(max_events=1)
        print(f"Published local events: {result}")
    elif args.command == "replay":
        replay_id = request_manual_replay(
            message_id=args.message_id,
            operator=args.operator,
            reason=args.reason,
        )
        result = process_one(message_id=args.message_id)
        print(f"Replay request {replay_id}: {result}")
    elif args.command == "dataset":
        paths = export_case(args.experiment_id)
        print("Exported feature, label and CSV files:")
        for path in paths:
            print(path)
    elif args.command == "rca":
        path = save_prediction(Path(args.features))
        print(f"RCA prediction: {path}")
    elif args.command == "evaluate":
        paths = run_evaluation(args.case_id)
        print("Sealed predictions, evaluation report, CSV and SVG chart:")
        for path in paths:
            print(path)
    elif args.command == "cleanup":
        if args.execute:
            if not args.confirm_sha256:
                raise ValueError("--execute requires --confirm-sha256 from a preview")
            result = remove_generated_file(args.file, expected_sha256=args.confirm_sha256)
            print(f"Removed exactly one reviewed generated file: {result}")
        else:
            if args.confirm_sha256:
                raise ValueError("--confirm-sha256 requires --execute")
            result = preview_generated_file(args.file)
            print(f"Preview only; no file was deleted: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
