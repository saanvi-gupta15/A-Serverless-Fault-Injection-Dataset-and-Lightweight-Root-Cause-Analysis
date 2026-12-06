"""FastAPI request boundary representing a local API Gateway analogue."""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .service import get_order, submit_order

app = FastAPI(
    title="Local Order Processing Simulation",
    version="0.1.0",
    description="A local simulation; it does not call or deploy AWS services.",
)


class OrderRequest(BaseModel):
    sku: str = Field(min_length=1, max_length=80)
    quantity: int = Field(ge=1, le=99)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "local-simulation"}


@app.post("/orders", status_code=202)
def create_order(order: OrderRequest) -> dict[str, str]:
    try:
        return submit_order(sku=order.sku, quantity=order.quantity)
    except Exception as exc:
        # Keep the demo response useful while avoiding raw SQL details in HTTP output.
        raise HTTPException(status_code=503, detail="order intake temporarily unavailable") from exc


@app.get("/orders/{order_id}")
def read_order(order_id: str) -> dict[str, object]:
    order = get_order(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    return order
