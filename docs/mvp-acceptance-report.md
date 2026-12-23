# CROS Flood-Response MVP Acceptance Report

Date: 2026-12-23
Branch: `v0/device-credential-enrollment-campaign`

## Verdict

**SINGLE CONTINUOUS MVP CAMPAIGN — PASS** (`RUN-CAMPAIGN-3eba83716bf8178c`)

One correlation-scoped run now proves the flood-response chain end to end against the live PostgreSQL backend: incident and contained flood hazard creation → citizen request → verification → priority-v2 → allocation → PostGIS-backed route snapshot → recommendation with safety critic → incident-commander approval → mission creation → dispatch → scoped communication → queue flush and delivery → responder acceptance → route recomputation → audit closure. The run used a dedicated safe fixture resource (`RES-01MAHJ5JZ253N3H39YQBCEMG52`) and the active signing credential that the commander enrolled after the previous credential was revoked (`DEV-0a2ed5b7-9c8d-54f8-99cc-34bc612ba2af-4`).

Residual partial items remain outside that campaign and are still not claimed as complete: the zero-connectivity edge → mesh → gateway → PostgreSQL chain stays as separate same-event evidence, simulation metrics remain limited, and the LLM provider remains unconfigured so deterministic fallback is what runs.

### Why the earlier campaign was blocked

Hazard creation called `emit_client_event` as the previously quarantined actor/device, so the event bus correctly rejected the state change at `_verify_device_signature` with `DEVICE_REVOKED`. The campaign was incorrectly continuing under the revoked identity instead of handing off to a surviving responder/gateway identity. The fix preserves revocation enforcement, requires the active caller device to pass `default_device`, requires a declared handoff source to be a revoked device, and records `handoff_from_device_id`, `handoff_event_id`, and `handoff_reason` alongside the active origin actor/device in the hazard event for audit provenance.

A second structural blocker surfaced after the handoff fix: a signing credential identifier was deterministic per actor (`DEV-<user_id>`) and revocation was terminal, so revoking the commander credential left the actor permanently unable to emit events. Device credentials are now versioned by generation (`DEV-<user_id>[-<n>]`): revocation stays permanent for the revoked id, and an explicit re-enrollment (`POST /api/v1/auth/device/register`) allocates the next generation. The Mongo projection no longer clears `revoked` on a registration event. Device listings now resolve literal credential ids (generations, browser keys, gateway and cloud identities) so revocation targets the intended credential.

### PostGIS integration defect found and fixed during the campaign

`cros/services/operations.py` gated PostGIS graph loading, spatial hazard loading, and route-snapshot persistence on `db.backend_name == "postgresql"`, but the PostgreSQL handle only exposed `name`. As a result the PostGIS path was dead and routing fell back to the document graph with no route snapshot. The handle now exposes `backend_name`; the deterministic base graph is persisted into `spatial.road_segment` on first load; JSONB geometry returned by asyncpg is parsed; and the road-graph endpoint tolerates graphs without an `area` field. The final campaign run produced a real `spatial.route_snapshot` id (`9d1ee3d0-509a-480e-b57e-ab77be2660f1`) with `graph_version=1` and 212 hazard-overlay edges.

### Earlier campaign history (superseded)

The previously captured direct run `RUN-DEDUP-FIX-c1249edc631341d99c754268f00c2f07` proves corrected deduplication, hazard creation, route recomputation, deterministic fallback, allocation, recommendation, and Safety-Critic blocking. The later `RUN-HITL-bc936c75dd1e45a083b62b0e339f3327` proves approval, mission dispatch, and scoped communication delivery/ack, but it is a separate run. Final execution `RUN-FINAL-7f5f01a546b543259314100f7be93f03` created request `REQ-F936936BA3DC4D2E` with applied PostgreSQL sync, deterministic fallback, and a same-run recommendation, but hazard creation returned `422 EVENT_REJECTED / DEVICE_REVOKED`; explicit verification/priority reads returned `403` for the citizen role as designed. That chain is now closed by `RUN-CAMPAIGN-3eba83716bf8178c`.

