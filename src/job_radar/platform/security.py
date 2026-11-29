import hashlib
import json
import os
import secrets
import stat
import tempfile
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from cryptography.fernet import Fernet, InvalidToken

PASSWORDS = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
DUMMY_HASH = PASSWORDS.hash(secrets.token_urlsafe(24))
SECRET_KINDS = {"openrouter", "telegram", "freehire"}
APP_SECRET_KINDS = {"shared_telegram_bot"}
APP_SECRET_OWNER = "__app__"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password: str) -> str:
    if not 12 <= len(password) <= 256:
        raise ValueError("Use a password of 12–256 characters")
    return PASSWORDS.hash(password)


def password_matches(encoded: str, password: str) -> bool:
    if len(password) > 256:
        return False
    try:
        return PASSWORDS.verify(encoded, password)
    except VerificationError:
        return False


class Vault:
    """Authenticated encryption with tenant/purpose binding and a persistent local key."""

    def __init__(self, key_file: str | Path):
        path = Path(key_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
        try:
            fd = os.open(path, flags)
        except FileNotFoundError:
            # Publish only a fully durable key. link() elects one creator
            # without ever replacing another process's key or a symlink.
            temporary_fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', dir=path.parent)
            try:
                with os.fdopen(temporary_fd, 'wb') as stream:
                    stream.write(Fernet.generate_key())
                    stream.flush()
                    os.fsync(stream.fileno())
                try:
                    os.link(temporary, path)
                except FileExistsError:
                    pass
                directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            finally:
                os.unlink(temporary)
            fd = os.open(path, flags)
        with os.fdopen(fd, "rb") as stream:
            if stat.S_IMODE(os.fstat(stream.fileno()).st_mode) & 0o077:
                raise ValueError("Master key permissions must be 0600")
            self.fernet = Fernet(stream.read().strip())

    def encrypt(self, user_id: str, kind: str, value: str) -> str:
        if user_id == APP_SECRET_OWNER or kind not in SECRET_KINDS or not 1 <= len(value) <= 4000:
            raise ValueError("Invalid credential")
        return self.fernet.encrypt(json.dumps([user_id, kind, value]).encode()).decode()

    def decrypt(self, user_id: str, kind: str, encrypted: str) -> str:
        try:
            owner, purpose, value = json.loads(self.fernet.decrypt(encrypted.encode()))
            if owner != user_id or owner == APP_SECRET_OWNER or purpose != kind:
                raise ValueError
            return value
        except (InvalidToken, ValueError, TypeError):
            raise ValueError("Credential could not be unlocked") from None

    def encrypt_app(self, kind: str, value: str) -> str:
        if kind not in APP_SECRET_KINDS or not 1 <= len(value) <= 4000:
            raise ValueError("Invalid credential")
        return self.fernet.encrypt(json.dumps([APP_SECRET_OWNER, kind, value]).encode()).decode()

    def decrypt_app(self, kind: str, encrypted: str) -> str:
        try:
            owner, purpose, value = json.loads(self.fernet.decrypt(encrypted.encode()))
            if owner != APP_SECRET_OWNER or purpose != kind:
                raise ValueError
            return value
        except (InvalidToken, ValueError, TypeError):
            raise ValueError("Credential could not be unlocked") from None
