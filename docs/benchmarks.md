# Local measurements · 2026-11-16

Windows 11 Pro 10.0.26300, AMD Ryzen 7 5700X (8 cores / 16 logical), approximately
32 GiB RAM, CPython 3.12.10. Synthetic opaque page, 2400×1800 (4.32 MP), 7°
rotation, denoise 0.2 and sharpen 0.2. One warmup, then median of three calls.

| Operation | Seconds |
|---|---:|
| Decode + orientation/color normalization | 0.0622 |
| Document analysis | 0.1132 |
| Reduced geometry + cleanup preview | 0.3799 |
| Full geometry + cleanup | 0.8683 |
| Full render + PNG encode/validate/publish | 1.0701 |
| Swin2SR CPU, 64×64 input, warm | 1.2770 |

Approved model SHA-256:
`6dde3fe2440543ccae7c40d175609f83c18aeaa3d8456745c4329ef97ae744bd`.
First model call including loading: 5.0168 s. Only CPUExecutionProvider activated.
Windows reported peak working set for the **whole benchmark process**, including
model and all stages: 566.0 MiB. This is not a per-operation allocation measurement.

These are the final measurements after the allocation/alpha fixes. The same
benchmark before those fixes peaked at 710.8 MiB. A separate 4000×3000 synthetic
render (7° rotation, cleanup .2/.2) dropped from 1186.2 to 668.0 MiB peak after the
fix. The in-place, alpha-safe path trades some throughput for bounded allocations.

Separately exercised the model's initial ceiling: 256×256 → 512×512, 33.104 s
including initialization, 665.9 MiB process peak. No tiling and no GPU are enabled.

Reproduce using `python scripts/benchmark.py --model PATH --output artifacts/benchmark.json`.
Without `--model` it runs entirely offline without inference. Results are machine-
and content-specific, not a latency guarantee. Confidence scores have not been
calibrated against real photos. Synthetic deskew tests cover -12°, -6°, +5°, +13°
with absolute error <=0.5°; the synthetic quad fixture checks <=3 pixel mean corner
error. These examples do not establish those metrics on a broader corpus.
