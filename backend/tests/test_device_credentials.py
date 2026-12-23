"""Signing-device credential lifecycle tests (live API).

Covers the enrollment model: a credential id is deterministic per generation
(DEV-<owner>[-<n>]); revocation is permanent for the credential it targets;
re-enrolling allocates the next generation instead of reactivating a revoked id
or leaving the actor locked out.
"""
import os
import random

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
API = f"{BASE_URL}/api/v1"

ADMIN = ("baigmuzammil62@gmail.com", "CrosAdmin!2026")
RESPONDER = ("resp.torres@cros.gov", "CrosDemo!2026")


def _login(email, password):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": password}, timeout=30)
    assert r.status_code == 200, f"login {email}: {r.status_code} {r.text[:200]}"
    return r.json()["access_token"]


def _H(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _ulid():
    alpha = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
    return "".join(random.choice(alpha) for _ in range(26))


@pytest.fixture(scope="module")
def tokens():
    return {"admin": _login(*ADMIN), "responder": _login(*RESPONDER)}


def _status(token):
    r = requests.get(f"{API}/auth/credential-status", headers=_H(token), timeout=20)
    assert r.status_code == 200, r.text[:200]
    return r.json()


def test_credential_status_lists_devices_and_active_credential(tokens):
    data = _status(tokens["responder"])
    assert data["active_device_id"], data
    active = next(d for d in data["devices"] if d["device_id"] == data["active_device_id"])
    assert active["revoked"] is False


def test_revoked_credential_blocks_events_until_reenrolled(tokens):
    responder = tokens["responder"]
    before = _status(responder)
    device_id = before["active_device_id"]
    assert device_id and device_id.startswith("DEV-")

    revoke = requests.post(f"{API}/devices/{device_id}/revoke", headers=_H(tokens["admin"]),
                           json={"reason": "credential lifecycle test"}, timeout=20)
    assert revoke.status_code in (200, 201), revoke.text[:300]

    # The revoked credential can no longer emit events.
    blocked = requests.post(f"{API}/requests", headers=_H(responder), json={
        "category": "rescue",
        "description": f"Revoked credential should not submit {_ulid()}",
        "location": {"type": "Point", "coordinates": [90.40, 23.78]},
    }, timeout=30)
    assert blocked.status_code in (401, 403), blocked.text[:300]
    assert "DEVICE_REVOKED" in blocked.text

    after = _status(responder)
    assert after["active_device_id"] is None, after["active_device_id"]
    revoked_row = next(d for d in after["devices"] if d["device_id"] == device_id)
    assert revoked_row["revoked"] is True

    # Explicit re-enrollment mints a new generation; the old one stays revoked.
    enrolled = requests.post(f"{API}/auth/device/register", headers=_H(responder),
                             json={"device_type": "field_client", "label": "lifecycle test"},
                             timeout=20)
    assert enrolled.status_code == 200, enrolled.text[:300]
    new_id = enrolled.json()["device_id"]
    assert new_id != device_id and new_id.startswith(f"DEV-")
    assert enrolled.json()["credential_generation"] >= 2

    old = requests.get(f"{API}/devices/{device_id}", headers=_H(tokens["admin"]), timeout=20)
    assert old.status_code == 200 and old.json()["revoked"] is True, old.text[:300]

    created = requests.post(f"{API}/requests", headers=_H(responder), json={
        "category": "rescue",
        "description": f"Re-enrolled credential submits {_ulid()}",
        "location": {"type": "Point", "coordinates": [90.40, 23.78]},
    }, timeout=60)
    assert created.status_code == 201, created.text[:300]

    # Re-registering while active is idempotent and does not mint a generation.
    again = requests.post(f"{API}/auth/device/register", headers=_H(responder),
                          json={"device_type": "field_client", "label": "lifecycle test"},
                          timeout=20)
    assert again.status_code == 200 and again.json()["device_id"] == new_id, again.text[:300]


def test_admin_device_list_resolves_literal_credential_ids(tokens):
    r = requests.get(f"{API}/devices", headers=_H(tokens["admin"]), timeout=30)
    assert r.status_code == 200, r.text[:300]
    ids = [d["device_id"] for d in r.json()["items"]]
    assert len(ids) == len(set(ids)), "device ids must be unique per credential"
    assert "GW-EAST-03" in ids
