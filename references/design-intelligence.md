# Design & Asset Intelligence Contract (Phases 6–8)

Load when extracting tokens, `DESIGN.md`, `ASSET_MANIFEST`, multi-device behavior, or generating theme previews.

## Two Isolated Design Modes (`scripts/design_intel.py`)
1. **Mode A — `faithful` (Faithful Reconstruction)**:
   - Original captured site DOM, computed CSS, fonts, and authorized media are the **sole** source of truth.
   - Strictly rejects external design profiles or brand overrides.
   - Unobserved values remain explicitly `UNKNOWN`; dark preview (`preview-dark.html`) is generated ONLY if real dark-theme evidence exists.
2. **Mode B — `design_inspired` (Design-Inspired Generation)**:
   - Loads curated on-demand profiles from `adapters/design-profiles/registry.json` (MIT-attributed to `VoltAgent/awesome-design-md`), blends brand overrides, and generates cohesive tokens without modifying Mode A outputs.

## Design Outputs
- `DESIGN.md`, `design-tokens.json`, `component-inventory.md`, `typography.md`, `theme-spec.md`, `preview.html`, `preview-dark.html` (conditional), and design `evidence-map.json`.

## Asset & Media Intelligence (`scripts/asset_pipeline.py`)
- Classifies `image`, `svg`, `icon`, `video`, `font`; tracks roles (`logo`, `hero`, `thumbnail`, `ui_icon`, `webfont`), lazy loading, responsive `srcset`/`<picture>`, duplicate hashes, aspect ratio distortion, and route/component usage without auto-downloading unauthorized media.
- Emits `asset-inventory.json`, `asset-mapping.md`, `asset-usage-report.md` alongside strict `ASSET_MANIFEST.json`.

## Multi-Device Extensions (`scripts/device_profiles.py`, `scripts/adaptive_ui.py`)
- Supports `desktop` (`chromium`/`firefox`/`webkit`), `laptop` (`1280x800`), `tablet`, and `mobile` across portrait/landscape.
- Audits horizontal overflow, touch targets (`<24px` interactive), sticky element positioning, and emits `device-matrix.json`, `responsive-spec.md`, and `responsive-report.md`.
