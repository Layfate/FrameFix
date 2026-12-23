# Architecture and improvements

The original is preserved in `reference/FRAMEFIX_IMPLEMENTATION_PLAN.md`.
The executable design and task plan are in `superpowers/`.

| Open concern in the original | Implemented decision |
|---|---|
| Coordinate spaces | Normalized oriented-source corners; CCW rotation after perspective; crop in the resulting canvas |
| Repeated geometry sampling | One composed perspective/rotation warp, then crop |
| Transparent edges | Premultiplied-alpha interpolation; nearest-neighbor pixel-art mode |
| Worker introduced late | Single active worker plus one replaceable pending request throughout |
| Slider history | 180 ms debounce; immutable recipes; bounded 100-entry undo/redo |
| Stale results | Generation IDs invalidate old successes, progress and errors |
| Cancellation/close | Stage checks and asynchronous close; publication is the export commit point |
| Atomic write could overwrite | Temporary sibling, decode validation, exclusive hard link |
| Unspecified model export | Pinned, hash-verified Swin2SR 2x ONNX and tested NCHW contract |
| Confidence claims | Heuristic indicators, tested synthetic examples; no corpus calibration claim |
| Release claims | Recorded local checks; clean-VM/signing/public release explicitly gated |

The domain, imaging, inference and job modules import no Qt. The UI submits
immutable snapshots; loading, detection, rendering, inference, installation and
export execute on one worker. Pixmap creation and painting stay on the UI thread.

The executor receives at most one job. A separate pending slot stores only the
latest replacement. Progress likewise holds one event. Cancellation invalidates
delivery or checks a token at the next stage; it never kills a native call. Export
and installation may return success if cancellation arrives after publication.

Page analysis and the 100% view run only while no other job is active, so an edit can
replace them without losing the request. AI never runs for an ordinary preview.

History stores recipes rather than images. Changing image type immediately
invalidates prior analysis. Perspective selection displays the source; crop
selection displays the uncropped transformed result. Export and comparison are
disabled while either selection surface is displayed.
