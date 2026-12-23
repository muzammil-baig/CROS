"""Shared router helpers: event ingestion, idempotency, privacy scoping."""
from __future__ import annotations

import copy
import uuid
from typing import Optional

from fastapi import Header

from .. import edge_keystore
from ..auth import has_permission
from ..config import PERSISTENCE_BACKEND
from ..db import db as prod_db
from ..errors import ApiError
from ..events import bus
from ..models import utcnow_iso
from ..crypto import verify
from ..ulid import new_ulid


MAX_DEVICE_GENERATION = 64
DEVICE_PREFIX = {"server": "DEV", "web": "DEV-WEB"}


def device_id_for(owner_user_id: str, generation: int = 1, prefix: str = "DEV") -> str:
    """Deterministic credential id; each re-enrollment gets a new generation."""
    base = f"{prefix}-{owner_user_id}"
    return base if generation <= 1 else f"{base}-{generation}"


async def _device_record(device_id: str) -> Optional[dict]:
    if PERSISTENCE_BACKEND == "postgres":
        from .. import postgres
        return await postgres.find_device(device_id)
    return await prod_db.devices.find_one({"device_id": device_id}, {"_id": 0})


async def _register_device_key(device_id: str, user: dict, public_key: str) -> None:
    from ..constants import EventType
    if PERSISTENCE_BACKEND == "postgres":
        from .. import postgres
        await postgres.upsert_device(
            device_id=device_id, owner_user_id=user["user_id"], public_key=public_key,
            signing_mode="server_keystore", trust_level="provisional")
    else:
        await bus.emit_system(EventType.DEVICE_REGISTERED.value,
                              {"device_id": device_id, "public_key": public_key,
                               "owner_user_id": user["user_id"],
                               "device_type": "web_client",
                               "signing_mode": "server_keystore",
                               "trust_level": "provisional"})


async def active_signing_device(user: dict) -> Optional[str]:
    """Newest non-revoked server-held credential for the actor, if any."""
    for generation in range(1, MAX_DEVICE_GENERATION + 1):
        device_id = device_id_for(user["user_id"], generation)
        doc = await _device_record(device_id)
        if doc is None:
            return None
        if doc.get("revoked"):
            continue
        pub = edge_keystore.provision(device_id)
        if doc.get("public_key") != pub:
            await _register_device_key(device_id, user, pub)
        return device_id
    return None


async def enroll_device(user: dict, *, prefix: str = "DEV") -> tuple[str, int]:
    """Allocate the newest credential generation that is not revoked.

    Revocation is permanent for the credential it targets: enrolling again
    never reactivates a revoked id, it mints the next generation instead.
    """
    for generation in range(1, MAX_DEVICE_GENERATION + 1):
        device_id = device_id_for(user["user_id"], generation, prefix)
        doc = await _device_record(device_id)
        if doc is None or not doc.get("revoked"):
            return device_id, generation
    raise ApiError(409, "DEVICE_ENROLLMENT_EXHAUSTED",
                   "Credential generation limit reached; contact an administrator")


async def default_device(user: dict) -> str:
    """Resolve the actor's active signing device, provisioning generation 1 once."""
    first = device_id_for(user["user_id"])
    if await _device_record(first) is None:
        await _register_device_key(first, user, edge_keystore.provision(first))
        return first
    active = await active_signing_device(user)
    if active:
        return active
    raise ApiError(403, "DEVICE_REVOKED",
                   "Signing device credential revoked; enroll a new device credential")


async def emit_client_event(*, event_type: str, payload: dict, user: dict,
                            device_id: Optional[str] = None, priority: str = "normal",
                            event_id: Optional[str] = None,
                            correlation_id: Optional[str] = None,
                            causal_parent_ids: Optional[list[str]] = None,
                            simulation: bool = False) -> dict:
    """Create a signed, idempotent event on behalf of an authenticated actor."""
    device_id = device_id or await default_device(user)
    if not edge_keystore.get_private_key(device_id):
        raise ApiError(409, "DEVICE_NOT_PROVISIONED",
                       "Device has no server-side signing material; sign client-side instead")
    env = bus.build_envelope(event_type, payload, origin_device_id=device_id,
                             origin_actor_id=user["user_id"], priority=priority,
                             correlation_id=correlation_id or str(uuid.uuid4()),
                             causal_parent_ids=causal_parent_ids or [],
                             event_id=event_id or new_ulid())
    result = await bus.publish(env, simulation=simulation, trusted=False)
    if result["status"] == "rejected":
        raise ApiError(422, "EVENT_REJECTED", f"Event rejected: {result.get('reason')}",
                       [{"field": "event", "issue": str(result.get("reason"))}])
    return result


