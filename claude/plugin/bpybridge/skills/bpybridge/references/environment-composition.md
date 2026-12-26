# Complete environment composition

Building a full environment is different from placing a single hero object. Agents that drop
unrelated primitives into a scene get floating furniture, impossible architecture and broken
scale. Use a **layout plan** and build in **layers**, then verify every layer visually.

## Step 1: Turn the prompt into a spatial plan

Before calling any creation tool, write a short plan (and show it to the user for large tasks):

- **Bounds & units**: define the ground footprint in metres, Z up. Example: `room 6 × 4 × 2.8 m`
  or `street 12 × 24 m`. Everything derives from this.
- **Coordinate convention**: pick one and stick to it. E.g. *front wall at Y = -2, doorway centred
  at X = 0, floor top at Z = 0*. Write object positions from this grid, not by eyeballing.
- **Human scale anchors**: door 0.9 × 2.1 m, table height 0.75 m, chair seat 0.45 m, counter
  0.9 m, step riser 0.18 m, ceiling 2.6–3.2 m. Use these to sanity-check every dimension.
- **Zones**: name the areas (entrance, seating, work corner, garden, roadway) and what belongs in
  each. Assign one collection per zone so the user can toggle or move them later.

## Step 2: Build in layers

| Layer | What | Tools | Verify |
|---|---|---|---|
| 1. Ground & shell | Floor, terrain, walls, ceiling, openings | `create_primitive(plane/cube)`, `create_material` | `render_multiview(["top", "three_quarter"])` |
| 2. Structure | Beams, pillars, roof, stairs, kerbs, fences | `create_primitive`, `add_modifier(BEVEL)` | `front` + `top` |
| 3. Major furniture / masses | Tables, beds, counters, buildings, vehicles | `create_primitive`, `modify_object` | `three_quarter` + `top` |
| 4. Props & details | Chairs, shelves, lamps, plants, signs, debris | `create_primitive`, `run_python` for repeats | `front` + detail render |
| 5. Vegetation / landscape | Trees, shrubs, rocks, grass clumps | `run_python` with deterministic `random.Random(seed)` | `top` + `three_quarter` |
| 6. Lighting & atmosphere | Key/fill/rim, sun/sky, practicals, world | `add_light`, `set_render_settings` | final hero render |

**Why layers matter:** a mistake in the shell (wrong wall spacing) is cheap to fix before 40 props
are placed against it. Render a cheap preview after layers 1–2 and again after layer 4.

## Step 3: Placement rules that prevent broken scenes

1. **Compute contact heights from dimensions.** A cube of `size: 1.0` centred at `Z = 0.5` sits
   on a floor at `Z = 0`. A cube with `depth: 0.8` needs `Z = 0.4`. Never guess by eye.
2. **Use explicit coordinates, not relative drift.** Keep a small table of positions in your plan
   and reuse it; do not increment locations blindly.
3. **Respect clearance**: 0.8–1.0 m walkways around furniture, 0.3 m gap between wall and shelf,
   no object straddling a doorway.
4. **Group by collection**: `Env_Shell`, `Env_Furniture`, `Env_Props`, `Env_Vegetation`,
   `Env_Lighting`. Pass `collection` to `create_primitive` / `create_camera` / `add_light`, or
   create collections in `run_python`.
5. **Name semantically**: `Room_Floor`, `Wall_North`, `Table_Dining`, `Chair_Dining_01`,
   `Lamp_Desk`, `Tree_Oak_01`. Avoid `Cube.023`.
6. **Repeat with loops, not copy-paste**: for rows of chairs, trees, paving stones or windows,
   write one scoped `run_python` call using `random.Random(42)` for deterministic variation.
   Use data API / `bmesh` rather than UI-context `bpy.ops.*`.
7. **Keep the camera outside solid walls** for exterior shots, or inside with a clear sightline
   for interiors. `create_camera(location=..., look_at=...)` handles aiming.

## Layer recipes

### Room / interior

- Floor: `plane` size 20 as a surround, plus a `cube` sized `[6, 4, 0.1]` at `[0, 0, 0.05]` so
  the finished floor top is exactly `Z = 0.1` — or put the floor top at `Z = 0` with centre
  `Z = -0.05`.
- Walls: 4 thin cubes (0.15 m thick) with a doorway gap split across two segments rather than a
  boolean cut, e.g. north wall left `X ∈ [-3, -0.5]`, right `X ∈ [0.5, 3]`, lintel above `Z = 2.1`.
- Ceiling at wall height +0.05 m; keep one side open or use a cutaway camera angle if inspecting.
- Lighting: large AREA window light + warm practical lamps; SUN through the window for daylight.

### Street / exterior

- Ground plane + road strip (asphalt, ~6 m wide) + kerbs (0.15 m high) + sidewalks.
- Buildings along both sides with varied heights, recessed windows (thin dark planes slightly
  proud of the facade), awnings, and signage. Leave consistent sidewalk clearance.
- SUN light for daylight (`energy` 3–5) plus a soft sky world; add street lamps for dusk.

### Furniture & props groups

- Build one good instance with proportions and bevels, then duplicate with small rotations and
  material variations in `run_python`. Copying mesh data (`obj.copy()` + shared `obj.data`) keeps
  files small and consistent.

### Vegetation & landscape

- Terrain: subdivided plane with deterministic height variation via `run_python` + `bmesh`, and
  smooth shading. Place every object using the same height function so nothing floats.
- Trees: trunk cylinder + 2–4 ico-sphere foliage clusters or a low-poly cone stack; scatter with
  a seeded loop and enforce a minimum spacing so trunks don't intersect.

## Safety for large environments

- Call `create_checkpoint(name="before_<phase>")` before adding a large batch of objects or running
  a long `run_python` scatter script. The snapshot is a `.blend` copy; the open scene is unchanged.
  To roll back, open that `.blend` in Blender.
- Use `get_request_history` to see what mutating calls have already run before retrying a batch —
  avoid duplicating a scatter that partially succeeded.
- Keep `run_python` batches bounded (e.g. < 200 objects per call) and pass a larger `timeout`.
- For complex prompts, present the layout plan first and wait for approval before executing.

## Final checklist

- [ ] Every object rests on its supporting surface (no floating, no buried bases).
- [ ] Walkways and doorways are clear; no unintended intersections.
- [ ] Proportions match human-scale anchors.
- [ ] `top` and `three_quarter` previews have been inspected via `render_multiview`.
- [ ] Objects are grouped in named collections with descriptive names.
- [ ] Final hero render from the real scene camera has been inspected before delivery.
