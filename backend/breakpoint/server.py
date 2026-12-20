"""Breakpoint's own analysis as a small service. Run from this folder:
    uvicorn server:app --host 127.0.0.1 --port 8710
Stateless: the page sends the data it already has; nothing is fetched and no model is called."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

import breakpoint as bp

app = FastAPI(title="breakpoint")
MAX_ROWS = 5000


class Table(BaseModel):
    columns: list[str] = Field(max_length=40)
    rows: list[list[Any]] = Field(max_length=MAX_ROWS)
    records: bool = False  # one row per post, sale or event, not a series


class RunBody(BaseModel):
    table: Table
    id: str = Field(max_length=300)


class ShareBody(BaseModel):
    agree: int = Field(ge=0)
    n: int = Field(ge=0, le=10_000_000)


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.post("/offers")
def offers(table: Table):
    return bp.offers(table.model_dump())


@app.post("/run")
def run(body: RunBody):
    return bp.run(body.table.model_dump(), body.id)


@app.post("/share")
def share(body: ShareBody):
    if body.agree > body.n:
        raise HTTPException(422, "agree is more than n")
    return bp.share(body.agree, body.n)
