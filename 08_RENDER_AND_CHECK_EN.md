# 08 — RENDER WITH THE MODEL, THEN CHECK IT

> **Dude Chaos Wars** · the **185 images** are rendered with an image model. This file is no longer a
> modelling work order — it is the **re-render procedure** plus the **check set** that decides which
> image is good, which must be redone, and what counts as evidence.
>
> The 185 prompt blocks live in `02`–`06`. Background, frame, naming and gates live in `00`.
> The old 3D modelling spec (12,848 lines, Blender MCP) is out of the pack; it is still in git at
> commit `0c22104` if anything needs comparing.

---

## 1. Scope: done vs not done

| State | Meaning | Allowed action |
|---|---|---|
| **RENDERED** | file exists with the right name | check only — do not re-render a passing image |
| **REDO** | file exists but fails a gate | re-render that one item, change one variable per attempt |
| **MISSING** | no file | render from the matching prompt block |
| **FAIL** | 3 attempts, still failing | log FAIL with the reason; never self-declare PASS |

---

## 2. How to render

### 2.1 Fix model and settings before the first item

- **One model for the whole batch.** Mixing models inside one step shifts colour and sharpness.
- **Seed derived from the ID:** `seed = 1000 + ID`. Same ID always gives the same image.
- **Log the settings from image one:** model name, version, steps, CFG/guidance, sampler, resolution.
  No settings recorded means nobody can reproduce the batch.
- **One image per call.** Never pack two items into one prompt to save a turn.

### 2.2 Prompt assembly: copy the block, do not rewrite it

1. Open the step file (`02`–`06`), find the line `### NNN · Name`.
2. Copy the block **verbatim**, down to the next `###` — negatives, tail, frame notes included.
3. No shortening, no translation, no new descriptive sentences, no reordered keywords.
4. Use the frame stated in the block; otherwise follow §2.3.

A rewritten prompt produces a different image from the approved one.

### 2.3 Frames

| Type | Size | Note |
|---|---|---|
| Characters, vehicles, guns, buildings, interiors | `1536x1024` | three views in one image when the block asks for it |
| Detached details (hand, leg, small accessory) | `512x512` | one object, one view |
| VFX, UI, textures | per block | keep the aspect ratio stated in the block |

Never change the aspect ratio to "fit a screen" — a wrong frame breaks the background key and crops detail.

### 2.4 Background and alpha

- Flat **`#FFFFFF`** background: no gradient, no checkerboard, no floor, no cast shadow.
- Key to alpha with a **border flood fill**, not "select all white pixels" (that eats white detail
  inside the object).
- Keep **two files**: the original `PNG` (still white, for re-checking) and the `WebP` with alpha.

### 2.5 File names and delivery

```
NNN Name.webp          # 001 Dude default.webp
```

Three-digit ID, one space, name as written in the block. Deliver per step as `buoc_01.zip` … `buoc_05.zip`,
flat inside the archive.

### 2.6 Render log (JSONL, one line per image)

```json
{"id": 122, "file": "122 Súng lục 9mm.webp", "model": "<model name>", "seed": 1122,
 "steps": 30, "cfg": 4.5, "size": "1536x1024", "status": "PASS", "note": ""}
```

`status` is only `PASS` / `REDO` / `FAIL`. No log means the batch counts as not done.

---

## 3. Checks — 12 gates, run after every image

| Gate | What | How to measure | PASS when |
|---|---|---|---|
| **G1** | Complete and correctly named | script counts files against the ID list | all present, names match 100% |
| **G2** | Size | `PIL.size` / `identify` | matches §2.3 |
| **G3** | Clean background | % of non-alpha pixels on the 4 outer edges | border white ≥ 98% before keying |
| **G4** | No text, dimensions, watermark | view at 100% | zero characters |
| **G5** | No checkerboard/grid/pattern | inspect background and object | flat background, no stray pattern |
| **G6** | Exactly one object | count main objects | 1 object, no extra people/plants/scenery |
| **G7** | Silhouette matches the reference | compare silhouette and large masses | ≤ 10% height deviation, masses in place |
| **G8** | Material and dominant colour | compare palette with the reference | no tonal shift, no material swap |
| **G9** | No gizmo, wires, axes, wireframe | inspect corners and centre | clean |
| **G10** | Nothing cropped | check object distance to the edges | ≥ 2% of the frame margin |
| **G11** | File opens, alpha correct | open in engine/viewer, check halo | no white halo or hard fringe |
| **G12** | Log matches reality | log line count vs real files | equal, no orphan lines |