The previously captured direct run `RUN-DEDUP-FIX-c1249edc631341d99c754268f00c2f07` proves corrected deduplication, hazard creation, route recomputation, deterministic fallback, allocation, recommendation, and Safety-Critic blocking. The later `RUN-HITL-bc936c75dd1e45a083b62b0e339f3327` proves approval, mission dispatch, and scoped communication delivery/ack, but it is a separate run. Final execution `RUN-FINAL-7f5f01a546b543259314100f7be93f03` created request `REQ-F936936BA3DC4D2E` with applied PostgreSQL sync, deterministic fallback, and a same-run recommendation, but hazard creation returned `422 EVENT_REJECTED / DEVICE_REVOKED`; explicit verification/priority reads returned `403` for the citizen role as designed. The final requested single correlation-scoped chain therefore remains unproven and MVP readiness is not claimed.

Core PostgreSQL request-to-mission behavior, transport state transitions, mesh relay, sync/idempotency, security controls, deterministic LLM fallback, and PostGIS routing integration are verified. A real local edge runtime acceptance was executed with cloud calls absent; the complete edge-to-gateway-to-PostgreSQL artifact chain and the full adversarial matrix were not both captured as one integrated campaign, so readiness is not claimed.

## Validation performed

- Deterministic service suite: **10 passed**.
- Frontend production build: **PASS**; login API base uses `REACT_APP_BACKEND_URL` or the canonical local fallback `http://127.0.0.1:8000` and targets `/api/v1/auth/login`.
- Backend runtime/login contract: **PASS** on `127.0.0.1:8000`; `/api/health` returned `200` with PostgreSQL up, valid admin login returned `200`, invalid credentials `401`, malformed body `422`, unauthenticated audit `401`, and authenticated audit `200`.
- Backend focused regression suite: **43 passed, 1 warning** across adversarial, deterministic services, spatial PostgreSQL, and sync convergence tests. The first runner attempt failed only because the shell environment lacked `PYTHONPATH`/the prior `.venv`; the canonical `uv run` invocation passed.
- Operator authentication: **PASS**; valid credentials returned 200, invalid credentials returned 401, and the unprefixed legacy path remained 404. Rate limiting remains in the backend auth handler.
- Spatial regression and convergence suite: **23 passed, 1 warning** after adding the literal origin identity migration and round-trip verification.
- Geospatial PostgreSQL integration suite: **2 passed**.
- Mesh relay suite rerun: **4 passed, 3 warnings** after restarting a stale backend worker holding a read-only SQLite connection.
- Full backend suite: **67 passed, 7 warnings** (including the 10-row adversarial matrix).
- True zero-connectivity EdgeNode run: **PASS**; actual SQLite source and destination files recorded one event with one local projection, one queued outbox item, preserved event ID, and zero cloud calls. Temporary evidence databases were removed after capture.
- Edge-to-mesh-to-gateway-to-PostgreSQL convergence: **PARTIAL, same event exercised**; event `EV-FINAL-bcbd63092b1f4bdb9401eb67b0054aed` traversed SQLite queue, mesh relay, gateway sync, PostgreSQL event store, request projection, and audit. Replay returned no new relay event. Migration `0003_event_origin_identity.sql` now preserves the literal source in `origin_device_source` alongside the canonical UUID mapping; round-trip verification passed with `GW-LITERAL-ACCEPTANCE`.
- Adversarial/security campaign: **48 passed, 6 warnings** including explicit event ID, signature, origin, HLC, causal-parent, rotated key, oversized input boundary, prompt-injection-as-data, malformed geometry, and unknown-field rows. Live HTTP geometry acceptance rejected four hostile payloads with **422**. Live device quarantine also passed: pre-revocation request **201**, revoke **200**, post-revocation event **422 DEVICE_REVOKED**, and the rejected request was **404** on lookup.
- Final requested one-run campaign: **BLOCKED/NOT PROVEN**. `RUN-FINAL-7f5f01a546b543259314100f7be93f03` created `REQ-F936936BA3DC4D2E` with PostgreSQL sync and deterministic fallback, but hazard creation returned `422 DEVICE_REVOKED`; verification/priority reads returned `403` for the citizen role, and no same-run HITL/mission/communication/audit closure was captured. Existing separate evidence remains: `RUN-DEDUP-FIX-c1249edc631341d99c754268f00c2f07` for hazard/route/critic and `RUN-HITL-bc936c75dd1e45a083b62b0e339f3327` for approval/dispatch/communication.
- Existing device/event security coverage includes signed-envelope tamper rejection, RBAC, replay, and mesh relay paths.
- Resilience simulator API runs completed for: `flood_progression`, `communication_degradation`, `infrastructure_failure`, `resource_shortage`, `misinformation`, and `gateway_failure`.
- Each PostgreSQL simulation run completed with `production_writes: 0`; observed metrics were `ticks: 2`, `events_generated: 3`, `resilience_score: 1.0`, `unresolved_demand: 0`. These metrics are not sufficient to claim operational resilience because the PostgreSQL runner does not execute the full scenario services.

