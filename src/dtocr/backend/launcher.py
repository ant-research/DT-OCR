"""Run one loopback vLLM replica per GPU for dtocr-1.0."""

import os
import signal
import socket
import subprocess
import threading
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

MODEL = "dtocr-1.0"
GPUS = tuple(range(8))


@contextmanager
def servers(weights, work, port, gpu_ids=GPUS, *, processes=None):
    if not 1024 <= port <= 65535 - len(gpu_ids) + 1:
        raise ValueError("Invalid base port")
    for offset in range(len(gpu_ids)):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", port + offset))
    if processes is None:
        processes = []
    logs = []
    try:
        ports = start_vllm_server(str(weights), MODEL, port, gpu_ids, processes, logs, work / "vllm")
        yield ports
    finally:
        stop_vllm_replicas(processes, logs)


def wait_for_service(port, proc, timeout=1200, interval=5):
    url = f"http://127.0.0.1:{port}/v1/models"
    no_proxy = urllib.request.ProxyHandler({})
    opener = urllib.request.build_opener(no_proxy)
    start = time.time()
    while time.time() - start < timeout:
        if proc.poll() is not None:
            return False, int(time.time() - start)
        try:
            req = urllib.request.Request(url, method="GET")
            with opener.open(req, timeout=5) as resp:
                if resp.status == 200:
                    return True, int(time.time() - start)
        except Exception:
            pass
        time.sleep(interval)
    return False, int(time.time() - start)


def start_vllm_server(model_path, served_name, port, gpu_ids, processes, log_handles, log_dir):
    log_dir = Path(log_dir)
    log_dir.mkdir()
    batch_invariant = os.environ.get("VLLM_BATCH_INVARIANT", "0")
    extra_args = ["--trust-remote-code", "--host", "127.0.0.1"]
    if batch_invariant == "1":
        extra_args += ["--attention-backend", "FLASH_ATTN"]
    ports = []
    print(f"  Starting {len(gpu_ids)} vLLM replica(s) for {served_name}...")
    for i, gpu_id in enumerate(gpu_ids):
        port_i = port + i
        ports.append(port_i)
        cmd = [
            "vllm",
            "serve",
            model_path,
            "--served-model-name",
            served_name,
            "--port",
            str(port_i),
            "--tensor-parallel-size",
            "1",
            "--gpu-memory-utilization",
            "0.85",
            "--max-num-seqs",
            "2048",
            "--uvicorn-log-level",
            "warning",
        ] + extra_args
        log_path = log_dir / f"vllm_{served_name}_gpu{gpu_id}_port{port_i}.log"
        log_fh = open(log_path, "w")
        log_handles.append(log_fh)
        env = os.environ.copy()
        env["CUDA_VISIBLE_DEVICES"] = str(gpu_id)
        env["OMP_NUM_THREADS"] = "8"
        env["MKL_NUM_THREADS"] = "8"
        env["VLLM_BATCH_INVARIANT"] = batch_invariant
        print(f"    [{i + 1}/{len(gpu_ids)}] GPU {gpu_id} | port {port_i}")
        proc = subprocess.Popen(
            cmd,
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        processes.append(proc)
        time.sleep(6)
    print("  Waiting for replicas to be ready...")
    results = {}

    def _wait(idx, port, proc):
        ok, elapsed = wait_for_service(port, proc)
        results[idx] = (ok, elapsed)

    threads = []
    for idx, (port_i, proc) in enumerate(zip(ports, processes)):
        t = threading.Thread(target=_wait, args=(idx, port_i, proc))
        t.start()
        threads.append(t)
    for t in threads:
        t.join()
    failed = []
    for idx in sorted(results):
        ok, elapsed = results[idx]
        status = "ready" if ok else "FAILED"
        print(f"    GPU {gpu_ids[idx]} | port {ports[idx]} | {status} ({elapsed}s)")
        if not ok:
            failed.append(f"GPU {gpu_ids[idx]} port {ports[idx]}")
    if failed:
        raise RuntimeError("vLLM replicas failed:\n" + "\n".join(f"  - {f}" for f in failed))
    print("  All replicas ready!")
    return ports


def stop_vllm_replicas(processes, log_handles):
    for proc in processes:
        if proc.poll() is not None:
            continue
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, OSError, PermissionError):
            pass
    for proc in processes:
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                proc.wait(timeout=5)
            except (ProcessLookupError, OSError, PermissionError, subprocess.TimeoutExpired):
                pass
    for fh in log_handles:
        try:
            fh.close()
        except Exception:
            pass


def main():
    """Run only the replicas created here until interrupted or a replica exits."""
    import argparse
    import tempfile

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="Local merged checkpoint directory")
    parser.add_argument("--manifest", type=Path, help="Optional sha256sum manifest to verify weights")
    parser.add_argument("--gpus", default="0", help="Comma-separated physical device IDs")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--log-dir", type=Path, default=Path("runs"))
    args = parser.parse_args()
    try:
        devices = [int(x) for x in args.gpus.split(",")]
    except ValueError:
        parser.error("Use numerical GPU IDs, e.g. --gpus 0,2")
    if len(devices) != len(set(devices)) or min(devices) < 0:
        parser.error("GPU IDs must be unique and non-negative")
    if not (args.model / "model.safetensors").is_file():
        parser.error("Expected a directory containing model.safetensors")
    if args.manifest is not None:
        subprocess.run(["sha256sum", "--quiet", "-c", args.manifest.resolve()], cwd=args.model, check=True)
    args.log_dir.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=args.log_dir, prefix="backend-"))
    print(f"Backend logs: {folder / 'vllm'}", flush=True)

    def stop(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        processes = []
        with servers(args.model.resolve(), folder, args.port, devices, processes=processes) as ports:
            print("DTOCR_VLLM_URL=" + ",".join(f"http://127.0.0.1:{p}/v1" for p in ports), flush=True)
            while True:
                time.sleep(5)
                for port, proc in zip(ports, processes, strict=True):
                    if proc.poll() is not None:
                        raise RuntimeError(f"Replica on port {port} exited with status {proc.returncode}")
    except KeyboardInterrupt:
        print("Stopped local replicas")


if __name__ == "__main__":
    main()
