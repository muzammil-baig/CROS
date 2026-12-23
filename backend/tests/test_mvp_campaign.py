"""Single continuous MVP acceptance campaign against a live backend.

One run_id, one incident, one hazard, one request, one decision chain:
  incident + hazard -> citizen request -> verification -> priority-v2 ->
  allocation -> route -> recommendation + safety critic -> IC approval ->
  mission -> dispatch -> scoped communication -> delivery -> responder accept
  -> route recompute -> audit closure.

The test prints a JSON evidence blob between the markers below so the
acceptance record can quote exact identifiers from the run.
"""
import json
import os
import random

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
API = f"{BASE_URL}/api/v1"
TIMEOUT = 120

EVIDENCE = "###MVP_CAMPAIGN_EVIDENCE###"

CREDS = {
    "admin": ("baigmuzammil62@gmail.com", "CrosAdmin!2026"),
    "commander": ("cmd.rahman@cros.gov", "CrosDemo!2026"),
    "citizen": ("citizen.hasan@example.com", "CrosDemo!2026"),
    "comms": ("comms.silva@cros.gov", "CrosDemo!2026"),
    "responder": ("resp.torres@cros.gov", "CrosDemo!2026"),
}

# category suited to each asset kind (allocation suitability >= 0.25)
CATEGORY_FOR_KIND = {
    "ambulance": "medical",
    "helicopter": "medical",
    "boat": "rescue",
    "team": "rescue",
    "truck": "evacuation",
}


def _ulid():
    alpha = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    return "".join(random.choice(alpha) for _ in range(26))


def _login(email, password):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
    assert r.status_code == 200, f"login {email}: {r.status_code} {r.text[:200]}"
    return r.json()["access_token"]


