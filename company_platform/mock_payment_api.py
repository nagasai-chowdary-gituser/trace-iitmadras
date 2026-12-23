"""Stand-in for an external payment provider. Allows bursts of 25 items, refilled at 25/second."""
import time

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

CAPACITY = REFILL_PER_SECOND = 25
app = FastAPI()
bucket = {"tokens": float(CAPACITY), "at": time.monotonic()}


class Charge(BaseModel):
    reference: int
    amount: float | None = None
    currency: str


class Batch(BaseModel):
    charges: list[Charge]


@app.post("/v1/charges")
async def charge(batch: Batch):
    now = time.monotonic()
    bucket["tokens"] = min(CAPACITY, bucket["tokens"] + (now - bucket["at"]) * REFILL_PER_SECOND)
    bucket["at"] = now
    if len(batch.charges) > bucket["tokens"]:
        return JSONResponse(status_code=429, headers={"Retry-After": "1"}, content={
            "error": "rate_limited",
            "message": f"burst limit is {CAPACITY} items, request had {len(batch.charges)}"})
    bucket["tokens"] -= len(batch.charges)
    return {"accepted": [c.reference for c in batch.charges]}
