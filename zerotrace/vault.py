"""Encryption, decryption and shredding. No user interface code lives here.

File format (version 2)
-----------------------
    magic "ZTRC" | version (1 byte) | nonce prefix (7 bytes) | chunks...

Each chunk is up to 1 MiB of plaintext sealed with AES-256-GCM. Its nonce is
    prefix (7) | chunk number (4) | last-chunk flag (1)
so chunks can't be reordered, removed, or cut off the end without detection.
"""

from __future__ import annotations

import base64
import binascii
import os
import secrets
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Callable, Iterator, List, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"ZTRC\x02"
PREFIX_SIZE = 7
KEY_SIZE = 32
TAG_SIZE = 16
CHUNK_SIZE = 1024 * 1024
MAX_CHUNKS = 2**32


class VaultError(Exception):
    """An expected failure with a message that is safe to show to the user."""


@dataclass
class FolderResult:
    done: List[Path] = field(default_factory=list)
    skipped: List[Path] = field(default_factory=list)
    failed: List[Tuple[Path, str]] = field(default_factory=list)


# -- keys ----------------------------------------------------------------------

def generate_key() -> bytes:
    return secrets.token_bytes(KEY_SIZE)


def encode_key(key: bytes) -> str:
    return base64.b64encode(key).decode("ascii")


def decode_key(text: str) -> bytes:
    try:
        key = base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise VaultError("That isn't a valid key.") from exc
    if len(key) != KEY_SIZE:
        raise VaultError("That key has the wrong length.")
    return key


def save_key(key: bytes, path: Path) -> None:
    """Write a key to a new file. An existing file is never overwritten."""
    try:
        with open(path, "x", encoding="ascii") as file:
            file.write(encode_key(key) + "\n")
            file.flush()
            os.fsync(file.fileno())
    except FileExistsError as exc:
        raise VaultError(f"{path} already exists. Choose another name so no key is lost.") from exc
    if load_key(path) != key:
        raise VaultError("The key could not be read back after saving.")


def load_key(path: Path) -> bytes:
    return decode_key(Path(path).read_text(encoding="ascii"))


# -- single files --------------------------------------------------------------

def is_encrypted(path: Path) -> bool:
    with open(path, "rb") as file:
        return file.read(len(MAGIC)) == MAGIC


def _nonce(prefix: bytes, index: int, last: bool) -> bytes:
    if index >= MAX_CHUNKS:
        raise VaultError("The file is too large.")
    return prefix + index.to_bytes(4, "big") + bytes([last])


def _chunks(file: BinaryIO, size: int) -> Iterator[Tuple[bytes, bool]]:
    """Yield (chunk, is_last). An empty file still yields one empty last chunk."""
    current = file.read(size)
    while True:
        following = file.read(size)
        yield current, not following
        if not following:
            return
        current = following


