import pytest

from serverless_rca.settings import validate_workload_request


@pytest.mark.parametrize(
    ("count", "concurrency"),
    [(0, 1), (101, 1), (1, 0), (1, 6)],
)
def test_workload_rejects_values_outside_approved_bounds(count, concurrency):
    with pytest.raises(ValueError):
        validate_workload_request(count, concurrency)


def test_workload_accepts_limit_edges():
    validate_workload_request(1, 1)
    validate_workload_request(100, 5)