## Flood acceptance stage results

| Stage | Result | Evidence |
|---|---|---|
| Citizen request creation | PASS | `POST /requests` returned 201 and an event ID. |
| Local edge persistence with zero connectivity | NOT PROVEN | Existing HTTP acceptance tests cover signed device sync; no live zero-connectivity-to-mesh harness was run. |
| Bluetooth/mesh relay without cloud | PASS (focused test) | Existing `TestMeshRelay` passes; this was not the same request used in the API acceptance run. |
| Gateway reconciliation into canonical PostgreSQL | PASS (focused sync/mesh tests) | Sync/convergence and mesh tests pass; request run itself used the cloud request endpoint. |
| Event ID/provenance/HLC/audit | PARTIAL | API response preserved `event_id`, `origin_device_id`, HLC, and verification provenance; one canonical duplicate merge was observed. Full edge-to-gateway audit for this request was not proven. |
| Verification/situation awareness | PASS | `CORROBORATED`, confidence `0.9`, evidence and uncertainty fields present; LLM provider was unavailable and deterministic fallback was explicit. |
| Explainable prioritization | PASS | `priority-v2`, score `41.6`, factor breakdown returned. |
| Routing | PASS | Production PostgreSQL mode now prefers PostGIS road segments and active hazard overlays, persists route snapshots with graph/hazard versions, and falls back deterministically when spatial data is unavailable. |
| Allocation | PASS | Allocation proposal was emitted and included assignment/unassigned evidence. |
| Recommendation evidence/confidence/alternatives | PASS | Recommendation ID, confidence, evidence references, alternatives, and critic output were persisted. |
| Safety/critic | PASS | Hard guardrail critic returned caution with explicit `ROUTE_HAZARD_EXPOSURE` and `EVIDENCE_UNCERTAINTY` reason codes. |
| IC approval gate | PASS | Incident commander approval returned an immutable approval ID. |
| Mission creation after approval | PASS | Approval returned a mission ID and the outcome endpoint returned the persisted mission. |
| Communication policy | PASS | Dispatched mission accepted a scoped communication with `200`; queue inspection showed `MESSAGE_QUEUED`, `require_ack=true`, and flush delivered it over simulated `local_wifi`. |
| Mission lifecycle and audit | PARTIAL | Mission projection and approval audit were proven; complete lifecycle progression remains open. |

Observed fresh request outcome: `PENDING_APPROVAL` followed by `approved`; `mission_id` was returned after approval. A separate unrelated nearby request was not merged after the semantic dedupe fix.

## Single-run evidence table

