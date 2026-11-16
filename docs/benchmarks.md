# Local measurements · 2026-11-16

Windows 11 Pro 10.0.26300, AMD Ryzen 7 5700X (8 cores / 16 logical), approximately
32 GiB RAM, CPython 3.12.10. Synthetic opaque page, 2400×1800 (4.32 MP), 7°
rotation, denoise 0.2 and sharpen 0.2. One warmup, then median of three calls.

| Operation | Seconds |
|---|---:|
| Decode + orientation/color normalization | 0.0684 |
| Document analysis | 0.1449 |
| Reduced geometry + cleanup preview | 0.2589 |
| Full geometry + cleanup | 0.5535 |
| Full render + PNG encode/validate/publish | 0.7305 |
| Swin2SR CPU, 64×64 input, warm | 1.1828 |

Approved model SHA-256:
`6dde3fe2440543ccae7c40d175609f83c18aeaa3d8456745c4329ef97ae744bd`.
First model call including loading: 5.2313 s. Only CPUExecutionProvider activated.
Windows reported peak working set for the **whole benchmark process**, including
model and all stages: 710.8 MiB. This is not a per-operation allocation measurement.

Reproduce using `python scripts/benchmark.py --model PATH --output artifacts/benchmark.json`.
Without `--model` it runs entirely offline without inference. Results are machine-
and content-specific, not a latency guarantee. Confidence scores have not been
calibrated against real photos. Synthetic deskew tests cover -12°, -6°, +5°, +13°
with absolute error <=0.5°; the synthetic quad fixture checks <=3 pixel mean corner
error. These examples do not establish those metrics on a broader corpus.
