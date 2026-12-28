"""Command line interface: python -m zerotrace <command> ..."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import vault


def _report(result: vault.FolderResult) -> int:
    for path, reason in result.failed:
        print(f"failed: {path}: {reason}", file=sys.stderr)
    print(f"{len(result.done)} done, {len(result.skipped)} skipped, {len(result.failed)} failed")
    return 1 if result.failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="zerotrace", description="Encrypt or shred files.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("encrypt", "decrypt"):
        command = commands.add_parser(name)
        command.add_argument("path", type=Path)
        command.add_argument("--key-file", type=Path, required=True)
    shred = commands.add_parser("shred", help="permanently delete a file or folder's files")
    shred.add_argument("path", type=Path)
    shred.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    commands.add_parser("gui")
    args = parser.parse_args(argv)

    try:
        if args.command == "gui":
            from .gui import run
            run()
            return 0

        is_folder = args.path.is_dir()
        if args.command == "encrypt":
            key = vault.generate_key()
            if is_folder:
                return _report(vault.encrypt_folder(args.path, key, args.key_file))
            vault.save_key(key, args.key_file)
            vault.encrypt_file(args.path, key)
            print(f"Encrypted. The key is in {args.key_file}. Without it the file can't be recovered.")
        elif args.command == "decrypt":
            key = vault.load_key(args.key_file)
            if is_folder:
                return _report(vault.decrypt_folder(args.path, key))
            vault.decrypt_file(args.path, key)
            print("Decrypted.")
        else:
            count = len(vault.list_files(args.path)) if is_folder else 1
            if not args.yes and input(f"Permanently delete {count} file(s)? Type DELETE: ") != "DELETE":
                print("Cancelled.")
                return 1
            if is_folder:
                return _report(vault.process_folder(args.path, vault.shred_file))
            vault.shred_file(args.path)
            print("Shredded (best effort, see the README).")
    except (vault.VaultError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0
