# mesh — Global Technical Specification

## Scope

This specification applies to every variant under `pt108-mesh`. The existing detailed technical specifications in each variant remain the source for implemented behavior; this global specification defines the shared product contract.

## Functional parity

All variants should expose the same application functionality, workflows, data rules, and user-facing capabilities. Differences are limited to packaging, authentication, hosting, integration configuration, and SAP BTP guidance. A feature available in one variant should be carried to the others or documented as an outstanding parity gap. This is a target, not a claim that current implementations already match.

## Distribution variants

1. **SaaS owned:** Hosted on Hetzner as a SaaS; authentication uses SecureAuth. Secrets are injected through the established secret authority and never committed.
3. **SAP BTP option:** Where provided, includes SAP BTP deployment guidance and prompt libraries while preserving the same product functionality.

## Variant inventory

| Folder | Role | Previous folder |
| --- | --- | --- |
| `saas/` | saas | `pt159-progretech-mesh-progretech-apps-dev` |

## Existing detailed specifications

Each variant's `docs/MASTER_TECHSPEC.html` (or equivalent existing master specification) describes its delivered implementation. Align those documents with this shared contract as functionality is changed.
## Offline-first edition contract (target)

The SaaS and store editions must be feature-equivalent Python Flask PWAs with an offline-first local workflow. Each runnable edition has an executable `main.py` that starts a loopback server with the workstation default Python interpreter and prints its URL. The root contains only `saas/`, `store/`, applicable `btp/`, and `docs/` directories. Store source includes the application, prompt libraries, and buyer documentation and starts without a database connection. The SAP BTP add-on contains guided deployment steps and prompt libraries where the app can run on BTP.

Every app needs a Settings area to choose the data used by its runs: a JSON or CSV upload, an API connection, or a database connection. Hosted SaaS stores a tenant-scoped snapshot of selected user data in the designated shared database for persistence. Store can use customer-supplied storage but needs no database service by default. Credentials stay outside source and snapshots. These are required targets; existing variant specifications and tested behavior determine what has actually shipped.


## Delivered edition update · 2026-12-14

The root has `saas/`, `store/`, `btp/`, and `docs/` product directories. Both executable `main.py` files print a loopback URL and use the workstation default Python. Local runs bind loopback and disable debug by default. The existing Flask PWA and websocket workflows remain. The store defaults to private SQLite with no external database service. Hosted production selects a tenant-scoped PostgreSQL account snapshot store when `MESH_DATABASE_URL` and `MESH_TENANT_ID` are configured; Firestore remains an explicit legacy adapter, not the default.

Fleet Settings at `/settings/sources` select Development sample, CSV/JSON roster upload, HTTPS API, or PostgreSQL source snapshot. Owner-scoped snapshots persist in SQLite locally or PostgreSQL when hosted. Active imported profiles appear in the native fleet listing and survive restart; they remain offline until verified gateway enrollment. External API/database connectors, hosted PostgreSQL, and BTP deployment were not live-tested. The source selector does not make an imported profile a runnable agent.


## Development launcher documentation · 15 December 2026

Active edition root README quick starts now use the workstation default Python interpreter and `main.py` for the local Flask PWA. Older pinned deployment, Blender, Windows tooling and historical test instructions retain their separate qualification context. This is a documentation alignment; it does not qualify external connectors or hosted deployment.

## CrewAI adapter exclusion · 2026-12-15

CrewAI is excluded from active SaaS and Store dependencies, packaging, local model setup, provider selection and dispatch. The Factory office board remains available offline. Running an office mission requires an enrolled native OpenClaw gateway with a verified binding and available admission; the local board no longer reports execution readiness from a Python path or a starter model. The optional OpenHands coding adapter remains host configured and reports configuration separately from execution qualification. The Store edition needs no database service by default. This change was checked with local syntax and route smoke only; external APIs, cloud services and native gateway execution were not qualified.

## Shared Development PostgreSQL qualification · 15 December 2026

The source Settings route accepted a CSV fleet import using the existing PostgreSQL account adapter, saved the JSON snapshot and active source selection, and returned the rows only within the account tenant on the existing shared Development PostgreSQL 18.6 instance. The account/session boundary was supplied by a focused test harness; the full managed authentication gateway and agent connections were not exercised. External connectors, cloud ingress, Production and recovery were not exercised. The private test schema was removed.

## Office art and source-pack qualification · 2026-12-15

