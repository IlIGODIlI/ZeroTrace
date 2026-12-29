import os

import pytest
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from zerotrace import vault
from zerotrace.cli import main


@pytest.fixture(autouse=True)
def small_chunks(monkeypatch):
    monkeypatch.setattr(vault, "CHUNK_SIZE", 64)


@pytest.fixture
def key():
    return vault.generate_key()


def make(path, data=b"hello"):
    path.write_bytes(data)
    return path


@pytest.mark.parametrize("size", [0, 1, 63, 64, 65, 128, 1000])
def test_round_trip(tmp_path, key, size):
    data = os.urandom(size)
    file = make(tmp_path / "f", data)
    vault.encrypt_file(file, key)
    assert vault.is_encrypted(file)
    if size >= 63:  # a single byte often appears in random-looking output by chance
        assert data not in file.read_bytes()
    vault.decrypt_file(file, key)
    assert file.read_bytes() == data
    assert list(tmp_path.iterdir()) == [file]


def test_same_content_encrypts_differently(tmp_path, key):
    a, b = make(tmp_path / "a"), make(tmp_path / "b")
    vault.encrypt_file(a, key)
    vault.encrypt_file(b, key)
    assert a.read_bytes() != b.read_bytes()


def swap_chunks(data):
    head, size = 12, 64 + 16
    first, second = data[head:head + size], data[head + size:head + 2 * size]
    return data[:head] + second + first + data[head + 2 * size:]


@pytest.mark.parametrize("damage", [
    lambda d: d[:20] + bytes([d[20] ^ 1]) + d[21:],   # one flipped bit
    lambda d: d[:-1],                                   # last byte missing
    lambda d: d[:12 + 80],                              # cut exactly between chunks
    lambda d: d + b"x",                                 # data added
    swap_chunks,
    lambda d: d[:5] + bytes(7) + d[12:],                # different nonce prefix
    lambda d: d[:8],                                    # header only
])
def test_any_damage_is_detected_and_the_file_is_left_alone(tmp_path, key, damage):
    file = make(tmp_path / "f", os.urandom(200))
    vault.encrypt_file(file, key)
    damaged = damage(file.read_bytes())
    file.write_bytes(damaged)
    with pytest.raises(vault.VaultError):
        vault.decrypt_file(file, key)
    assert file.read_bytes() == damaged
    assert list(tmp_path.iterdir()) == [file]


def test_wrong_key(tmp_path, key):
    file = make(tmp_path / "f")
    vault.encrypt_file(file, key)
    with pytest.raises(vault.VaultError, match="Wrong key"):
        vault.decrypt_file(file, vault.generate_key())


def test_encrypting_twice_is_refused(tmp_path, key):
    file = make(tmp_path / "f")
    vault.encrypt_file(file, key)
    with pytest.raises(vault.VaultError, match="Already"):
        vault.encrypt_file(file, key)


def test_failure_while_writing_leaves_the_original(tmp_path, key, monkeypatch):
    file = make(tmp_path / "f", b"precious")

    def full_disk(_descriptor):
        raise OSError("disk full")
    monkeypatch.setattr(vault.os, "fsync", full_disk)
    with pytest.raises(OSError):
        vault.encrypt_file(file, key)
    assert file.read_bytes() == b"precious"
    assert list(tmp_path.iterdir()) == [file]


def test_failure_while_replacing_keeps_the_encrypted_copy(tmp_path, key, monkeypatch):
    file = make(tmp_path / "f", b"precious")
    with monkeypatch.context() as patch:
        def locked(*_args):
            raise PermissionError("in use")
        patch.setattr(vault.os, "replace", locked)
        with pytest.raises(vault.VaultError, match="encrypted copy"):
            vault.encrypt_file(file, key)
    copy = next(p for p in tmp_path.iterdir() if p.name.startswith(".zt-"))
    vault.decrypt_file(copy, key)
    assert copy.read_bytes() == b"precious"


def test_reads_version_1_files(tmp_path, key):
    iv, padder = os.urandom(16), padding.PKCS7(128).padder()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    padded = padder.update(b"old file") + padder.finalize()
    file = make(tmp_path / "old", iv + encryptor.update(padded) + encryptor.finalize())
    vault.decrypt_file(file, key)
    assert file.read_bytes() == b"old file"


def test_overwrite_reuses_the_file_instead_of_truncating(tmp_path):
    file = make(tmp_path / "f", b"A" * 200)
    with open(file, "rb") as already_open:
        vault._overwrite(file)
        content = already_open.read()
    assert len(content) == 200 and b"AAAA" not in content


def test_shred_removes_only_the_target(tmp_path):
    target, other = make(tmp_path / "gone"), make(tmp_path / "stays")
    vault.shred_file(target)
    assert list(tmp_path.iterdir()) == [other]


def test_folder_round_trip_saves_a_usable_key(tmp_path, key):
    folder = tmp_path / "docs"
    (folder / "sub").mkdir(parents=True)
    make(folder / "a.txt", b"a")
    make(folder / "sub" / "b.txt", b"b")
    key_file = tmp_path / "docs.key"

    assert len(vault.encrypt_folder(folder, key, key_file).done) == 2
    assert len(vault.decrypt_folder(folder, vault.load_key(key_file)).done) == 2
    assert (folder / "sub" / "b.txt").read_bytes() == b"b"


def test_folder_is_untouched_if_the_key_cannot_be_saved(tmp_path, key):
    folder = tmp_path / "docs"
    folder.mkdir()
    file = make(folder / "a.txt")
    taken = make(tmp_path / "taken.key")
    for bad_location in (taken, folder / "inside.key"):
        with pytest.raises(vault.VaultError):
            vault.encrypt_folder(folder, key, bad_location)
    assert file.read_bytes() == b"hello"


def test_home_folder_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(vault.Path, "home", lambda: tmp_path)
    with pytest.raises(vault.VaultError, match="Refusing"):
        vault.list_files(tmp_path)


@pytest.mark.parametrize("text", ["", "not base64!", "c2hvcnQ="])
def test_bad_keys_are_rejected(text):
    with pytest.raises(vault.VaultError):
        vault.decode_key(text)


def test_command_line(tmp_path, monkeypatch):
    file, key_file = make(tmp_path / "f"), tmp_path / "f.key"
    assert main(["encrypt", str(file), "--key-file", str(key_file)]) == 0
    assert main(["decrypt", str(file), "--key-file", str(key_file)]) == 0
    assert file.read_bytes() == b"hello"
    monkeypatch.setattr("builtins.input", lambda _prompt: "no")
    assert main(["shred", str(file)]) == 1 and file.exists()
    assert main(["shred", str(file), "--yes"]) == 0 and not file.exists()
