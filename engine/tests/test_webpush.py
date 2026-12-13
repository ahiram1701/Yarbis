from __future__ import annotations

import base64
import json
import struct
from pathlib import Path

import httpx
import pytest
import respx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from yarbis.api.app import create_app
from yarbis.webpush import Vapid, _hkdf, b64url, b64url_decode, encrypt

ENDPOINT = "https://web.push.apple.com/QGuQyavXutnMH5CdVIhZ"


class Browser:
    """Lado del navegador: claves de la suscripcion y descifrado (RFC 8291)."""

    def __init__(self) -> None:
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"0123456789abcdef"
        self.public = self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )

    @property
    def subscription(self) -> dict:
        return {"endpoint": ENDPOINT, "keys": {"p256dh": b64url(self.public), "auth": b64url(self.auth)}}

    def decrypt(self, body: bytes) -> dict:
        salt, (record_size, idlen) = body[:16], struct.unpack("!IB", body[16:21])
        assert record_size == 4096 and idlen == 65
        as_public, ciphertext = body[21:86], body[86:]
        sender = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public)
        shared = self.key.exchange(ec.ECDH(), sender)
        ikm = _hkdf(self.auth, shared, b"WebPush: info\x00" + self.public + as_public, 32)
        cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
        nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
        plain = AESGCM(cek).decrypt(nonce, ciphertext, None)
        assert plain.endswith(b"\x02")
        return json.loads(plain[:-1])


def test_payload_is_encrypted_for_the_browser():
    browser = Browser()
    keys = browser.subscription["keys"]
    body = encrypt(json.dumps({"title": "Hola"}).encode(), keys["p256dh"], keys["auth"])
    assert b"Hola" not in body
    assert browser.decrypt(body) == {"title": "Hola"}


def test_vapid_jwt_is_signed_and_persists():
    vapid = Vapid.generate()
    assert Vapid.from_secret(vapid.to_secret()).public_key == vapid.public_key
    header = vapid.authorization(ENDPOINT, now=1000)
    token, key = header.removeprefix("vapid t=").split(", k=")
    head, claims, signature = token.split(".")
    assert json.loads(b64url_decode(claims)) == {
        "aud": "https://web.push.apple.com",
        "exp": 1000 + 12 * 3600,
        "sub": "https://github.com/ahiram1701/Yarbis",
    }
    raw = b64url_decode(signature)
    der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64url_decode(key))
    public.verify(der, f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))  # no lanza


@pytest.fixture
def ui(tmp_path: Path) -> Path:
    path = tmp_path / "ui"
    path.mkdir()
    (path / "index.html").write_text("<html></html>", encoding="utf-8")
    return path


@respx.mock
async def test_phone_subscribes_and_gets_notifications(make_runtime, ui: Path):
    runtime = await make_runtime()
    app = create_app(runtime, token="local", ui_dir=ui)
    browser = Browser()
    local = {"Authorization": "Bearer local"}
    route = respx.post(ENDPOINT).mock(return_value=httpx.Response(201))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:1"
    ) as client:
        key = (await client.get("/api/push", headers=local)).json()["public_key"]
        assert len(base64.urlsafe_b64decode(key + "=")) == 65
        # La misma clave tras reiniciar (esta en el almacen de secretos).
        assert runtime.push.vapid().public_key == key
        assert (
            await client.post("/api/push/subscriptions", json=browser.subscription, headers=local)
        ).status_code == 204
        bad = {**browser.subscription, "endpoint": "http://evil.example/x"}
        assert (await client.post("/api/push/subscriptions", json=bad, headers=local)).status_code == 422

        assert (
            await client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=local)
        ).status_code == 204
        request = route.calls.last.request
        assert request.headers["Content-Encoding"] == "aes128gcm"
        assert request.headers["Authorization"].endswith(f"k={key}")
        assert browser.decrypt(request.content)["body"] == "Los avisos funcionan en este dispositivo."

        # Los avisos del modo proactivo llegan al movil (con el silencio aplicado).
        await runtime.notifier.notify(
            "approval", "Aprobar en «Limpieza»", "borrar 3 archivos", conversation_id="c1"
        )
        sent = route.calls.last.request
        assert sent.headers["Urgency"] == "high"
        message = browser.decrypt(sent.content)
        assert message["title"] == "Aprobar en «Limpieza»" and message["conversation_id"] == "c1"
        assert message["silent"] is False

        # Suscripcion caducada (410): se olvida.
        route.mock(return_value=httpx.Response(410))
        await runtime.notifier.notify("task", "Hecho", "ok")
        assert runtime.push.subscriptions() == []


async def test_revoking_mobile_access_stops_notifications(make_runtime):
    runtime = await make_runtime()
    browser = Browser()
    runtime.set_remote_token("token-1")
    keys = browser.subscription["keys"]
    runtime.push.subscribe(ENDPOINT, keys["p256dh"], keys["auth"])
    runtime.set_remote_token("token-1")  # sin cambios: se conserva
    assert len(runtime.push.subscriptions()) == 1
    runtime.set_remote_token(None)
    assert runtime.push.subscriptions() == []
