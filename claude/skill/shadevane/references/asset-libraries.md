# External 3D asset libraries (reference only)

Shadevane is a local bridge, not an asset store. It **never** downloads files from the internet
on its own, and nothing here requires network access to use the 38 tools. This guide gives agents
reliable places to *look up* reference assets (models, PBR textures, HDRIs), check licenses, and
then bring a user-approved file into Blender with `import_scene` or `run_python`.

## Ground rules for agents

1. **Propose first, download second.** Show the candidate name, page URL, format, resolution and
   license; wait for the user to pick before fetching anything.
2. **Use absolute local paths** for downloaded files and for `import_scene` / `save_blend`.
3. **Check the license per asset**, not just per site. Prefer CC0 for frictionless commercial work;
   CC-BY requires attribution, and "All Rights Reserved" means do not use.
4. **Never scrape HTML catalog pages.** Poly Haven explicitly forbids scraping; use its public API
   or direct asset page links.
5. **Create a checkpoint** (`create_checkpoint`) before importing a large external asset, and run
   `validate_scene` afterwards to catch scale/origin/material issues.

## Poly Haven — best all-round source (CC0)

* [polyhaven.com](https://polyhaven.com) · [API](https://api.polyhaven.com/) ·
  [agent guide (`llms.txt`)](https://polyhaven.com/llms.txt) · [license](https://polyhaven.com/license)
* **Everything is CC0** (HDRIs, PBR textures, 3D models) — commercial use, no attribution required.
* **Public API, no key or signup.** Send a descriptive `User-Agent` naming your app/project —
  the API terms require it (generic `curl` / `python-requests` / bare `Mozilla` are discouraged).
  Recommended: `Shadevane/0.6 (https://github.com/zainabid734/shadevane; Blender MCP bridge)`.
* If a tool shows live Poly Haven content to users, display a "Powered by Poly Haven" credit;
  downloaded assets themselves need none.

| Endpoint | Use |
|---|---|
| `/search?q=brick&t=textures` | Plain-language search, best match first (`t`: `hdris`, `textures`, `models`) |
| `/assets?type=hdris&category=outdoor` | Full metadata catalog; filter by `type`, `category`, `collection`, or taxonomy attributes like `weather=clear` |
| `/info/<slug>` | Metadata for one asset |
| `/files/<slug>` | Download URLs, sizes and md5 by map / resolution / format |
| `/taxonomy`, `/types` | Category tree and attribute schema |

Asset page for any slug: `https://polyhaven.com/a/<slug>`. A library path like
`polyhaven.com/textures/wood/engineered-wood` maps to `/assets?type=textures&category=wood/engineered-wood`.

Metadata lookup with Python stdlib only (no third-party packages):

```python
import json, urllib.request
req = urllib.request.Request(
    "https://api.polyhaven.com/search?q=weathered+wood&t=textures",
    headers={"User-Agent": "Shadevane/0.6 (https://github.com/zainabid734/shadevane; Blender MCP bridge)"},
)
print(json.loads(urllib.request.urlopen(req, timeout=10).read().decode()))
```

## ambientCG — PBR textures, materials and models (CC0)

* [ambientcg.com](https://ambientcg.com) · [API docs](https://docs.ambientcg.com/api/v3/) ·
  [license](https://ambientcg.com/license)
* **All assets are CC0**, including commercial use and redistribution.
* **Read-only public GET API**; v3 is current (`/api/v3/assets`, `/categories`, `/collections`,
  `/rss`), v2 is no longer updated. An optional Bearer token only unlocks Patreon benefits.
* The maintainer notes the API is run by one person for hobbyists/educators and is **not guaranteed
  enterprise-stable** — handle timeouts and failures gracefully.
* Prefer `downloadLink` over `rawLink` when downloading so site statistics stay accurate.

## Sketchfab — links only

* [sketchfab.com](https://sketchfab.com) · [Download API](https://sketchfab.com/developers/download-api) ·
  [terms](https://sketchfab.com/terms)
* Huge catalog of 1M+ models, but **licenses vary per model**: CC0, CC-BY (attribution required),
  and All Rights Reserved. Always check the individual model's license before use.
* Use site search links with downloadable + Creative Commons filters, e.g.
  `https://sketchfab.com/search?features=downloadable&licenses=cc0,by&q=abandoned+house`.
* The Data/Download API requires an authenticated Sketchfab account (end users must log in), and
  downloads are served as glTF/GLB/USDZ. Do **not** build unauthenticated scraping or bulk download
  into Shadevane — it conflicts with the ToS and the local-only design.

## Other CC0 sources worth knowing

* [Kenney](https://kenney.nl/assets) — CC0 game-ready kits (nature, buildings, props, UI).
* [Quaternius](https://quaternius.com/) — CC0 stylised/low-poly packs, good for prototypes.

## Recommended agent workflow

```
get_scene_info → create_checkpoint
  → look up candidates (Poly Haven / ambientCG API or Sketchfab search links)
  → tell the user: name, page URL, license, format, resolution; wait for approval
  → user downloads the chosen file to an absolute local path
  → import_scene(filepath="/abs/path/model.glb", format="glb")   # or run_python for .blend/HDRI
  → modify_object (scale/location) → assign_material / edit_material_nodes
  → validate_scene → render_multiview / render_image → compare_renders
```

For lighting, Poly Haven HDRIs (`.exr`) can be loaded into the world shader with `run_python`:

```python
import bpy
img = bpy.data.images.load("/abs/path/studio_small_09_2k.exr")
world = bpy.context.scene.world or bpy.data.worlds.new("World")
bpy.context.scene.world = world
world.use_nodes = True
nt = world.node_tree
env = next((n for n in nt.nodes if n.type == "TEX_ENVIRONMENT"), nt.nodes.new("ShaderNodeTexEnvironment"))
env.image = img
bg = next((n for n in nt.nodes if n.type == "BACKGROUND"), nt.nodes.new("ShaderNodeBackground"))
out = next((n for n in nt.nodes if n.type == "OUTPUT_WORLD"), nt.nodes.new("ShaderNodeOutputWorld"))
nt.links.new(env.outputs["Color"], bg.inputs["Color"])
nt.links.new(bg.outputs["Background"], out.inputs["Surface"])
```

### Copy-paste prompt for an agent

> "Find 3 CC0 reference assets for a weathered wooden crate (Poly Haven or ambientCG), with page
> links, formats and resolutions. Don't download anything yet — I'll pick one and place the file in
> my workspace, then import it with Shadevane and match the scene lighting."
