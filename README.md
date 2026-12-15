# Handheld Atlas

A spec database of x86 handheld gaming PCs from 2022 onward, with a true-scale size overlay tool.

Reference site that inspired the project: https://retrocatalog.com. It lacks a layout / size comparison, does not separate TMR from Hall sticks, and misses some port and SSD details. This project fills those gaps.

## Layout

| Path | What |
|---|---|
| `schema/` | JSON Schemas for a device row and a SoC row |
| `data/devices/<brand>/<slug>.json` | One file per hardware variant |
| `data/socs/<slug>.json` | One file per SoC, with PassMark scores |
| `data/export/` | CSV exports built from the JSON |
| `images/manifest/<brand>.json` | Render URLs per device, written by the crawlers |
| `images/raw/<slug>/` | Downloaded renders. Untrusted. Never published. |
| `outlines/<slug>.{top,side,bottom}.svg` | Device outlines, 1 SVG unit = 1 mm |
| `outlines/index.json` | Which outlines are traced and which are spec boxes |
| `scripts/` | uv project with every script |
| `scripts/discover/<brand>.md` | Crawler notes: variant list and source URLs |
| `site/src/index.html` | Page template: Home (My device, the compare list at true scale, latest releases), Browse (facet filters, quick search), Compare (help, optional My device), Detail |
| `site/dist/index.html` | Local website (full document) |
| `site/dist/artifact.html` | Same page as a fragment for the claude.ai Artifact |
| `site/CONTRACT.md` | Page rules the artifact viewer enforces |
| `site/static/og.png` | Link preview image (1200 × 630) for the surge.sh pages build |

## Re-run

All commands run from `scripts/`.

1. `uv sync` — install the Python environment.
2. `uv run validate.py` — check every JSON file and every outline. An outline must parse and have the size of its device data, so run step 4 after a size change. Add `--no-outlines` for a new device that has no outline yet.
3. `uv run fetch_images.py` — download renders listed in `images/manifest/*.json`.
4. `uv run build_outlines.py` — trace or box every device, write `outlines/`. It needs the images of step 3: `images/raw/` is not in git. A box never replaces a traced outline unless you pass `--allow-downgrade`; the run keeps the traced file and exits non-zero.
5. `uv run export_csv.py` — write `data/export/*.csv`.
6. `uv run build_site.py` — write `site/dist/index.html` and `site/dist/artifact.html`.
   Add `--pages DIR --site-url URL` to also write the surge.sh site: one small page per screen and device, with link preview tags. The Deploy workflow does this; nothing in DIR is committed.
7. `uv run serve.py` — serve `site/dist` at http://127.0.0.1:8765/ the way surge.sh does: a path with no file (`/compare`, `/<device-id>`) gets the page. You can also open `site/dist/index.html` from disk. A `file://` copy uses `#` addresses (`#compare`, `#<device-id>`) instead of paths. Add `--dir DIR` to serve a pages build.
8. `uv run gen_socs.py ../data/socs` — rebuild every SoC file from the embedded table (edit the table in the script to refresh PassMark scores).
9. `uv run preview_outline.py --slugs <slug> ... --view top --out /tmp/sheet.png` — draw outlines on one sheet for a visual check.

Parallel outline workers: run `build_outlines.py --brand <x> --index-name <n>` per worker, then `build_outlines.py --merge`. A single run with no filter rebuilds everything and writes `outlines/index.json` directly.

## Rules

- Every fact carries a source URL in `sources[]`. A missing value stays `null` with an `unresolved[]` entry.
- The device sheet shows `notes`, every `*.note`, `sources[].note`, `unresolved[].reason`, `conflicts[].chosen_reason` and the chip's `passmark.mapping_note`. Write these texts for readers. Use words and device names, not field names or device ids.
- One row per hardware variant. Same hardware with a different OS is one row.
- `dims_mm.handheld` and `weight_g.handheld` describe the device as held: controllers on, battery on. A clamshell stores its closed footprint; the site draws it open (deck below, lid above). When a removable battery module adds to that footprint, `dims_mm.without_battery` holds the body size: the lid takes that size and the module draws on the front edge of the deck (GPD Win Max 3).
- `dims_mm.handheld.d` is the thickness figure that the source gives, and `d_point` says where it was measured: `body` (the body without its thickest parts; many vendors call it the thinnest point), `thickest`, or `unknown` when the source gives one figure and does not say. `d_max` is the thickest point as held (grips, controllers and battery pack on) when a source gives it. The site compares and filters the thickest known figure, never `d` alone, because `d` is not the same measure on every row.
- `msrp_usd` is the launch price of one configuration, and `msrp_config` names its RAM and SSD size. Use the base configuration when a source prices it. When the source names no configuration, the value in `msrp_config` stays `null` with an `unresolved` entry. The site marks a price that is not for the smallest configuration. `msrp_type` says what kind of price it is:
  - `msrp`: the official retail list price, at launch or as announced.
  - `crowdfunding`: an Indiegogo or Kickstarter price.
  - `preorder`: a pre-order or pre-sale price.
  - `sale`: a launch discount price below the list price.
  - `store`: a store price read after launch, because no launch price was found.

  `msrp_note` holds one short sentence for the tooltip, for example the list price behind a crowdfunding price. The site marks every type except `msrp` with a `*` and a tooltip. A price that exists only in another currency, or only as a refurb price, stays `null`.
- `stick_type` separates `potentiometer`, `hall`, and `tmr`.
- The site list and compare grid show the measured weight where a reviewer weighed a unit, else the stated weight. The device sheet shows both.
- PassMark scores mix TDPs and host devices. Treat them as a rough guide only.