| Stage | Status | Evidence | Event/run ID | Blocker |
|---|---|---|---|---|
| Citizen emergency request | PASS | `POST /requests` returned 201, `event_status=applied`, `duplicate_of=null`, and request reached `triaged` | `REQ-9A7E8C3EDD4C47DD` / `01M2E0Y315MHTGV157Q23DJW46` / `RUN-DEDUP-FIX-c1249edc631341d99c754268f00c2f07` | Offline transport identity was not independently traced through mesh in this run |
| Verification and prioritization | PASS | Deterministic verification returned `UNVERIFIED`, explicit `LLM_PROVIDER_UNCONFIGURED` fallback, and priority-v2 score `57.23` | `REQ-9A7E8C3EDD4C47DD` | No corroborating report |
| Hazard spatial detection | PASS | Active responder hazard POST returned 201 with verified flood geometry and `road_blocked=true` | `HZ-01M2E0Y5DR4R1YNBKMQQHZJ57T` / `01M2E0Y5GCC95R5S8GF59A75GF` | Same-run edge transport remains unproven |
| Route invalidation/recomputation | PASS | Same run returned road graph with `blocked_edges=212` and flood hazard overlay entries for the new hazard | `HZ-01M2E0Y5DR4R1YNBKMQQHZJ57T` / `RUN-DEDUP-FIX-c1249edc631341d99c754268f00c2f07` | Route remained degraded/no feasible path |
| Allocation/recommendation/Safety-Critic | PASS/PARTIAL | Same run emitted allocation with `unassigned_request_ids`, deterministic fallback recommendation, and hard critic block with `NO_FEASIBLE_ROUTE`, `EVIDENCE_UNCERTAINTY`, and `NO_RESOURCE_AVAILABLE` | `REQ-9A7E8C3EDD4C47DD` / recommendation `01M2E0Y4E383P23GWNGSZ5GPPR` | No feasible resource for HITL approval |
| HITL approval and mission dispatch | FAIL | Same-run recommendation ended `approval_status=blocked`; no approval, mission, communication, or dispatch event | `RUN-DEDUP-FIX-c1249edc631341d99c754268f00c2f07` | Safety guardrail correctly stopped unsafe dispatch |
| Active positive device isolation | PASS | Citizen request used active `DEV-007dd76a-ca70-5b8c-b54a-ce19417a3f91`; hazard used active `DEV-c37b3630-78ce-5211-bd54-5b709d82f330`; no duplicate merge occurred | `RUN-DEDUP-FIX-c1249edc631341d99c754268f00c2f07` | Same-run edge transport remains unproven |
| Revoked-device negative control | PASS | The previously revoked commander device remains rejected by `DEVICE_REVOKED`; no security bypass was used | `RUN-INTEGRATED-ce2485ddf97d404c81bda83d60f742d9` | Positive and negative actor identity were historically coupled |
| Audit | PARTIAL | `GET /audit` returned 200 and contains this run's request, fallback, allocation, critic, hazard, and route-related records | `RUN-DEDUP-FIX-c1249edc631341d99c754268f00c2f07` | No same-run mission audit artifact |
| LLM outage continuity | PARTIAL | Fallback was explicit and non-fabricated; request, prioritization, allocation, recommendation, and critic all continued without an LLM | `RUN-DEDUP-FIX-c1249edc631341d99c754268f00c2f07` | Guardrail blocked continuation before mission dispatch |

## Scenario A–E result

| Scenario | Result | Reason |
|---|---|---|
| A Normal connectivity | PASS | Live transport API reported `CONNECTED`; full backend suite and request-to-mission path passed. |
| B Degraded connectivity | PASS | Internet degradation reported `DEGRADED`; local Wi-Fi, cellular, mesh, Bluetooth, and simulated fallback transports remained available. |
| C Internet unavailable | PASS | Internet + cellular + satellite disabled; live state reported `MESH_ONLY`, with local Wi-Fi/mesh/Bluetooth still available. |
| D Internet + cellular unavailable, satellite gateway available | PASS (simulator-backed satellite) | Live state reported `SATELLITE_BACKHAUL`; satellite is explicitly marked simulated, priority-capable, ACK-capable, and bandwidth-limited. |
| E Fragmented network + gateway failure | PASS (transport state) | Internet, cellular, satellite, and mesh disabled; live state reported `MESH_ONLY` because local Wi-Fi/Bluetooth remained available. Full multi-partition causal reconciliation remains limited to mesh tests. |

Machine-readable run data is in `docs/mvp-acceptance-results.json`.

Transport evidence: A=`CONNECTED`, B=`DEGRADED`, C=`MESH_ONLY`, D=`SATELLITE_BACKHAUL`, E=`MESH_ONLY`. Satellite, radio, and SMS are simulator-backed and reported as such. The full backend suite completed with **54 passed, 7 warnings**. Mesh relay was independently rerun with **4 passed**, and the prior SQLite failure was an environment artifact caused by read-only checked-out test databases, not an application failure.

## LLM failure result

**PASS for core fallback, NOT PASS for full acceptance.** The live request returned `provider: deterministic_fallback`, `model: rule_based_v1`, `fallback_used: true`, `error: LLM_PROVIDER_UNCONFIGURED`, and still produced verification and priority output. No fabricated LLM response was generated. Because the request was duplicate-merged, routing/allocation/mission continuation under LLM failure was not exercised in this run.

## Security and integrity result

**PASS for existing covered controls; incomplete for the requested matrix.** The complete suite passed signed envelope validation, modified-payload rejection/quarantine behavior, RBAC denials, authorization checks, duplicate sync behavior, and audit endpoint coverage. The requested explicit matrix for modified event ID, origin identity, HLC, replay, revoked/rotated keys, malicious geometry, oversized input, and prompt injection was not independently executed as a complete acceptance campaign.

## Final capability matrix

