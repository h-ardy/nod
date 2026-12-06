"""Signing the event log. Every line's hash is signed, so a line can't be changed, removed or made up
without a key that can sign.

A Signer has a public key, a fingerprint and sign(). Today the only one is SoftwareSigner: an Ed25519
key kept in ~/.nod/keys, made the first time something is logged. Later the secure chip in the key
will implement the same interface, and its private key will never leave the chip. With a software
key, anyone who can read your files can also sign, so the signatures show that a line came from this
computer's log key and wasn't changed after, not that nobody on the computer could have forged one.

Files in ~/.nod/keys (folder 700):
  log_ed25519       the private key (PKCS#8 PEM, mode 600). Never printed, logged or sent anywhere.
                    Nod refuses to use it if other users can read it.
  log_ed25519.pub   the public key: "nod-log-ed25519 <base64 of the 32 bytes>"
  *.pub             every .pub file here is trusted when verifying, so an old key's lines still verify
                    after the key is replaced: keep its .pub under another name.

What is signed: the bytes b"nod-log-v1\\n" followed by the line's hash (64 hex characters). The
signature is stored in the line as base64 ("sig"), with the fingerprint of the key that made it
("signer": "SHA256:" and the unpadded base64 of the SHA-256 of the 32 public key bytes, like ssh).
"""
import base64
import hashlib
import os
from abc import ABC, abstractmethod
from pathlib import Path

from . import config

CONTEXT = b"nod-log-v1\n"
PRIVATE_NAME = "log_ed25519"
PUBLIC_NAME = "log_ed25519.pub"
PUB_TAG = "nod-log-ed25519"


class SignerError(Exception):
    """Signing isn't possible. The message never contains key material."""


def keys_dir() -> Path:
    return config.HOME / "keys"


def fingerprint(public_raw: bytes) -> str:
    return "SHA256:" + base64.b64encode(hashlib.sha256(public_raw).digest()).decode().rstrip("=")


def message(line_hash: str) -> bytes:
    return CONTEXT + line_hash.encode("ascii")


class Signer(ABC):
    @abstractmethod
    def public_key(self) -> bytes:
        """The raw 32-byte Ed25519 public key."""

    @abstractmethod
    def sign(self, data: bytes) -> bytes:
        """A 64-byte Ed25519 signature of data."""

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.public_key())

    def sign_hash(self, line_hash: str) -> str:
        return base64.b64encode(self.sign(message(line_hash))).decode()

    def __repr__(self):                       # never the key itself
        return f"<{type(self).__name__} {self.fingerprint}>"


def _ed25519():
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519
    except ImportError:
        raise SignerError("signing needs the cryptography package (pip install cryptography)") from None
    return ed25519, serialization


def _public_line(raw: bytes) -> str:
    return f"{PUB_TAG} {base64.b64encode(raw).decode()}\n"


class SoftwareSigner(Signer):
    """Ed25519 key in a file. Made on first use; refused if other users could read it."""

    def __init__(self, folder=None):
        self._dir = Path(folder) if folder else keys_dir()
        self._key = self._load_or_create()
        self._pub = self._key.public_key().public_bytes(*_raw_public())
        pub_path = self._dir / PUBLIC_NAME
        if not pub_path.exists():
            _write_new(pub_path, _public_line(self._pub).encode(), 0o644)

    @property
    def path(self):
        return self._dir / PRIVATE_NAME

    def _load_or_create(self):
        ed25519, serialization = _ed25519()
        self._dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.path
        if not path.exists():
            key = ed25519.Ed25519PrivateKey.generate()
            pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption())
            if _write_new(path, pem, 0o600):
                _write_new(self._dir / PUBLIC_NAME, _public_line(key.public_key().public_bytes(*_raw_public())).encode(), 0o644)
                return key
            # another process made it first: use theirs
        mode = path.stat().st_mode & 0o777
        if mode & 0o077:
            raise SignerError(f"{path} can be read by other users (mode {mode:o}), so Nod won't sign with it. "
                              f"If nobody else could have copied it: chmod 600 {path}")
        try:
            key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        except (ValueError, TypeError):
            raise SignerError(f"{path} isn't an Ed25519 private key Nod can read") from None
        if not isinstance(key, ed25519.Ed25519PrivateKey):
            raise SignerError(f"{path} isn't an Ed25519 key")
        return key

    def public_key(self):
        return self._pub

    def sign(self, data):
        return self._key.sign(data)


def _raw_public():
    _, serialization = _ed25519()
    return serialization.Encoding.Raw, serialization.PublicFormat.Raw


def _write_new(path: Path, data: bytes, mode: int) -> bool:
    """Write a file that doesn't exist yet, all at once, with mode. False if it already exists."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)                   # in case the umask took bits away
        try:
            os.link(tmp, path)               # atomic, and fails if someone else got there first
            return True
        except FileExistsError:
            return False
    finally:
        os.unlink(tmp)


_default = None


def default_signer() -> Signer:
    """The signer for this computer's log (made on first use). Raises SignerError."""
    global _default
    if _default is None or getattr(_default, "_dir", None) != keys_dir():
        _default = SoftwareSigner()
    return _default


# ------------------------------------------------------------------ verifying
def trusted_keys(folder=None) -> dict:
    """{fingerprint: raw public key} for every *.pub in ~/.nod/keys."""
    out = {}
    d = Path(folder) if folder else keys_dir()
    for p in sorted(d.glob("*.pub")) if d.exists() else []:
        parts = p.read_text().split()
        if len(parts) >= 2 and parts[0] == PUB_TAG:
            try:
                raw = base64.b64decode(parts[1], validate=True)
            except ValueError:
                continue
            if len(raw) == 32:
                out[fingerprint(raw)] = raw
    return out


def current_fingerprint(folder=None):
    """Fingerprint of this computer's log key, from its .pub file, or None. Never makes a key."""
    d = Path(folder) if folder else keys_dir()
    try:
        parts = (d / PUBLIC_NAME).read_text().split()
        return fingerprint(base64.b64decode(parts[1], validate=True))
    except (OSError, IndexError, ValueError):
        return None


def verify_hash(public_raw: bytes, line_hash: str, sig_b64: str) -> bool:
    ed25519, _ = _ed25519()
    from cryptography.exceptions import InvalidSignature
    try:
        sig = base64.b64decode(sig_b64, validate=True)
        ed25519.Ed25519PublicKey.from_public_bytes(public_raw).verify(sig, message(line_hash))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False
