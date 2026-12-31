"""Local single-page HTTP -> Triton gRPC bridge for the P160 profile."""

import asyncio
import json
import os
import uuid
from contextlib import asynccontextmanager

import aiohttp
import numpy as np
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from tritonclient.grpc import aio as grpc

MODEL = "layout-parsing"


def _int_env(name, default):
    value = int(os.getenv(name, str(default)))
    if value < 1:
        raise ValueError(f"{name} must be positive")
    return value


@asynccontextmanager
async def lifespan(app):
    triton_url = os.getenv("HPS_TRITON_URL", "127.0.0.1:39723")
    concurrency = _int_env("HPS_MAX_CONCURRENT_INFERENCE_REQUESTS", 160)
    timeout = _int_env("HPS_INFERENCE_TIMEOUT", 600)
    max_body_bytes = _int_env("HPS_MAX_BODY_MB", 64) * 1024 * 1024
    app.state.slots = asyncio.Semaphore(concurrency)
    app.state.timeout = timeout
    app.state.max_body_bytes = max_body_bytes
    client = grpc.InferenceServerClient(
        url=triton_url,
        keepalive_options=grpc.KeepAliveOptions(keepalive_timeout_ms=timeout * 1000),
    )
    app.state.triton = client
    try:
        yield
    finally:
        await client.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)


@app.get("/health/ready")
async def ready():
    try:
        if not await app.state.triton.is_model_ready(MODEL, client_timeout=5):
            raise HTTPException(503, "Layout model not ready")
        timeout = aiohttp.ClientTimeout(total=5)
        async with (
            aiohttp.ClientSession(timeout=timeout, trust_env=False) as session,
            session.get(os.environ["DTOCR_VLLM_URL"] + "/models", allow_redirects=False) as r,
        ):
            if r.status != 200 or os.environ["DTOCR_MODEL"] not in {m["id"] for m in (await r.json())["data"]}:
                raise HTTPException(503, "Unexpected vLLM model")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - report backend unavailability as 503
        raise HTTPException(503, f"Service not ready: {type(exc).__name__}") from exc
    return {"ready": True, "model": os.environ["DTOCR_MODEL"]}


@app.post("/layout-parsing")
async def parse(request: Request):
    limit = request.app.state.max_body_bytes
    length = request.headers.get("content-length")
    if length is not None:
        try:
            declared = int(length)
        except ValueError as exc:
            raise HTTPException(400, "Invalid Content-Length header") from exc
        if declared > limit:
            raise HTTPException(413, "Request exceeds body size limit")
    raw_body = await request.body()
    if len(raw_body) > limit:
        raise HTTPException(413, "Request exceeds body size limit")
    try:
        data = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(400, "Expected a JSON object") from exc
    if not isinstance(data, dict) or not isinstance(data.get("file"), str):
        raise HTTPException(400, "Expected a base64 encoded page")

    log_id = data.get("logId") if isinstance(data.get("logId"), str) else uuid.uuid4().hex
    body = json.dumps({"file": data["file"], "logId": log_id}).encode()
    tensor = grpc.InferInput("input", [1, 1], "BYTES")
    tensor.set_data_from_numpy(np.array([[body]], dtype=object))

    try:
        async with request.app.state.slots:
            result = await request.app.state.triton.infer(
                MODEL, [tensor], client_timeout=request.app.state.timeout
            )
    except asyncio.TimeoutError:
        return JSONResponse(
            status_code=504,
            content={"logId": log_id, "errorCode": 504, "errorMsg": "Gateway timeout"},
        )
    except grpc.InferenceServerException as exc:
        msg = str(exc)
        if "Deadline Exceeded" in msg:
            return JSONResponse(
                status_code=504,
                content={"logId": log_id, "errorCode": 504, "errorMsg": "Gateway timeout"},
            )
        return JSONResponse(
            status_code=500,
            content={"logId": log_id, "errorCode": 500, "errorMsg": msg[:240] or "Triton inference error"},
        )
    return Response(content=result.as_numpy("output").item(), media_type="application/json")
