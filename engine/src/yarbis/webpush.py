"""Notificaciones push a la PWA (Web Push: RFC 8030, cifrado RFC 8291, VAPID RFC 8292).

El motor firma y cifra cada aviso y lo entrega al servicio de push del navegador
(Apple, Google, Mozilla), que lo lleva al movil aunque la app este cerrada. El
contenido viaja cifrado de extremo a extremo: el servicio de push no puede leerlo.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import struct
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from yarbis.secrets import SecretStoreError

if TYPE_CHECKING:
    from yarbis.runtime import Runtime
    from yarbis.storage.store import NotificationInfo

log = logging.getLogger(__name__)

VAPID_SECRET = "webpush-vapid-key"  # noqa: S105 - nombre de la entrada en keyring
VAPID_SUBJECT = "https://github.com/ahiram1701/Yarbis"
MAX_SUBSCRIPTIONS = 20
RECORD_SIZE = 4096


class PushError(RuntimeError):
    pass


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public_bytes(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:length]


def encrypt(payload: bytes, p256dh: str, auth: str, *, salt: bytes | None = None) -> bytes:
    """Cuerpo `aes128gcm` de RFC 8291 para la suscripcion (p256dh, auth)."""
    ua_public = b64url_decode(p256dh)
    auth_secret = b64url_decode(auth)
    if len(ua_public) != 65 or len(auth_secret) < 16:
        raise PushError("Suscripcion con claves invalidas")
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    as_private = ec.generate_private_key(ec.SECP256R1())
    as_public = _public_bytes(as_private.public_key())
    shared = as_private.exchange(ec.ECDH(), ua_key)
    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack("!IB", RECORD_SIZE, len(as_public)) + as_public + ciphertext


@dataclass
class Vapid:
    private_key: ec.EllipticCurvePrivateKey

    @classmethod
    def generate(cls) -> Vapid:
        return cls(ec.generate_private_key(ec.SECP256R1()))

    @classmethod
    def from_secret(cls, text: str) -> Vapid:
        number = int.from_bytes(b64url_decode(text), "big")
        return cls(ec.derive_private_key(number, ec.SECP256R1()))

    def to_secret(self) -> str:
        return b64url(self.private_key.private_numbers().private_value.to_bytes(32, "big"))

    @property
    def public_key(self) -> str:
        """Clave publica (applicationServerKey) que el navegador usa al suscribirse."""
        return b64url(_public_bytes(self.private_key.public_key()))

    def authorization(self, endpoint: str, now: float | None = None) -> str:
        url = urlparse(endpoint)
        claims = {
            "aud": f"{url.scheme}://{url.netloc}",
            "exp": int((now or time.time()) + 12 * 3600),
            "sub": VAPID_SUBJECT,
        }
        header = b64url(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
        body = b64url(json.dumps(claims, separators=(",", ":")).encode())
        signing_input = f"{header}.{body}".encode()
        der = self.private_key.sign(signing_input, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        signature = b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
        return f"vapid t={header}.{body}.{signature}, k={self.public_key}"


class PushService:
    """Claves VAPID, suscripciones de los moviles y entrega de avisos."""

    def __init__(self, runtime: Runtime, path: Path, client: httpx.AsyncClient | None = None) -> None:
        self.runtime = runtime
        self.path = path
        self._client = client
        self._vapid: Vapid | None = None

    # ------------------------------------------------------------- claves

    def vapid(self) -> Vapid:
        if self._vapid is None:
            stored = self.runtime.optional_secret(VAPID_SECRET)
            vapid = Vapid.from_secret(stored) if stored else Vapid.generate()
            if not stored:
                try:
                    self.runtime.secrets.set(VAPID_SECRET, vapid.to_secret())
                except SecretStoreError as exc:
                    # Sin keyring las suscripciones valen hasta reiniciar.
                    log.warning("Clave de avisos push solo en memoria: %s", exc)
            self._vapid = vapid
        return self._vapid

    # ------------------------------------------------------ suscripciones

    def subscriptions(self) -> list[dict[str, str]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [s for s in data if isinstance(s, dict)] if isinstance(data, list) else []

    def _save(self, subs: list[dict[str, str]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(subs, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def subscribe(self, endpoint: str, p256dh: str, auth: str) -> None:
        if urlparse(endpoint).scheme != "https":
            raise PushError("El servicio de push debe usar https")
        encrypt(b"", p256dh, auth)  # valida las claves
        subs = [s for s in self.subscriptions() if s.get("endpoint") != endpoint]
        subs.append({"endpoint": endpoint, "p256dh": p256dh, "auth": auth})
        self._save(subs[-MAX_SUBSCRIPTIONS:])

    def unsubscribe(self, endpoint: str) -> None:
        subs = self.subscriptions()
        kept = [s for s in subs if s.get("endpoint") != endpoint]
        if len(kept) != len(subs):
            self._save(kept)

    def clear(self) -> None:
        """Al renovar o revocar el acceso movil: esos moviles dejan de recibir avisos."""
        if self.path.exists():
            self._save([])

    # ------------------------------------------------------------ entrega

    async def send(self, sub: dict[str, str], message: dict[str, Any], *, urgent: bool = False) -> bool:
        """Entrega un aviso. False si la suscripcion ya no existe (se borra)."""
        body = encrypt(json.dumps(message).encode(), sub["p256dh"], sub["auth"])
        headers = {
            "Authorization": self.vapid().authorization(sub["endpoint"]),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(24 * 3600),
            "Urgency": "high" if urgent else "normal",
        }
        client = self._client or httpx.AsyncClient(timeout=15)
        try:
            response = await client.post(sub["endpoint"], content=body, headers=headers)
        finally:
            if self._client is None:
                await client.aclose()
        if response.status_code in (404, 410):
            self.unsubscribe(sub["endpoint"])
            return False
        if response.status_code >= 400:
            raise PushError(f"Servicio de push respondio {response.status_code}: {response.text[:200]}")
        return True

    async def deliver(self, info: NotificationInfo, quiet: bool) -> None:
        """Sink del Notifier: manda el aviso a todos los moviles suscritos."""
        subs = self.subscriptions()
        if not subs:
            return
        message = {
            "title": info.title,
            "body": info.body[:400],
            "tag": f"yarbis-{info.id}",
            "conversation_id": info.conversation_id,
            "kind": info.kind,
            "silent": quiet,
        }
        urgent = info.kind == "approval"
        results = await asyncio.gather(
            *(self.send(s, message, urgent=urgent) for s in subs), return_exceptions=True
        )
        for result in results:
            if isinstance(result, Exception):
                log.warning("No se pudo enviar un aviso push: %s", result)
