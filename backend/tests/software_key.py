"""A security key made of software. It answers like a YubiKey that somebody touches."""

import hashlib
import json
import os
from typing import Any

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.hashes import SHA256
from fido2.cose import ES256
from fido2.utils import websafe_encode
from fido2.webauthn import AttestationObject, AttestedCredentialData, AuthenticatorData

ORIGIN = "https://testserver"

FLAG = AuthenticatorData.FLAG


class SoftwareKey:
    def __init__(self) -> None:
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.id = os.urandom(32)
        self.uses = 0

    def register(self, options: dict[str, Any], *, origin: str = ORIGIN) -> dict[str, Any]:
        """What `navigator.credentials.create` gives, as `toJSON()` writes it."""
        public = ES256.from_cryptography_key(self.private.public_key())
        own = AttestedCredentialData.create(bytes(16), self.id, public)
        host = options["rp"]["id"]
        about = AuthenticatorData.create(_hash(host), FLAG.UP | FLAG.AT, self.uses, own)
        return self._answer(
            clientDataJSON=_client_data("webauthn.create", options, origin),
            attestationObject=AttestationObject.create("none", about, {}),
        )

    def sign_in(self, options: dict[str, Any], *, origin: str = ORIGIN) -> dict[str, Any]:
        """What `navigator.credentials.get` gives, as `toJSON()` writes it."""
        self.uses += 1
        client = _client_data("webauthn.get", options, origin)
        about = AuthenticatorData.create(_hash(options["rpId"]), FLAG.UP, self.uses)
        signature = self.private.sign(about + _hash(client), ec.ECDSA(SHA256()))
        return self._answer(clientDataJSON=client, authenticatorData=about, signature=signature)

    def _answer(self, **parts: bytes) -> dict[str, Any]:
        name = websafe_encode(self.id)
        return {
            "id": name,
            "rawId": name,
            "type": "public-key",
            "authenticatorAttachment": "cross-platform",
            "clientExtensionResults": {},
            "response": {key: websafe_encode(part) for key, part in parts.items()},
        }


def _hash(content: str | bytes) -> bytes:
    return hashlib.sha256(content.encode() if isinstance(content, str) else content).digest()


def _client_data(kind: str, options: dict[str, Any], origin: str) -> bytes:
    data = {"type": kind, "challenge": options["challenge"], "origin": origin, "crossOrigin": False}
    return json.dumps(data).encode()
