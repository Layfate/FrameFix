# Local measurements

## v0.2 · 2026-12-23

Same PC and method as the v0.1 section below: 2400×1800 synthetic page, 7° rotation,
denoise 0.2, sharpen 0.2, median of three calls after a warmup.

| Operation | v0.1 seconds | v0.2 seconds |
|---|---:|---:|
| Document analysis | 0.1132 | 0.2233 |
| Preview | 0.3799 | 0.6012 |
| Full geometry + cleanup | 0.8683 | 2.0589 |
| Full render + PNG export | 1.0701 | 2.2673 |
| Swin2SR, 64×64 input, warm | 1.2770 | 0.7478 |

v0.2 is slower because its denoiser is stronger and detection looks harder. Peak
working set was 565.8 MiB.

Detection, on 12 generated scenes per type (`scripts/evaluate.py --count 12 --seed 77`).
The scene types guided development; this seed was used to debug only one of them, the
page with a printed picture and a missing edge. Page errors are mean corner distances in
pixels for a photo 1600 pixels wide.

| Scene | v0.1 found | v0.2 found | v0.2 error |
|---|---:|---:|---:|
| Dark, wood or noisy desk | 35/36 | 36/36 | ≤0.15 |
| Light desk | 0/12 | 12/12 | 0.07 |
| Among clutter | 0/12 | 12/12 | 0.08 |
| Small in the photo | 0/12 | 12/12 | 0.10 |
| Turned 15–40° | 0/12 | 12/12 | 0.03 |
| One corner out of frame | 0/12 | 12/12 | 0.04 |
| Partly covered | 0/12 | 10/12 | 0.09 |
| Bowed sides | 4/12 | 11/12 | 7.10 |
| Text tilted 16–40° | 0/12 | 12/12 | 0.02° |

v0.2 made no wrong proposal in these scenes or in 40 more where the page has a printed
picture and one edge out of frame. **Generated scenes catch regressions; they do not
prove accuracy on real photos.** Measure your own with `--photos`.

## v0.1 · 2026-11-16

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
including initialization, 665.9 MiB process peak. v0.1 had no tiling or GPU support.

Reproduce using `python scripts/benchmark.py --model PATH --output artifacts/benchmark.json`.
Without `--model` it runs entirely offline without inference. Results are machine-
and content-specific, not a latency guarantee. Confidence scores have not been
calibrated against real photos. Synthetic deskew tests cover -12°, -6°, +5°, +13°
with absolute error <=0.5°; the synthetic quad fixture checks <=3 pixel mean corner
error. These examples do not establish those metrics on a broader corpus.