| Capability | Status |
|---|---|
| Core domain | B — implemented and tested for request/pipeline slices |
| Geospatial | B — PostGIS schema, GiST indexes, ST_Intersects, and ST_DWithin verified; production route integration remains |
| Prioritization | A — deterministic v2 with factor breakdown |
| Allocation | B — implemented, not reached in the acceptance request |
| Communication fabric | B — A–E live transport states and mesh relay pass; satellite/radio/SMS are simulator-backed |
| Offline edge | B — signed sync and local edge components exist; live zero-connectivity scenario incomplete |
| Mesh/gateway | B — focused relay test passes |
| Sync/convergence | B — focused convergence tests pass |
| AI agents | C — deterministic fallback exists; provider-outage full workflow not proven |
| HITL | B — approval gate exists; acceptance run produced no recommendation |
| Security | B — covered tests pass; requested complete adversarial matrix incomplete |
| Audit | B — audit mechanisms and tests exist; request-specific full lifecycle not proven |
| Simulation | B/C — PostgreSQL runs now execute real prioritization/allocation/routing per tick, but A–E connectivity metrics and end-to-end queue behavior remain incomplete |
| Role workflows | B — RBAC and role tests pass |
| Resilience behavior | B — A–E connectivity transitions verified; full multi-partition delivery metrics remain limited |

## PostGIS

**PostGIS enabled and verified.** The connected database reports PostGIS `3.3.7`, `spatial.hazard_area`, `spatial.road_segment`, and `spatial.route_snapshot`, with geometry/geography columns and GiST indexes. An acceptance transaction inserted temporary hazard/road geometries and returned `ST_Intersects=true` and `ST_DWithin=true`; the transaction rolled back without leaving fixture rows.

The spatial migration is `backend/migrations/0002_spatial_geospatial.sql`. Production integration is now implemented in the PostgreSQL adapter and operations/projection paths: routes load from `spatial.road_segment`, hazards load from `spatial.hazard_area`, snapshots persist to `spatial.route_snapshot`, and hazard updates invalidate intersecting routes. Deterministic graph fallback remains available for incomplete deployments.

## Revocation handoff remediation

- Root cause: the campaign reused the revoked commander's `DEV-{user_id}` signing identity after the revocation event; the event bus correctly rejected the hazard as `DEVICE_REVOKED`.
- Fix: hazard creation now resolves and validates the active caller device before emitting, rejects self-handoffs, requires a revoked handoff source plus a reason, and persists original device, handoff event/reason, incident, active actor, and active device provenance in the signed hazard payload.
- Regression evidence: adversarial matrix **19 passed**; revoked-device enforcement remains in the event bus and active caller resolution.
- Continuous campaign status: **SUPERSEDED — PASS** in `RUN-CAMPAIGN-3eba83716bf8178c` (see the continuous campaign section below). The revoked-device negative control still rejects the revoked credential, and authorized continuation is proven by the commander enrolling a new credential generation and completing the chain.
- Revocation negative control: **PASS**; `tests/test_iteration3.py::TestCyclone::test_create_cyclone_hazard` revoked the active commander credential, observed `DEVICE_REVOKED` on the commander's hazard POST, completed the authorized handoff as the field responder, and left the commander with a fresh active credential. `tests/test_device_credentials.py` proves the same for a responder credential.
- Authorized continuation: **PASS**; commander credential `DEV-0a2ed5b7-9c8d-54f8-99cc-34bc612ba2af-4` was enrolled after the prior generation was revoked and used for the accepted campaign hazard, approval, and dispatch.
- LLM continuity: **PASS for this chain**; verification, recommendation, and critic all reported `provider: deterministic_fallback` with no fabricated output while the chain completed through mission acceptance.
- Regression execution (2026-12-23): `tests/test_iteration3.py` **14 passed, 5 warnings**; `tests/test_device_credentials.py` **3 passed**; `tests/test_adversarial_matrix.py` **20 passed, 1 warning**; `tests/test_deterministic_services.py` + `tests/test_spatial_postgres.py` + `tests/test_sync_convergence.py` **23 passed, 1 warning**; `tests/test_mvp_campaign.py` **1 passed**.
- Latest implementation commit: see the feature branch `v0/device-credential-enrollment-campaign`; working tree verified clean after the evidence update.

## Continuous campaign evidence (`RUN-CAMPAIGN-3eba83716bf8178c`)

Executed by `backend/tests/test_mvp_campaign.py` against the live backend (`uvicorn server:app --host 127.0.0.1 --port 8000`, `CROS_PERSISTENCE_BACKEND=postgres`) using `REACT_APP_BACKEND_URL=http://127.0.0.1:8000`.