def _write_beside(path: Path, write: Callable[[BinaryIO], None]) -> Path:
    """Write a temporary file next to ``path`` and flush it to disk."""
    descriptor, name = tempfile.mkstemp(prefix=".zt-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as output:
            write(output)
            output.flush()
            os.fsync(output.fileno())
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return temporary


def _check_target(path: Path) -> None:
    if path.is_symlink():
        raise VaultError("Links aren't followed. Select the real file.")
    if not path.is_file():
        raise VaultError("File not found.")


def encrypt_file(path: Path, key: bytes) -> None:
    """Replace a file with its encrypted version.

    The original stays intact until the encrypted copy is safely on disk, so a
    crash at any point leaves at least one complete copy.
    """
    path = Path(path)
    _check_target(path)
    if is_encrypted(path):
        raise VaultError("Already encrypted.")
    cipher, prefix = AESGCM(key), secrets.token_bytes(PREFIX_SIZE)

    def write(output: BinaryIO) -> None:
        output.write(MAGIC + prefix)
        with open(path, "rb") as source:
            for index, (chunk, last) in enumerate(_chunks(source, CHUNK_SIZE)):
                output.write(cipher.encrypt(_nonce(prefix, index, last), chunk, MAGIC))

    temporary = _write_beside(path, write)
    try:
        _overwrite(path)
        os.replace(temporary, path)
    except OSError as exc:
        # The original may be partly overwritten, so the encrypted copy must survive
        raise VaultError(f"Could not replace the file. Its encrypted copy is at {temporary}") from exc


def decrypt_file(path: Path, key: bytes) -> None:
    """Restore a file. A wrong key or any tampering leaves it untouched."""
    path = Path(path)
    _check_target(path)
    if not is_encrypted(path):
        _decrypt_legacy(path, key)
        return
    cipher = AESGCM(key)

    def write(output: BinaryIO) -> None:
        with open(path, "rb") as source:
            source.seek(len(MAGIC))
            prefix = source.read(PREFIX_SIZE)
            for index, (chunk, last) in enumerate(_chunks(source, CHUNK_SIZE + TAG_SIZE)):
                output.write(cipher.decrypt(_nonce(prefix, index, last), chunk, MAGIC))

    try:
        temporary = _write_beside(path, write)
    except (InvalidTag, ValueError) as exc:
        raise VaultError("Wrong key, or the file has been changed or cut short.") from exc
    os.replace(temporary, path)


def _decrypt_legacy(path: Path, key: bytes) -> None:
    """Read files made by version 1 (AES-CBC, which can't detect tampering)."""
    data = path.read_bytes()
    if len(data) < 32 or len(data) % 16:
        raise VaultError("This file wasn't encrypted by ZeroTrace.")
    decryptor = Cipher(algorithms.AES(key), modes.CBC(data[:16])).decryptor()
    unpadder = padding.PKCS7(128).unpadder()
    try:
        padded = decryptor.update(data[16:]) + decryptor.finalize()
        plaintext = unpadder.update(padded) + unpadder.finalize()
    except ValueError as exc:
        raise VaultError("Wrong key, or this file wasn't encrypted by ZeroTrace.") from exc
    os.replace(_write_beside(path, lambda output: output.write(plaintext)), path)


# -- shredding -------------------------------------------------------------------

def _overwrite(path: Path) -> None:
    """Overwrite a file's current bytes in place, without truncating it first."""
    remaining = path.stat().st_size
    with open(path, "r+b") as file:
        while remaining:
            block = secrets.token_bytes(min(CHUNK_SIZE, remaining))
            file.write(block)
            remaining -= len(block)
        file.flush()
        os.fsync(file.fileno())


def shred_file(path: Path) -> None:
    """Overwrite, rename and delete a file.

    This is best effort. SSDs, snapshots, cloud sync, backups and journaling
    filesystems can keep older copies that no program at this level can reach.
    """
    path = Path(path)
    _check_target(path)
    _overwrite(path)
    anonymous = path.with_name(secrets.token_hex(8))
    os.replace(path, anonymous)
    anonymous.unlink()


# -- folders ---------------------------------------------------------------------

def list_files(folder: Path) -> List[Path]:
    folder = Path(folder)
    if not folder.is_dir():
        raise VaultError("Folder not found.")
    if folder.resolve() in (Path(folder.anchor).resolve(), Path.home().resolve()):
        raise VaultError("Refusing to process a whole drive or your home folder.")
    return sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink())


def process_folder(folder: Path, action: Callable[[Path], None],
                   skip: Callable[[Path], bool] = lambda path: False,
                   progress: Callable[[Path], None] = lambda path: None) -> FolderResult:
    """Run an action on every file. One failure doesn't stop the rest."""
    result = FolderResult()
    for path in list_files(folder):
        progress(path)
        try:
            if skip(path):
                result.skipped.append(path)
                continue
            action(path)
            result.done.append(path)
        except (VaultError, OSError) as exc:
            result.failed.append((path, str(exc)))
    return result


def encrypt_folder(folder: Path, key: bytes, key_file: Path, **options) -> FolderResult:
    """Encrypt every file with one key. The key is saved *before* anything changes."""
    folder, key_file = Path(folder), Path(key_file)
    if key_file.resolve().is_relative_to(folder.resolve()):
        raise VaultError("Save the key outside the folder you're encrypting.")
    list_files(folder)
    save_key(key, key_file)
    return process_folder(folder, lambda path: encrypt_file(path, key), skip=is_encrypted, **options)


def decrypt_folder(folder: Path, key: bytes, **options) -> FolderResult:
    return process_folder(folder, lambda path: decrypt_file(path, key),
                          skip=lambda path: not is_encrypted(path), **options)
