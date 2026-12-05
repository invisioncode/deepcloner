# Independent QA — 2026-12-05

Tested isolated checkouts on Codex Cloud using Python 3.12.14, Node 24.22.3,
Pillow 11.1.0 and Playwright 1.57.0 with Chromium headless.

| Check | taxvui/deepcloner | invisioncode/deepcloner upgrade |
|---|---:|---:|
| Commit | b09c7bf998c2585ee945ee6704e6c5419a7ed13e | 92661983b1e6e0e4f3d4e9286f5805002f21dc8a |
| Unit tests passed | 111/111 | 131/131 |
| Suite duration | 10.620 s | 11.510 s |
| Distribution build | PASS | PASS |
| Archive validation/checksums | 18/18 PASS | 18/18 PASS |
| Live agent discovery | NOT_TESTED | NOT_TESTED |

## Finding

Low severity: both revisions declare version 1.5.4 in `pyproject.toml` while
the distribution validator identifies release v1.6.1. Align release metadata
and add a consistency check if the Python project metadata is intended to match
the distributed release.

**Remediation:** the QA branch now declares 1.6.1 in `pyproject.toml`;
package validation checks the project version against the canonical registry,
and a regression test covers mismatched, missing, and malformed metadata.

## Reproduce

In a dedicated Python virtual environment:

```bash
python -m pip install Pillow==11.1.0 playwright==1.57.0
python -m playwright install chromium
REQUIRE_PLAYWRIGHT=1 bash ci/independent_qa.sh /tmp/deepcloner-independent-qa
```

Use a fresh output directory for each run. The checks cover repository-owned
fixtures, functional tests and offline package validation; they do not establish
live host compatibility or absence of defects.