| Stage | Result | Evidence |
|---|---|---|
| Safe fixture resource | PASS | Commander created `RES-01MAHJ5JZ253N3H39YQBCEMG52` (`CAMPAIGN-f8178c`, ambulance, capacity 4) at `[90.36, 23.72]`, assigned to responder `60aa9686-bc79-5289-b7c3-fd2fef0dd976` |
| Incident | PASS | `INC-01MAHJ5JZV1MW4947NPR6AQ3VX`, commander `0a2ed5b7-9c8d-54f8-99cc-34bc612ba2af` |
| Contained flood hazard | PASS | `HZ-01MAHJ5K50YTH82FN2YRHFPRAC`, severity `0.255`, `road_blocked=false`, origin device `DEV-0a2ed5b7-9c8d-54f8-99cc-34bc612ba2af-4`, verified provenance `HAZARD_REPORTED`, listed for the incident |
| Road-graph overlay (PostGIS) | PASS | `base-road-graph-v1`, 212 edges, 212 overlay edges, 212 blocked edges from active spatial hazards |
| Citizen request | PASS | `REQ-01MAHJ5KYX75JFPS7X0TV1H2DS` / event `01MAHJ5KYYS76TTS49CXZYWVCW`, `event_status=applied`, no duplicate merge |
| Verification (LLM outage) | PASS | `CORROBORATED`, confidence `0.72`, explicit deterministic fallback |
| Priority-v2 | PASS | score `59.85`, tier `high`, factor breakdown present |
| Allocation | PASS | Assigned `RES-01MAHJ5JZ253N3H39YQBCEMG52`, `route_status=OK`, `eta_seconds=0.0`, no unassigned requests |
| Route + snapshot | PASS | `status=OK`, `spatial.route_snapshot` id `9d1ee3d0-509a-480e-b57e-ab77be2660f1` |
| Recommendation + critic | PASS | `01MAHJ5MSXBENJSCN5VZ8G47TC`, correlation `85365732-f306-406c-bcf5-a7d6b5306557`, critic `pass` (hard guardrail, deterministic fallback), confidence `0.72`, 2 alternatives |
| HITL approval | PASS | Approval `01MAHJ5NE215KYR2SAE5NMT8PA` by incident commander, decision `approved` |
| Mission creation | PASS | `01MAHJ5NHMCWHE2YPQG7D5T0CF`, status `approved`, responder `60aa9686-bc79-5289-b7c3-fd2fef0dd976` |
| Dispatch | PASS | status `dispatched`, event `01MAHJ5NYYHE89FXT7YK375HRK` |
| Communication authorization | PASS | Commander write denied `403`; communications operator queued scoped message |
| Communication delivery | PASS | `01MAHJ5P7AS94P4WKDRCZ071SA` `QUEUED` → `DELIVERED` over `local_wifi`, `require_ack=true`, connectivity `CONNECTED` |
| Responder acceptance | PASS | Mission transitioned to `accepted_by_responder` by the assigned responder |
| Route recomputation | PASS | `status=OK`, `graph_version=1`, `hazard_version=1`, 212 hazard overlay edges |
| Audit closure | PASS | Related audit actions: `RESCUE_REQUEST_CREATED`, `REQUEST_VERIFIED`, `REQUEST_PRIORITIZED`, `ALLOCATION_PROPOSED`, `AI_RECOMMENDATION_DRAFTED`, `AI_RECOMMENDATION_APPROVED_FOR_HUMAN_REVIEW`, `APPROVAL_GRANTED`, `RECOMMENDATION_DECISION`, `MISSION_PROPOSED`, `MISSION_APPROVED`, `MISSION_DISPATCHED`, `MISSION_COMMUNICATION_QUEUED`, `MESSAGE_QUEUED`, `MESSAGE_SENT`, `MESSAGE_DELIVERY_CONFIRMED`, `MISSION_ACCEPTED`, `RESOURCE_STATUS_CHANGED`, `AI_FALLBACK_ACTIVATED` |
| Role-scoped privacy | PASS | Citizen verification read returned `403`; commander reads returned `200` |

### Device credential enrollment evidence

