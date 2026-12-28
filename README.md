# ZeroTrace

**Encrypt files so that only your key opens them, or shred files you never want back.**

![ZeroTrace window](assets/window.png)

## Use it

```bash
git clone https://github.com/IlIGODIlI/ZeroTrace.git
cd ZeroTrace
pip install -e .

zerotrace gui
```

Or from the command line:

```bash
zerotrace encrypt notes.txt --key-file notes.key
zerotrace decrypt notes.txt --key-file notes.key
zerotrace encrypt my-folder --key-file my-folder.key
zerotrace shred old.txt
```

**Lose the key and the files are gone.** There is no recovery. Key files aren't password-protected, so keep them somewhere other than next to the encrypted files.

## What it guarantees, and what it doesn't

| | |
|---|---|
| Contents are unreadable without the key | Yes, AES-256-GCM with a random key |
| Changes, truncation or reordering are detected | Yes, and the file is left untouched |
| A crash while encrypting never loses data | Designed for it: the encrypted copy is flushed to disk before the original is overwritten |
| File names and sizes are hidden | **No** |
| Shredding removes every copy | **No** |

**About shredding.** ZeroTrace overwrites a file in place, flushes it, renames it, then deletes it. On an ordinary hard disk that usually works. On SSDs the drive may write the new data elsewhere and keep the old cells. Backups, cloud sync, snapshots and filesystem journals can also hold copies. For real protection, turn on full-disk encryption (BitLocker, FileVault, LUKS) *before* storing sensitive data.

This project hasn't had an independent security review.

## How it works

- Files are processed in 1 MiB chunks, so large files don't fill memory.
- Each chunk's nonce contains its position and a "last chunk" flag. That is why moved, missing or cut chunks fail to decrypt.
- For folders, one key is generated and **saved before any file changes**.
- Your home folder and whole drives are refused.

```
"ZTRC" 0x02 | nonce prefix (7 bytes) | sealed chunk | sealed chunk | ...
```

The logic is in `zerotrace/vault.py`. `cli.py` and `gui.py` only call it.

## Changes from version 1

Version 1 used AES-CBC, which can't detect tampering, and truncated files before "overwriting" them, so the old data could stay on disk. It also had no way to export keys after encrypting a folder. Version 2 fixes all three and still decrypts version 1 files.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

They cover damaged files, wrong keys, a full disk, a locked file and version 1 files.

MIT licence
