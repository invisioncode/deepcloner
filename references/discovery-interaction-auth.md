# Discovery, Interaction, Auth & Network Intelligence (Phases 2–5)

Load when analyzing routes, dynamic templates, interactive state machines, authenticated flows, or API/data dependencies.

## 1. Intelligent Website Discovery (`scripts/discovery_engine.py`)
- Reads `sitemap.xml` + breadth-first internal links strictly locked to `allowedOrigins`.
- Infers dynamic routes (`/items/:id`, `/blog/:slug`), detects pagination, tabs, nested nav, duplicate pages, and DOM-skeleton templates (`landing`, `list_catalog`, `dashboard`, `form`, `article_or_detail`, `auth_gate`, `directory`).
- Enforces `maxPages`, `maxDepth`, `maxTimeSec`, and `maxQueryVariantsPerPath` budgets; tracks uncovered routes and coverage ratio.
- Outputs: `routes-map.md`, `route-graph.json`, `page-inventory.json`, `discovery-report.md`.

## 2. Interaction Intelligence (`scripts/interaction_engine.py`)
- Analyzes safe controls (`click`, `hover`, `focus`, `keyboard`, `scroll`, `dropdown`, `modal`, `tooltip`, `tabs`, `accordion`, `form`, `pagination`, `search`, navigation, `loading`/`empty`/`success`/`error`).
- Refuses destructive triggers (logout, delete, pay, publish) by default.
- Builds component state machines distinguishing `OBSERVED` vs `EXPECTED` vs `UNVERIFIED` behavior and synthesizes `interaction-test-cases.json` strictly from observed transitions.
- Outputs: `interaction-map.md`, `interaction-states.json`, `user-flows.md`, `interaction-test-cases.json`.

## 3. Authenticated App Intelligence (`scripts/auth_session_engine.py`)
- Uses authorized user profiles/storageState strictly outside Git repositories (`validate_external_session_path`).
- Compares guest vs authenticated routes (`PUBLIC_ROUTE`, `AUTHENTICATED_ROUTE`, `ROLE_BASED_UI`, `PROTECTED_NOT_ACCESSIBLE`, `PERMISSION_RESTRICTED`, `SESSION_TIMEOUT`, `CHALLENGE_BLOCKED`).
- Never bypasses CAPTCHA, MFA, WAF, or ACLs; marks restricted screens `UNKNOWN / NOT_ACCESSIBLE`.

## 4. Network & API Intelligence (`scripts/network_intel.py`)
- Classifies `REST`, `GraphQL`, and `WebSocket`, strips cookies/auth headers/secrets/PII, extracts structural payload shapes (`OBSERVED` vs `INFERRED`), and recommends explicit backend options (`REUSE_EXISTING_BACKEND`, `BUILD_COMPATIBLE_API`, `MOCK_PROTOTYPE_DATA`, `STATIC_IMPLEMENTATION`).
- Outputs: `network-analysis.md`, `api-inventory.json`, `data-dependency-map.json`.