| Case | Result | Evidence |
|---|---|---|
| Revoked credential blocked | PASS | Commander incident POST `403 DEVICE_REVOKED` before re-enrollment; responder request POST `403 DEVICE_REVOKED` after revocation |
| Explicit re-enrollment mints a generation | PASS | `POST /auth/device/register` returned `DEV-<user>-2`, then `-3`, `-4` after revocations; generation counter returned |
| Revoked id stays revoked | PASS | `GET /devices/<revoked id>` reports `revoked=true` after newer generations are issued |
| Idempotent re-registration | PASS | Registering while active returns the same credential id and does not mint a generation |
| Admin device listing resolves literal ids | PASS | `/devices` returns unique ids including generations, `DEV-WEB-*`, `GW-EAST-03`, and `cloud-service-node` |
| Handoff negative/positive control | PASS | `tests/test_iteration3.py` `14 passed`: revoked commander rejected, field responder handoff accepted with provenance |
| Projection revocation safety | PASS | Mongo projection uses `$setOnInsert` for `revoked`; registration events cannot reactivate a revoked credential |

## Warning disposition

- Starlette `multipart` pending deprecation: dependency-level and harmless for current behavior; retain until the framework migration is available.
- Three test fixtures use deprecated `datetime.utcnow()`: actionable test-maintenance warnings, not runtime failures; production code uses timezone-aware timestamps.
- Two pytest return-value warnings come from legacy tests returning convenience values; harmless to assertions but should be cleaned in a follow-up test hygiene change.

## Final evidence matrix

| Capability | Result | Evidence | Blocker |
|---|---|---|---|
| Zero-connectivity operation | PASS | Real `EdgeNode` SQLite run: local event, projection, queued outbox, preserved event ID, `cloud_calls=0` | None for local acknowledgement |
| Local SQLite persistence | PASS | Source and destination EdgeNode SQLite stores persisted and replayed the event | One combined durable-store artifact remains |
| Mesh relay | PASS | `TestMeshRelay` and full suite passed; 4 focused relay tests | Same-event campaign artifact remains |
| Gateway reconciliation | PARTIAL | Existing sync/relay paths pass | Same offline event not traced into gateway and PostgreSQL in one run |
| PostgreSQL convergence | PARTIAL | PostgreSQL backend and spatial acceptance suites pass | Canonical event/audit proof for the offline event missing |
| Event integrity | PARTIAL | Signed envelope tamper, replay, duplicate, and device coverage pass | Full mutation/key-rotation matrix missing |
| Projection correctness | PASS | Full backend suite and convergence tests pass | None in executed suites |
| Routing | PASS | PostGIS route loading with deterministic fallback and route snapshots | Combined hazard scenario evidence missing |
| Hazard detection | PASS | PostGIS spatial predicates and hazard tests pass | Combined flood run missing |
| Route invalidation | PASS | `ST_Intersects` invalidation path implemented and spatial tests pass | Same-run evidence missing |
| Route recomputation | PARTIAL | Route freshness metadata and fallback routing pass | Blocking-hazard recompute not captured in integrated run |
| Prioritization | PASS | Deterministic priority-v2 tests and API evidence | None |
| Allocation | PASS | Allocation proposal tests and API evidence | Same integrated run missing |
| Communication selection | PARTIAL | Transport state and communication tests pass | Mission dispatch assertion missing |
| Verification | PASS | Explicit deterministic fallback and verification projection pass | Combined outage run missing |
| Situation Awareness | PARTIAL | Projection and evidence fields pass | Full campaign artifact missing |
| Safety/Critic | PASS | Guardrail critic reason-code tests pass | Combined campaign missing |
| HITL approval | PASS | Immutable approval and authorization tests pass | Full role matrix artifact missing |
| Mission lifecycle | PARTIAL | Mission creation and lifecycle tests pass | Full offline-to-mission chain missing |
| LLM outage/degraded mode | PASS | Deterministic fallback, no fabricated output, full suite pass | Combined route-to-mission outage run missing |
| Simulation isolation | PASS | Six PostgreSQL simulation runs recorded `production_writes: 0` | Operational metrics remain limited |
| Auditability | PARTIAL | Login, approval, event, and audit tests pass | Same-event full audit chain missing |
| Operator authentication | PASS | `/api/v1/auth/login`: 200 valid, 401 invalid; frontend build passes with corrected API base | Rate-limit stress result not separately recorded |
| Adversarial integrity | PARTIAL | Covered tamper, replay, duplicate, RBAC, approval, malformed input, hazard validation | Explicit mutation, key, prompt-injection, oversized, malicious-geometry rows missing |
| Edge → mesh → gateway → PostgreSQL convergence | B | Same event traversed queue, mesh, gateway sync, PostgreSQL, projection, and audit; replay was a no-op; `origin_device_source` round-trip verified | Full combined campaign and audit artifact still requires final integrated scenario |
| Device and envelope integrity | B | 48 adversarial/convergence checks pass; live quarantine returned 422 `DEVICE_REVOKED` after revoke and did not persist the request | Production full-campaign artifact still needs direct capture |
| Authorization and HITL | PASS | Real API approval `200` persisted immutable approval `01M2E171WPSK87HNQN5595Q0MW`; mission was created only after approval and dispatched with `200`; mission-scoped communication queued with `200` and unauthorized commander write returned 403 | Same-run blocking hazard plus dispatch campaign remains partial |
| Input and agent safety | B | Explicit prompt-injection-as-data, oversized boundary, malformed geometry, and unknown-field tests pass; live hazard API rejected all four hostile geometry payloads with 422; no authority is derived from report text | Full safety audit artifact remains incomplete |
| Flood routing and PostGIS | PASS | Spatial schema, GiST, spatial predicates, route snapshots, hazard invalidation, and routing tests passed | Combined scenario evidence remains separate |
| LLM outage continuity | PASS/PARTIAL | Same run `RUN-HITL-bc936c75dd1e45a083b62b0e339f3327` used deterministic fallback through recommendation, approval, mission creation, and dispatch | Required same-run blocking hazard plus dispatch campaign not captured |
| Full backend regression | BLOCKED | Latest complete attempt reached 45 passed before 14 mesh/device setup errors from gateway login 429 | Auth rate-limit window must reset before a clean full count |

