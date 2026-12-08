"""Observed execution graph; asynchronous edges require handoff identifiers."""

from .dataset import OBSERVED_COMPONENTS, validate_case


def build_graph(feature: dict[str, object]) -> dict[str, list[dict[str, object]]]:
    validate_case(feature)
    nodes: dict[str, dict[str, object]] = {}
    edges: list[dict[str, object]] = []
    span_records: dict[str, dict[str, object]] = {}
    for record in feature["logs"]:
        span_id = record["span_id"]
        if not span_id:
            continue
        span_records[span_id] = record
        nodes[span_id] = {
            "id": span_id,
            "kind": "span",
            "timestamp": record["timestamp"],
            "trace_id": record["trace_id"],
            "request_id": record["request_id"],
            "message_id": record["message_id"],
            "event_id": record["event_id"],
            "component": record["component"],
            "operation": record["operation"],
            "outcome": record["outcome"],
            "duration_ms": record["duration_ms"],
            "queue_wait_ms": record["queue_wait_ms"],
        }
    # A parent span is only a synchronous edge when no queue/event handoff ID is
    # present. Worker and router records carry parent IDs for correlation, but
    # their causal hop must be justified by a durable message or event instead.
    for span_id, record in span_records.items():
        parent = record["parent_span_id"]
        if parent in nodes and not record["message_id"] and not record["event_id"]:
            edges.append(
                {
                    "source": parent,
                    "target": span_id,
                    "kind": "sync-parent",
                    "evidence": {"parent_span_id": parent},
                }
            )
    for handoff in feature["handoffs"]:
        producer = handoff.get("producer_span_id")
        if handoff.get("kind") == "work-message" and handoff.get("message_id"):
            message_id = handoff["message_id"]
            node_id = f"message:{message_id}"
            nodes[node_id] = {
                "id": node_id,
                "kind": "work-message",
                "component": "work-queue",
                "message_id": message_id,
                "order_id": handoff["order_id"],
            }
            if producer in nodes:
                edges.append(
                    {
                        "source": producer,
                        "target": node_id,
                        "kind": "enqueue",
                        "evidence": {"message_id": message_id},
                    }
                )
            for span_id, record in span_records.items():
                if record["message_id"] == message_id and record["component"] in (
                    OBSERVED_COMPONENTS - {"api-handler", "work-queue", "event-router"}
                ):
                    edges.append(
                        {
                            "source": node_id,
                            "target": span_id,
                            "kind": "consume",
                            "evidence": {"message_id": message_id},
                        }
                    )
        elif handoff.get("kind") == "outbox-event" and handoff.get("event_id"):
            event_id = handoff["event_id"]
            node_id = f"event:{event_id}"
            nodes[node_id] = {
                "id": node_id,
                "kind": "outbox-event",
                "component": "event-router",
                "event_id": event_id,
                "message_id": handoff["message_id"],
                "order_id": handoff["order_id"],
            }
            if producer in nodes:
                edges.append(
                    {
                        "source": producer,
                        "target": node_id,
                        "kind": "publish",
                        "evidence": {"event_id": event_id},
                    }
                )
            for span_id, record in span_records.items():
                if record["event_id"] == event_id and record["component"] == "event-router":
                    edges.append(
                        {
                            "source": node_id,
                            "target": span_id,
                            "kind": "deliver",
                            "evidence": {"event_id": event_id},
                        }
                    )
    return {
        "nodes": [nodes[key] for key in sorted(nodes)],
        "edges": sorted(edges, key=lambda e: (e["source"], e["target"], e["kind"])),
    }
