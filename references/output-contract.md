# DeepCloner Standardized Output Contract (Phase 15)

Run deliverables follow `scripts/output_contract.py` (`manifest.json` schema `deepcloner-output-manifest/v2`):

```text
deepcloner-output/
├── blueprint/      (website-overview.md, routes-map.md, page-structure.md, interaction-map.md, responsive-spec.md, architecture.md)
├── design-system/  (DESIGN.md, design-tokens.json, typography.md, component-inventory.md, theme-spec.md, evidence-map.json, preview.html, preview-dark.html)
├── assets/         (asset-inventory.json)
├── api/            (api-inventory.json)
├── tests/          (test-plan.md, interaction-tests.json, e2e-report.md)
├── qa/             (visual-diff-report.md, responsive-report.md, accessibility-report.md, performance-report.md, final-quality-report.md)
└── manifest.json
```

## Non-Fabrication & Completeness Rules
- **Generate only applicable non-empty files**: If dark theme was never observed in `faithful` mode, omit `preview-dark.html` and list it under `omittedArtifacts` in `manifest.json`.
- **Zero empty placeholders**: `scripts/output_contract.py --dir deepcloner-output --validate` rejects missing `manifest.json`, empty files, path traversal, or unredacted tokens/emails.
