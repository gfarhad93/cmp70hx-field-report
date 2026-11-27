#!/usr/bin/env python3
"""Проверка, применена ли разблокировка CMP 70HX.

    python3 check_unlock.py

Залоченная карта  -> ~1.4 TFLOP/s (fp16, 4096^3)
Разлоченная       -> ~34 TFLOP/s
"""
import time

import torch


def matmul_tflops(dev: int, n: int = 4096, iters: int = 15) -> float:
    a = torch.randn(n, n, device=f"cuda:{dev}", dtype=torch.float16)
    b = torch.randn(n, n, device=f"cuda:{dev}", dtype=torch.float16)
    for _ in range(5):
        c = a @ b
    torch.cuda.synchronize(dev)          # важно: синхронизация именно своего устройства
    t0 = time.time()
    for _ in range(iters):
        c = a @ b
    torch.cuda.synchronize(dev)
    return 2 * n ** 3 / ((time.time() - t0) / iters) / 1e12


def main() -> None:
    n_gpu = torch.cuda.device_count()
    print(f"CUDA devices: {n_gpu}")
    verdict = []
    for d in range(n_gpu):
        props = torch.cuda.get_device_properties(d)
        tf = matmul_tflops(d)
        state = "UNLOCKED" if tf > 10 else "LOCKED (issue-rate throttled)"
        verdict.append(tf > 10)
        print(f"GPU{d} {props.name:24s} SM={props.multi_processor_count:3d} "
              f"{tf:6.2f} TFLOP/s  -> {state}")
    print("\nВсе карты разлочены" if all(verdict) else "\nЕсть залоченные карты")


if __name__ == "__main__":
    main()