def _H(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _ok(response, expected, label):
    assert response.status_code in expected, f"{label}: {response.status_code} {response.text[:400]}"
    return response.json() if response.content else {}


@pytest.fixture(scope="module")
def tokens():
    return {role: _login(*creds) for role, creds in CREDS.items()}


def _box(lon, lat, half=0.004):
    return {"type": "Polygon", "coordinates": [[
        [lon - half, lat - half], [lon + half, lat - half],
        [lon + half, lat + half], [lon - half, lat + half],
        [lon - half, lat - half]]]}


def test_single_continuous_flood_campaign(tokens):
    run_id = f"RUN-CAMPAIGN-{random.getrandbits(64):016x}"
    evidence = {"run_id": run_id}

    # -- 0. Intentionally safe fixture: a single responder-owned asset placed at
    #       a cooperative-resource site outside the highest-severity hazard core.
    users = _ok(requests.get(f"{API}/users", headers=_H(tokens["admin"]), timeout=30), (200,), "users")
    responder_row = next(u for u in users["items"]
                         if u.get("email") == CREDS["responder"][0] and u.get("role") == "field_responder")
    fixture = _ok(requests.post(f"{API}/resources", headers=_H(tokens["commander"]), json={
        "kind": "ambulance",
        "label": f"CAMPAIGN-{run_id[-6:]}",
        "capacity": 4,
        "location": {"type": "Point", "coordinates": [90.36, 23.72]},
        "responder_user_id": responder_row["user_id"],
    }, timeout=30), (200, 201), "fixture resource")
    resource = fixture
    coords = resource["location"]["coordinates"]
    category = CATEGORY_FOR_KIND[resource["kind"]]
    assert resource["status"] == "available"
    assert resource["responder_user_id"] == responder_row["user_id"]
    evidence["resource"] = {"resource_id": resource["resource_id"], "kind": resource["kind"],
                            "label": resource.get("label"), "location": coords,
                            "responder_user_id": resource["responder_user_id"]}

    # -- 1. Commander credential must be active (re-enroll after a revocation),
    #       then creates the controlling incident.
    incident_body = {
        "name": f"MVP campaign {run_id}", "hazard_type": "flood", "severity": "high",
        "location": {"type": "Point", "coordinates": coords},
    }
    inc = requests.post(f"{API}/incidents", headers=_H(tokens["commander"]),
                        json=incident_body, timeout=30)
    if inc.status_code in (401, 403) and "DEVICE_REVOKED" in inc.text:
        enrolled = _ok(requests.post(f"{API}/auth/device/register",
                                     headers=_H(tokens["commander"]),
                                     json={"device_type": "command_center",
                                           "label": "campaign re-enrollment"}, timeout=20),
                       (200,), "commander enroll")
        evidence["commander_reenrolled_device"] = enrolled["device_id"]
        inc = requests.post(f"{API}/incidents", headers=_H(tokens["commander"]),
                            json=incident_body, timeout=30)
    incident = _ok(inc, (201,), "incident create")["incident"]
    incident_id = incident["incident_id"]
    evidence["incident_id"] = incident_id
    evidence["commander_user_id"] = incident.get("commander_user_id")

    # -- 2. Commander reports a contained flood hazard at the incident location.
    hazard_body = {
        "hazard_type": "flood", "incident_id": incident_id,
        "geometry": _box(coords[0], coords[1]),
        "description": f"Campaign contained flood {run_id}",
        "water_level_m": 0.5, "rise_rate_m_per_hour": 0.1,
    }
    hazard = _ok(requests.post(f"{API}/hazards", headers=_H(tokens["commander"]),
                               json=hazard_body, timeout=30), (200, 201), "hazard create")
    hazard_id = hazard["hazard_id"]
    hazard_doc = hazard["hazard"]
    assert hazard_doc["incident_id"] == incident_id
    assert hazard_doc["origin_device_id"].startswith("DEV-")
    assert hazard_doc["origin_actor_id"] == incident["commander_user_id"]
    assert hazard["hazard_module"] == "flood"
    evidence["hazard"] = {"hazard_id": hazard_id, "severity": hazard.get("severity"),
                          "road_blocked": hazard.get("road_blocked"),
                          "origin_device_id": hazard_doc["origin_device_id"],
                          "origin_actor_id": hazard_doc["origin_actor_id"],
                          "verification": hazard_doc.get("verification")}

    provenance = _ok(requests.get(f"{API}/hazards/{hazard_id}/provenance",
                                  headers=_H(tokens["commander"]), timeout=20), (200,), "hazard provenance")
    assert any(e.get("event_type") == "HAZARD_REPORTED" for e in provenance.get("events", [])), \
        provenance.get("events")
    evidence["hazard_provenance_events"] = [e.get("event_type") for e in provenance.get("events", [])]

    active_for_incident = _ok(requests.get(f"{API}/hazards",
                                           params={"incident_id": incident_id},
                                           headers=_H(tokens["commander"]), timeout=20),
                              (200,), "hazards by incident")
    assert any(h["hazard_id"] == hazard_id for h in active_for_incident.get("items", [])), \
        active_for_incident.get("items")

    road_graph = _ok(requests.get(f"{API}/geo/road-graph", headers=_H(tokens["commander"]),
                                  timeout=30), (200,), "road graph")
    overlay = road_graph.get("overlay") or {}
    assert overlay, "road graph hazard overlay is empty"
    overlay_hazards = {str(v.get("hazard_id")) for v in overlay.values()}
    evidence["road_graph"] = {"graph_id": road_graph.get("graph_id"),
                              "blocked_edges": road_graph.get("blocked_edges"),
                              "overlay_edges": len(overlay),
                              "overlay_hazard_count": len(overlay_hazards),
                              "hazard_listed_for_incident": True}

    # -- 3. Citizen request -> pipeline (verification, priority, allocation,
    #       route, recommendation, critic).
    req = _ok(requests.post(f"{API}/requests", headers=_H(tokens["citizen"]), json={
        "category": category,
        "description": f"Campaign {run_id}: responder needed at {resource.get('label')}",
        "location": {"type": "Point", "coordinates": coords},
        "people_count": 1,
        "incident_id": incident_id,
    }, timeout=TIMEOUT), (201,), "request create")
    request_id = req["request_id"]
    assert req["event_status"] == "applied", req.get("event_status")
    pipeline = req["pipeline"]
    assert pipeline.get("duplicate_of") is None, pipeline.get("duplicate_of")
    verification = pipeline["verification"]
    assert verification["status"] in ("UNVERIFIED", "CORROBORATED", "STALE"), verification
    priority = pipeline["priority"]
    assert priority["scoring_version"] == "priority-v2", priority
    assert priority["factors"], priority
    allocation = pipeline["allocation"]
    assert allocation["assignments"], allocation
    assignment = allocation["assignments"][0]
    assert assignment["route_status"] in ("OK", "DEGRADED_ROUTE"), assignment
    route = pipeline["route"]
    assert route["status"] in ("OK", "DEGRADED_ROUTE"), route
    rec = pipeline["recommendation"]
    recommendation_id = rec["recommendation_id"]
    assert rec["approval_status"] == "pending_approval", rec["approval_status"]
    assert rec["critic"]["result"] in ("pass", "caution"), rec["critic"]
    assert rec["alternatives"] is not None and rec["evidence_refs"], rec
    assert rec["proposed_action"]["resource_id"] == assignment["resource_id"]
    correlation_id = rec["correlation_id"]
    evidence.update({
        "request_id": request_id,
        "event_id": req.get("event_id"),
        "verification": {"status": verification["status"],
                         "confidence": verification["confidence"],
                         "uncertainty": verification.get("uncertainty"),
                         "llm_fallback": (verification.get("llm_reasoning") or {}).get("fallback_used")},
        "priority": {"version": priority["scoring_version"], "tier": priority["tier"],
                     "score": priority["score"], "factors": priority["factors"]},
        "allocation": {"resource_id": assignment["resource_id"], "label": assignment.get("resource_label"),
                       "route_status": assignment["route_status"], "eta_seconds": assignment["eta_seconds"],
                       "unassigned": allocation.get("unassigned_request_ids")},
        "route": {"status": route["status"], "distance_m": route["distance_m"],
                  "eta_seconds": route["eta_seconds"], "route_id": route.get("route_id")},
        "recommendation_id": recommendation_id,
        "correlation_id": correlation_id,
        "critic": {"result": rec["critic"]["result"], "reason_codes": rec["critic"]["reason_codes"],
                   "mode": rec["critic"].get("mode"), "fallback_used": rec["critic"].get("fallback_used")},
        "recommendation_confidence": rec["confidence"],
        "alternatives": len(rec["alternatives"]),
    })

    # -- 4. Commander reads verification/priority (role-scoped, 200) and
    #       citizen read is denied.
    assert requests.get(f"{API}/requests/{request_id}/verification",
                        headers=_H(tokens["commander"]), timeout=20).status_code == 200
    assert requests.get(f"{API}/requests/{request_id}/priority",
                        headers=_H(tokens["commander"]), timeout=20).status_code == 200
    citizen_read = requests.get(f"{API}/requests/{request_id}/verification",
                                headers=_H(tokens["citizen"]), timeout=20)
    assert citizen_read.status_code == 403, citizen_read.status_code
    evidence["citizen_verification_read_status"] = citizen_read.status_code

    # -- 5. HITL: incident commander approves; mission is created.
    approval = _ok(requests.post(f"{API}/recommendations/{recommendation_id}/approve",
                                 headers=_H(tokens["commander"]),
                                 json={"reason": "Campaign IC approval: route and asset verified"},
                                 timeout=TIMEOUT), (200,), "approve")
    assert approval["decision"] == "approved", approval
    mission_id = approval["mission_id"]
    assert mission_id, approval
    outcome = _ok(requests.get(f"{API}/recommendations/{recommendation_id}/outcome",
                               headers=_H(tokens["commander"]), timeout=30), (200,), "outcome")
    assert outcome["approval_status"] == "approved", outcome.get("approval_status")
    assert outcome["mission"]["mission_id"] == mission_id
    assert outcome["mission"]["status"] == "approved", outcome["mission"]["status"]
    evidence["approval"] = {"approval_id": approval["approval_id"], "decision": approval["decision"],
                            "mission_id": mission_id, "mission_status": outcome["mission"]["status"]}

    # -- 6. Dispatch.
    dispatch = _ok(requests.post(f"{API}/missions/{mission_id}/dispatch",
                                 headers=_H(tokens["commander"]),
                                 json={"reason": "Campaign dispatch"}, timeout=TIMEOUT),
                   (200,), "dispatch")
    assert dispatch["status"] == "dispatched", dispatch
    evidence["dispatch"] = {"status": dispatch["status"], "event_id": dispatch.get("event_id")}

    # -- 7. Scoped communication: commander is denied, comms operator queues it.
    denied = requests.post(f"{API}/missions/{mission_id}/communications",
                           headers=_H(tokens["commander"]),
                           json={"recipient": resource.get("label") or "responder",
                                 "message": "Unauthorized attempt", "priority": "high"}, timeout=30)
    assert denied.status_code == 403, denied.status_code
    evidence["commander_communication_status"] = denied.status_code
    message = _ok(requests.post(f"{API}/missions/{mission_id}/communications",
                                headers=_H(tokens["comms"]),
                                json={"recipient": resource.get("label") or "responder",
                                      "message": f"Campaign {run_id}: proceed to request {request_id}",
                                      "priority": "high", "require_ack": True}, timeout=60),
                  (200,), "communication")
    message_id = message["message_id"]
    assert message["state"] == "QUEUED" and message["require_ack"] is True, message

    queue_before = _ok(requests.get(f"{API}/comm/queue", headers=_H(tokens["comms"]), timeout=30),
                       (200,), "queue")
    before_item = next(i for i in (queue_before.get("items") or []) if i["message_id"] == message_id)
    assert before_item["state"] == "QUEUED", before_item["state"]

    flush = _ok(requests.post(f"{API}/comm/queue/flush", headers=_H(tokens["comms"]), timeout=60),
                (200,), "flush")
    delivered_entry = next((r for r in flush["results"] if r["message_id"] == message_id), None)
    assert delivered_entry and delivered_entry["delivered"] is True, flush
    queue_after = _ok(requests.get(f"{API}/comm/queue", headers=_H(tokens["comms"]), timeout=30),
                      (200,), "queue after")
    after_item = next(i for i in (queue_after.get("items") or []) if i["message_id"] == message_id)
    assert after_item["state"] == "DELIVERED", after_item["state"]
    evidence["communication"] = {"message_id": message_id, "state_before": before_item["state"],
                                 "state_after": after_item["state"],
                                 "transport": after_item.get("transport"),
                                 "delivered": delivered_entry["delivered"],
                                 "require_ack": after_item.get("require_ack"),
                                 "connectivity_state": flush.get("connectivity_state")}

    # -- 8. The assigned responder accepts the mission (mission lifecycle).
    mission = _ok(requests.get(f"{API}/missions/{mission_id}",
                               headers=_H(tokens["commander"]), timeout=30), (200,), "mission")
    assert mission.get("responder_user_id") == responder_row["user_id"], mission.get("responder_user_id")
    accept = _ok(requests.post(f"{API}/missions/{mission_id}/accept",
                               headers=_H(tokens["responder"]),
                               json={"reason": "Campaign responder acceptance"}, timeout=60),
                 (200,), "responder accept")
    assert accept["status"] == "accepted_by_responder", accept
    evidence["mission_lifecycle"] = {"responder_user_id": mission["responder_user_id"],
                                     "status": accept["status"]}

    # -- 9. Route recompute with the current hazard overlay.
    recompute = _ok(requests.post(f"{API}/missions/{mission_id}/route/recompute",
                                  headers=_H(tokens["commander"]), timeout=60), (200,), "recompute")
    assert recompute["route"]["status"] in ("OK", "DEGRADED_ROUTE"), recompute["route"]["status"]
    evidence["route_recompute"] = {"status": recompute["route"]["status"],
                                   "graph_version": recompute["route"].get("graph_version"),
                                   "hazard_version": recompute["route"].get("hazard_version"),
                                   "hazard_overlay_edges": recompute["route"].get("hazard_overlay_edges")}

    # -- 10. Audit closure for this run's entities.
    audit = _ok(requests.get(f"{API}/audit", headers=_H(tokens["admin"]), timeout=30), (200,), "audit")
    items = audit.get("items") or []
    related = [a for a in items if a.get("entity_id") in (recommendation_id, mission_id, message_id)]
    actions = sorted({a.get("action") for a in related} | {
        a.get("action") for a in items if a.get("correlation_id") == correlation_id})
    evidence["audit"] = {"count": len(items), "related_actions": actions}
    assert "RECOMMENDATION_DECISION" in actions, actions
    assert "MISSION_COMMUNICATION_QUEUED" in actions, actions

    outcome_final = _ok(requests.get(f"{API}/recommendations/{recommendation_id}/outcome",
                                     headers=_H(tokens["commander"]), timeout=30), (200,), "outcome final")
    evidence["final_outcome"] = {"approval_status": outcome_final["approval_status"],
                                 "mission_status": outcome_final["mission_status"]}
    assert outcome_final["approval_status"] == "approved"
    assert outcome_final["mission_status"] == "accepted_by_responder", outcome_final["mission_status"]

    print(EVIDENCE + json.dumps(evidence, default=str) + EVIDENCE)
