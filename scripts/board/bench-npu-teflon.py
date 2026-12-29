#!/usr/bin/env python3
"""Benchmark RK3588 Rocket NPU (Mesa Teflon) vs CPU using TFLite/LiteRT."""

from __future__ import annotations

import argparse
import pathlib
import statistics
import sys
import tarfile
import time
import urllib.request

import numpy as np

try:
    from ai_edge_litert.interpreter import Interpreter, load_delegate

    RUNTIME_NAME = "ai_edge_litert"
except ImportError:
    try:
        from tflite_runtime.interpreter import Interpreter, load_delegate

        RUNTIME_NAME = "tflite_runtime"
    except ImportError as exc:  # pragma: no cover
        raise SystemExit(
            "Neither ai_edge_litert nor tflite_runtime is installed."
        ) from exc

DEFAULT_MODEL_URL = (
    "https://storage.googleapis.com/download.tensorflow.org/models/"
    "mobilenet_v1_2018_02_22/mobilenet_v1_1.0_224_quant.tgz"
)
DEFAULT_MODEL_PATH = pathlib.Path("/opt/npu-bench/mobilenet_v1_1.0_224_quant.tflite")
DEFAULT_DELEGATE = "/usr/lib/teflon/libteflon.so"


def ensure_model(model_path: pathlib.Path, allow_download: bool) -> pathlib.Path:
    if model_path.is_file():
        return model_path
    if not allow_download:
        raise SystemExit(f"Model not found: {model_path} (pass --download to fetch it)")
    model_path.parent.mkdir(parents=True, exist_ok=True)
    tgz_path = model_path.parent / "mobilenet_v1_1.0_224_quant.tgz"
    print(f"Downloading model to {tgz_path} ...")
    urllib.request.urlretrieve(DEFAULT_MODEL_URL, tgz_path)
    with tarfile.open(tgz_path, "r:gz") as tf:
        tf.extractall(path=model_path.parent)
    if not model_path.is_file():
        raise SystemExit(f"Expected model file missing after extract: {model_path}")
    return model_path


def make_input(details: dict) -> np.ndarray:
    shape = tuple(int(d) for d in details["shape"])
    dtype = details["dtype"]
    rng = np.random.default_rng(42)
    if np.issubdtype(dtype, np.uint8):
        return rng.integers(0, 256, size=shape, dtype=np.uint8)
    if np.issubdtype(dtype, np.int8):
        return rng.integers(-128, 128, size=shape, dtype=np.int8)
    return rng.random(size=shape, dtype=np.float32)


def run_benchmark(
    model_path: pathlib.Path,
    input_data: np.ndarray,
    warmup: int,
    runs: int,
    threads: int,
    delegate_path: str | None = None,
) -> tuple[list[float], np.ndarray]:
    if delegate_path:
        delegates = [load_delegate(delegate_path)]
        interp = Interpreter(
            model_path=str(model_path),
            experimental_delegates=delegates,
            num_threads=1,
        )
    else:
        interp = Interpreter(model_path=str(model_path), num_threads=threads)

    interp.allocate_tensors()
    in_det = interp.get_input_details()[0]
    out_det = interp.get_output_details()[0]

    for _ in range(warmup):
        interp.set_tensor(in_det["index"], input_data)
        interp.invoke()

    latencies_ms: list[float] = []
    for _ in range(runs):
        interp.set_tensor(in_det["index"], input_data)
        t0 = time.perf_counter()
        interp.invoke()
        t1 = time.perf_counter()
        latencies_ms.append((t1 - t0) * 1000.0)

    output = interp.get_tensor(out_det["index"]).copy()
    return latencies_ms, output


def summarize(latencies_ms: list[float]) -> dict[str, float]:
    sorted_l = sorted(latencies_ms)
    mean_ms = statistics.fmean(sorted_l)
    median_ms = statistics.median(sorted_l)
    p95_idx = min(len(sorted_l) - 1, int(round(0.95 * (len(sorted_l) - 1))))
    p95_ms = sorted_l[p95_idx]
    min_ms = sorted_l[0]
    fps = 1000.0 / mean_ms if mean_ms > 0 else 0.0
    return {
        "mean_ms": mean_ms,
        "median_ms": median_ms,
        "p95_ms": p95_ms,
        "min_ms": min_ms,
        "fps": fps,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark RK3588 Rocket NPU (Mesa Teflon) vs CPU"
    )
    parser.add_argument("--model", type=pathlib.Path, default=DEFAULT_MODEL_PATH)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--delegate", default=DEFAULT_DELEGATE)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--runs", type=int, default=50)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()

    model_path = ensure_model(args.model, args.download)
    probe = Interpreter(model_path=str(model_path), num_threads=1)
    probe.allocate_tensors()
    in_det = probe.get_input_details()[0]
    input_data = make_input(in_det)

    print(f"Runtime : {RUNTIME_NAME}")
    print(f"Model   : {model_path}")
    print(f"Input   : shape={tuple(int(d) for d in in_det['shape'])} dtype={in_det['dtype'].__name__}")
    print(f"Delegate: {args.delegate}")
    print(f"Runs    : warmup={args.warmup}, runs={args.runs}, cpu_threads={args.threads}")

    cpu_lat, cpu_out = run_benchmark(
        model_path, input_data, warmup=args.warmup, runs=args.runs, threads=args.threads
    )
    npu_lat, npu_out = run_benchmark(
        model_path,
        input_data,
        warmup=args.warmup,
        runs=args.runs,
        threads=1,
        delegate_path=args.delegate,
    )

    cpu_s = summarize(cpu_lat)
    npu_s = summarize(npu_lat)
    speedup = cpu_s["mean_ms"] / npu_s["mean_ms"] if npu_s["mean_ms"] > 0 else 0.0

    cpu_flat = cpu_out.reshape(-1).astype(np.float32)
    npu_flat = npu_out.reshape(-1).astype(np.float32)
    cpu_top5 = set(np.argsort(cpu_flat)[-5:].tolist())
    npu_top5 = set(np.argsort(npu_flat)[-5:].tolist())
    top1_cpu = int(np.argmax(cpu_flat))
    top1_npu = int(np.argmax(npu_flat))
    diff = np.abs(cpu_flat - npu_flat)

    print("")
    print(f"{'Backend':<18} {'Mean ms':>9} {'Median ms':>10} {'P95 ms':>9} {'Min ms':>9} {'FPS':>8}")
    print("-" * 68)
    print(
        f"{f'CPU ({args.threads}T)':<18} {cpu_s['mean_ms']:>9.2f} {cpu_s['median_ms']:>10.2f} "
        f"{cpu_s['p95_ms']:>9.2f} {cpu_s['min_ms']:>9.2f} {cpu_s['fps']:>8.1f}"
    )
    print(
        f"{'NPU (Teflon)':<18} {npu_s['mean_ms']:>9.2f} {npu_s['median_ms']:>10.2f} "
        f"{npu_s['p95_ms']:>9.2f} {npu_s['min_ms']:>9.2f} {npu_s['fps']:>8.1f}"
    )
    print("-" * 68)
    print(f"Speedup (CPU/NPU): {speedup:.2f}x")
    print(f"Top-1 CPU={top1_cpu} NPU={top1_npu} match={top1_cpu == top1_npu}")
    print(f"Top-5 overlap    : {len(cpu_top5 & npu_top5)}/5")
    print(f"Abs diff         : max={float(diff.max()):.4f}, mean={float(diff.mean()):.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