Every gate needs **evidence** (a number or a crop of the failure). "Looks fine to me" is not evidence
for G1, G2, G3 or G12.

---

## 4. Measure in code (run before trusting your eyes)

```python
from PIL import Image
import pathlib

def check(path, expect_size):
    im = Image.open(path); w, h = im.size
    border_white = None
    if im.mode != "RGBA":
        g = im.convert("L"); px = g.load()
        edge = [px[x, 0] for x in range(w)] + [px[x, h-1] for x in range(w)] \
             + [px[0, y] for y in range(h)] + [px[w-1, y] for y in range(h)]
        border_white = round(100.0 * sum(1 for v in edge if v >= 250) / len(edge), 2)
    return {"file": pathlib.Path(path).name, "size_ok": f"{w}x{h}" == expect_size,
            "alpha": im.mode in ("RGBA", "LA"), "border_white_pct": border_white}
```

- `size_ok = False` → G2 FAIL, re-render at the correct frame.
- `border_white_pct < 98` on the white original → G3 FAIL: gradient, checkerboard or object touching the edge.
- `alpha = False` on the delivered `.webp` → G11 FAIL: background never keyed.

Batch totals:

```bash
ls *.webp | wc -l
grep -c '"status": "PASS"' render_log.jsonl
grep -c '"status": "FAIL"' render_log.jsonl
```

---

## 5. When an image fails a gate

| Failure group | Symptoms | Fix (one variable per attempt) |
|---|---|---|
| Background | checkerboard, gradient, shadow, floor | strengthen background negatives; drop "studio/floor/shadow" keywords |
| Text | caption, dimensions, labels | add text negatives; remove any word implying a diagram or chart |
| Content | wrong object, extra scenery, wrong material | trim scene words, keep the main noun exactly as written |
| Geometry | missing detail, cropping, wrong proportions | change the frame or reinforce the "full body / whole object" wording |

Cap: **3 attempts per item**. Still failing → log `FAIL` with group, reason and a crop as evidence, move on.
Never edit the blocks in `02`–`06` to legitimise a bad image.

---

## 6. If the item is a 3D asset (not model-rendered)

Minimum gate to reject broken files: correct axis and export scale `1.0`; pivot per convention (character
between the feet, vehicle at ground level, gun at the grip); triangles within the group budget after
triangulation; modifiers applied; material and texture counts in budget; no baked shadow/AO in albedo;
moving parts as separately named meshes (`*_Wheel`, `*_Slide`, `*_Door`); imports into Unity without
errors, missing UVs or pink materials.

---

## 7. Batch close-out gate (all 7 before reporting done)

1. Every item of the step present, names matching 100%.
2. No `REDO` still pending.
3. Every `FAIL` has a reason and evidence in the log.
4. No checkerboard or gradient background; delivered files carry alpha.
5. No text, dimensions or gizmo in any image.
6. `render_log.jsonl` matches the real files, no orphan lines.
7. `buoc_NN.zip` opens, contains the right list, no stray files.

Final report: total items, PASS, REDO, FAIL, the FAIL file names, and the model plus settings used.

---

## 8. Hard rules

- **Never fake a PASS.** An image you have not opened has not been checked.
- **Never edit the source blocks** in `02`–`06` to match a rendered image.
- **Never merge two items** into one image or split one item across files.
- **Never switch models mid-batch** without the reason in the log.
- **Never delete the log** to make the report look clean.