ENVELOPE_FIELDS = ("event_id", "event_type", "schema_version", "origin_device_id",
                   "origin_actor_id", "logical_timestamp", "wall_clock_timestamp",
                   "causal_parent_ids", "priority", "ttl_seconds", "correlation_id",
                   "signature", "payload")


async def sign_if_delegated(envelope: dict) -> dict:
    """Normalise an envelope coming back from an edge node and sign it if delegated.

    Edge nodes may have cached cloud-side annotations (received_at,
    signature_verified, ...). Those are stripped so the strict event contract
    still validates; the logical identity is untouched.
    """
    envelope = {k: v for k, v in envelope.items() if k in ENVELOPE_FIELDS}
    if envelope.get("signature"):
        return envelope
    device_id = envelope.get("origin_device_id")
    if PERSISTENCE_BACKEND == "postgres":
        from .. import postgres
        device = await postgres.find_device(device_id)
    else:
        device = await prod_db.devices.find_one({"device_id": device_id}, {"_id": 0})
    if device and not device.get("revoked") and \
            device.get("signing_mode") == "server_keystore":
        signature = edge_keystore.sign_envelope(device_id, envelope)
        if signature and device.get("public_key") and verify(device["public_key"], envelope, signature):
            envelope["signature"] = signature
        else:
            public_key = edge_keystore.provision(device_id)
            envelope["signature"] = edge_keystore.sign_envelope(device_id, envelope)
            if PERSISTENCE_BACKEND == "postgres":
                from .. import postgres
                await postgres.upsert_device(
                    device_id=device_id, owner_user_id=device.get("owner_user_id"),
                    public_key=public_key, signing_mode="server_keystore",
                    trust_level=device.get("trust_level", "provisional"))
    return envelope


async def publish_offline_envelope(envelope: dict, *, simulation: bool = False) -> dict:
    """Ingest an envelope created while the client was offline.

    The logical event identity (event_id, HLC, causal parents) is preserved
    exactly; no new event id is minted. If the device uses server-delegated
    signing (SIMULATED_SIGNER), the signature is applied here.
    """
    envelope = {k: v for k, v in envelope.items() if k in ENVELOPE_FIELDS}
    device_id = envelope.get("origin_device_id")
    if PERSISTENCE_BACKEND == "postgres":
        from .. import postgres
        device = await postgres.find_device(device_id)
    else:
        device = await prod_db.devices.find_one({"device_id": device_id}, {"_id": 0})
    if device and device.get("revoked"):
        raise ApiError(403, "DEVICE_REVOKED", "Signing device credential revoked")
    if not envelope.get("signature") and device and \
            device.get("signing_mode") == "server_keystore":
        envelope["signature"] = edge_keystore.sign_envelope(device_id, envelope)
    return await bus.publish(envelope, simulation=simulation)


# ---------------------------------------------------------------- privacy
def scope_request(doc: dict, user: dict) -> dict:
    """Backend-enforced data minimisation. Never rely on frontend filtering."""
    out = copy.deepcopy(doc)
    if not has_permission(user["role"], "pii:read"):
        out.pop("reporter_phone", None)
        out.pop("reporter_name", None)
        out["reporter_redacted"] = True
    if not has_permission(user["role"], "location:precise"):
        loc = out.get("location") or {}
        if loc.get("coordinates"):
            out["location"] = {"type": "Point",
                               "coordinates": [round(loc["coordinates"][0], 3),
                                               round(loc["coordinates"][1], 3)]}
            out["location_precision"] = "coarse_100m"
        out.pop("geo", None)
    else:
        out["location_precision"] = "precise"
    if user["role"] == "citizen" and out.get("reporter_user_id") != user["user_id"]:
        raise ApiError(404, "NOT_FOUND", "Resource not found")
    return out


def scope_responder(doc: dict, user: dict) -> dict:
    out = copy.deepcopy(doc)
    if not has_permission(user["role"], "location:precise"):
        loc = out.get("location") or {}
        if loc.get("coordinates"):
            out["location"] = {"type": "Point",
                               "coordinates": [round(loc["coordinates"][0], 2),
                                               round(loc["coordinates"][1], 2)]}
            out["location_precision"] = "coarse_1km"
    return out


def stale_flag(iso: str | None, threshold_seconds: int = 300) -> bool:
    from datetime import datetime, timezone
    if not iso:
        return True
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - t).total_seconds() > threshold_seconds
    except Exception:
        return True