The SaaS and Store editions use the same three 16-pixel office atlases generated from original geometric drawing primitives by `docs/generate_clean_office_tiles.py`. The generator preserves the 256×512, 256×512 and 256×1424 atlas dimensions and tile GIDs used by the existing Tiled maps. No upstream tile image is read or sampled. The six licensed upstream tileset PNG copies, their license file and vendor blog/docs/evidence media have been removed from the active edition source; runtime map metadata and named seats remain. The Munder Difflin code retains its MIT license and scoped provenance in `vendor/munder-difflin/UPSTREAM.json` and `src/renderer/src/assets/ATTRIBUTION.md` in each edition. The office board still requires a verified native gateway for execution.

The selected Store source is now under the 64 MiB catalog packager limit. This qualifies current Development source only. Existing Git histories and the earlier public repository can still contain the licensed art; a new private publication must omit those historical objects or use a reviewed sanitized history. Production must be re-promoted from this revision before GitHub/Store publication. Local asset and Flask checks were run; external gateways and cloud behavior were not exercised.


## Store UI captures · 15 December 2026

<!-- store-screenshots-2026-12-15 -->
Three authentic Store UI views were captured from this edition on isolated localhost with non-loopback browser requests blocked: run-desktop.png, settings-desktop.png, run-mobile.png. The images are in store/docs/screenshots. This capture confirms visible UI only; external connectors, cloud behavior, physical devices, commercial rights and checkout were not qualified by it.

## Active distribution · 2026-12-23

Only the managed SaaS variant is active. Historical Store references do not authorize a listing.

## 2026-12-26 · Native agent boards and IDE relay

The shared-login subject resolves to the configured legacy fleet through exact UID bindings. Account keys retain account status and session-version checks. A pre-migration account key can follow a configured alias only when its signed subject maps to that alias. The relay exposes agent IDs and unambiguous aliases, resolves the current verified gateway and native binding, and checks them again before delivery. CLI agents accept text and text parts. Forced client functions and non-text content are unsupported. Streaming sends SSE keepalives during native work and returns the final completion, not incremental native tokens. Run one threaded Gunicorn worker with HTTP keepalive disabled for this in-process socket registry.

Each verified gateway owns a separate persistent Factory ledger. Its prime agent starts as Scrum Master. Changing the coordinator affects new work while active runs retain their coordinator. The role editor stores an agent label and role prompt separately from runtime discovery. @role references expand to the matching actors and the coordinator receives their responsibilities, briefing instructions, card assignments, comments and review requirements. The current platform connector advertises autoQueueSupported. Browser creation and approval persist eligible work before returning. Pause, dependencies, future schedules, owner questions and active leases remain enforced. Older connectors use explicit Run and need Sync & Update for new host features. Chatter remains opt-in per tab and separate from task authority.

The native connector supports Claude Code, Codex, OpenCode and operator-configured remote Hermes via SSH. SSH aliases and optional route choices are local configuration only. Account keys never select an SSH target. Browser checks covered role editing, coordinator changes, approval-gated creation and responsive layout. A temporary native ledger demonstrated delegation, executor evidence and coordinator closure. Public IDE checks used HTTP Chat Completions with streaming, outside PyCharm. Remaining client qualification includes interactive PyCharm and a complete live proximity conversation.

## 2026-12-26 · Public sign-in page

The public page uses templates/login.html, static/css/mesh-landing.css and static/img/mesh-nautilus.webp. The original hero was generated on the workstation RTX 3090 with the registered progretech_klein4b workflow, seed 2508901154, job 640255fb-c3df-4982-bd3f-2e4563da621c. It is served locally without third-party template media, remote fonts or animation dependencies. Motion respects the system preference. The page retains shared sign-in, Firebase email links, local development and locked states, theme selection, analytics consent and the StackSocial affiliate partial. The catalog opens https://store.progretech.com/ and the source link opens https://github.com/progretech-llc/progretech-mesh.

## Mesh gateway status and model discovery · 2026-12-26

The dashboard starts each tab with automatic heartbeats off. The monitored gateway can receive one manual request or a request every 1, 5, 15 or 60 minutes. Linked agents share their gateway. The native connector answers with connectivity only, without task dispatch or inference. It checks the local roster every ten seconds and sends it on connection and changes. The standalone gateway defaults to --heartbeat-seconds 0.

Mixed rosters report configured model names, including Claude settings and remote connector entries. These names do not indicate current memory residency. Mak uses the OpenClaw mak agent over SSH with prompt input through a temporary private file. Lyra uses Hermes. Update remote model metadata when changing remote defaults.

### Active chat display · 2026-12-26
Hide SYS messages is opt-in and remembered per browser. It filters the monitored stream and its buffered events without deleting history. Pending chat shows WAIT and failures show ERR. The Mesh channel includes both sides of the exchange and progress. Automatic gateway heartbeat requests start Off on each page load, independently of display preferences and connection keepalives.
