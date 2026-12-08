"""Seeded, local fault policies used by Block 2 experiments."""

import json
import time
from dataclasses import dataclass
from enum import StrEnum


class FaultScenario(StrEnum):
    THROTTLING = "throttling"
    TIMEOUT = "timeout"
    COLD_START_STORM = "cold-start-storm"
    DOWNSTREAM_5XX = "downstream-5xx"
    IAM_DENIAL = "iam-denial"
    POISON_MESSAGE = "poison-message"


class SimulatedFailure(RuntimeError):
    def __init__(
        self,
        category: str,
        detail: str,
        *,
        permanent: bool = False,
        observed_delay_ms: int | None = None,
        source_component: str = "order-worker",
        context: dict[str, object] | None = None,
    ):
        super().__init__(detail)
        self.category = category
        self.permanent = permanent
        self.observed_delay_ms = observed_delay_ms
        self.source_component = source_component
        self.context = context or {}


@dataclass(frozen=True)
class LocalPermissionPolicy:
    """Exact local principal/action/resource rules; unrelated to AWS IAM evaluation."""

    allow_rules: frozenset[tuple[str, str, str]] = frozenset()

    def permits(self, principal: str, action: str, resource: str) -> bool:
        return (principal, action, resource) in self.allow_rules or (
            principal,
            action,
            "*",
        ) in self.allow_rules


@dataclass(frozen=True)
class FaultConfig:
    scenario: FaultScenario | None = None
    seed: int = 17
    persistent: bool = False
    cold_start_workers: int = 3
    cold_start_delay_ms: int = 35
    downstream_delay_ms: int = 150
    deadline_ms: int = 100
    throttle_capacity: int = 0

    @property
    def target(self) -> str | None:
        return (
            {
                FaultScenario.THROTTLING: "worker.admission",
                FaultScenario.TIMEOUT: "worker.downstream_call",
                FaultScenario.COLD_START_STORM: "worker.initialization",
                FaultScenario.DOWNSTREAM_5XX: "simulated.payment_dependency",
                FaultScenario.IAM_DENIAL: "worker.order:process",
                FaultScenario.POISON_MESSAGE: "work_queue.command_validation",
            }.get(self.scenario)
            if self.scenario
            else None
        )

    def validate(self) -> None:
        if not 1 <= self.cold_start_workers <= 100:
            raise ValueError("cold-start worker count must be between 1 and 100")
        if not 0 <= self.cold_start_delay_ms <= 2000:
            raise ValueError("cold-start delay must be between 0 and 2000 ms")
        if not 0 <= self.downstream_delay_ms <= 2000:
            raise ValueError("downstream delay must be between 0 and 2000 ms")
        if not 1 <= self.deadline_ms <= 2000:
            raise ValueError("operation deadline must be between 1 and 2000 ms")
        if not 0 <= self.throttle_capacity <= 100:
            raise ValueError("throttle capacity must be between 0 and 100 messages")


class FaultInjector:
    """Applies one configured scenario; persistent mode repeats it per attempt."""

    def __init__(
        self, config: FaultConfig, permission_policy: LocalPermissionPolicy | None = None
    ):
        config.validate()
        self.config = config
        self._cold_slots: set[int] = set()
        self._message_slots: dict[str, int] = {}
        self._next_slot = 0
        self._permission_policy = permission_policy or LocalPermissionPolicy()

    def _active(self, attempt_number: int) -> bool:
        return self.config.persistent or attempt_number == 1

    def before_order_effect(self, message: dict[str, object]) -> dict[str, object]:
        """Apply configured delay/error and return cold/warm observation context."""
        scenario = self.config.scenario
        attempt = int(message["attempt_count"])
        msg_id = str(message["message_id"])
        if scenario is FaultScenario.COLD_START_STORM:
            if msg_id not in self._message_slots:
                sequence = message.get("sequence_number")
                slot = self._next_slot if sequence is None else int(sequence)
                self._message_slots[msg_id] = slot % self.config.cold_start_workers
                if sequence is None:
                    self._next_slot += 1
            slot = self._message_slots[msg_id]
            cold = attempt == 1 and slot not in self._cold_slots
            if cold:
                self._cold_slots.add(slot)
                delay_ms = self.config.cold_start_delay_ms
                time.sleep(delay_ms / 1000)
                if delay_ms > self.config.deadline_ms:
                    raise SimulatedFailure(
                        "timeout",
                        f"cold initialization took {delay_ms} ms; deadline was "
                        f"{self.config.deadline_ms} ms",
                        observed_delay_ms=delay_ms,
                        source_component="worker-initialization",
                        context={"worker_slot": slot},
                    )
                return {
                    "worker_state": "cold",
                    "worker_slot": slot,
                    "initialization_ms": delay_ms,
                    "injected": True,
                }
            return {
                "worker_state": "warm",
                "worker_slot": slot,
                "initialization_ms": 0,
                "injected": False,
            }

        queue_depth = int(message.get("queue_depth", 1))
        if (
            scenario is FaultScenario.THROTTLING
            and self._active(attempt)
            and queue_depth > self.config.throttle_capacity
        ):
            detail = (
                f"simulated admission depth {queue_depth} exceeds capacity "
                f"{self.config.throttle_capacity}"
            )
            raise SimulatedFailure(
                "throttling",
                detail,
                source_component="worker-admission",
                context={"queue_depth": queue_depth, "capacity": self.config.throttle_capacity},
            )
        injected = scenario is FaultScenario.TIMEOUT and self._active(attempt)
        if injected:
            delay_ms = self.config.downstream_delay_ms
            time.sleep(delay_ms / 1000)
            if delay_ms >= self.config.deadline_ms:
                raise SimulatedFailure(
                    "timeout",
                    f"simulated downstream operation took {delay_ms} ms; deadline was "
                    f"{self.config.deadline_ms} ms",
                    source_component="downstream-call",
                )
        if scenario is FaultScenario.DOWNSTREAM_5XX and self._active(attempt):
            raise SimulatedFailure(
                "downstream_5xx",
                "simulated payment dependency returned HTTP 503",
                source_component="payment-dependency",
            )
        if scenario is FaultScenario.IAM_DENIAL and self._active(attempt):
            principal, action, resource = "worker-role", "order:process", str(message["order_id"])
            if not self._permission_policy.permits(principal, action, resource):
                raise SimulatedFailure(
                    "iam_denial",
                    f"principal {principal} is denied action {action} on {resource}",
                    permanent=True,
                    source_component="permission-policy",
                    context={"principal": principal, "action": action, "resource": resource},
                )
        if scenario is FaultScenario.POISON_MESSAGE:
            try:
                payload = json.loads(str(message["payload_json"]))
            except ValueError, TypeError:
                payload = None
            if (
                not isinstance(payload, dict)
                or payload.get("type") != "ProcessOrder"
                or payload.get("order_id") != message["order_id"]
            ):
                raise SimulatedFailure(
                    "poison_message",
                    "work command is malformed or missing required fields",
                    permanent=True,
                    source_component="command-validator",
                )
        return {"worker_state": "warm", "initialization_ms": 0, "injected": injected}