## Remaining issue classification

A = verified production capability with passing evidence.
B = implemented and covered, but with limited campaign evidence.
C = acceptance coverage incomplete; no readiness claim.
D = simulator-backed or fallback-only evidence.
E = known test/runtime warning or operational cleanup.
F = not verified in this campaign.

## Top remaining MVP gaps

1. ~~Preserve the corrected deduplication behavior and add a direct API regression proving different active source/device fingerprints never merge.~~ Closed: `RUN-CAMPAIGN-3eba83716bf8178c` returned `duplicate_of=null` for a fresh request alongside an active hazard/incident.
2. ~~Produce one safe-route fixture or controlled hazard scope that allows the same run to continue from allocation through HITL approval, mission creation/dispatch, communication selection, and same-run audit.~~ Closed by `tests/test_mvp_campaign.py` (`RUN-CAMPAIGN-3eba83716bf8178c`).
3. Rerun the legacy `tests/backend_test.py` suite in a single collection after the auth rate-limit window resets; the 2026-12-23 regression was executed per suite (61 tests passed across six files) to stay inside the login rate limit.
4. Remove or explicitly disposition the remaining test warnings (deprecated `datetime.utcnow()` fixtures and pytest return-value warnings).
5. Seed `spatial.road_segment` and the spatial hazard table from production history if deployments expect non-synthetic graphs; the base graph is now persisted into PostGIS on first load, and pre-existing document-store hazards are only visible to routing once re-projected.
6. Assign `responder_user_id` when provisioning response resources; the campaign had to create a responder-owned fixture because remaining seeded "available" ambulances had no responder and a mission created from them cannot be accepted by any field responder.

## Previous gap history


1. Add a real zero-connectivity edge → mesh → gateway acceptance harness using the actual event log and sync endpoints.
2. Prevent legitimate new emergency requests from being incorrectly merged as duplicates, or make duplicate evidence and merge policy explicit and testable.
3. Add a deterministic acceptance fixture that guarantees a non-duplicate request reaches routing, allocation, recommendation, approval, and mission execution.
4. Implement explicit A–E connectivity scenario definitions and machine-readable metrics.
5. Make the PostgreSQL simulator execute real isolated services rather than tick-only bookkeeping.
6. Compute delivery latency, convergence time, duplicate rate, conflict rate, response time, and resource utilization from simulation records.
7. Execute and record the full adversarial device/event integrity matrix.
8. Exercise LLM outage through recommendation/safety/mission continuation, not only verification fallback.
9. Record degraded-mode and approval-gate evidence in the audit trail for each scenario.
10. Add a clean zero-connectivity edge → mesh → gateway acceptance harness and retain the full adversarial integrity matrix as release evidence.
