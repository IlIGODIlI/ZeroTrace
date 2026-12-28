"""Tkinter interface. All file work runs on a worker thread so the window stays responsive."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext

from . import vault

BG, CARD, PRIMARY, DANGER = "#0D1117", "#161B22", "#2385F2", "#C93C37"
TEXT, MUTED = "#E6EEF6", "#9AA7B2"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ZeroTrace")
        self.geometry("760x520")
        self.minsize(640, 440)
        self.configure(bg=BG, padx=20, pady=16)
        self.target = tk.StringVar()
        self.messages: queue.Queue = queue.Queue()
        self.buttons = []

        tk.Label(self, text="ZeroTrace", font=("Segoe UI", 20, "bold"), bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(self, text="Encrypt files with AES-256-GCM, or shred them.", bg=BG, fg=MUTED).pack(anchor="w")

        picker = tk.Frame(self, bg=BG)
        picker.pack(fill="x", pady=(18, 10))
        tk.Entry(picker, textvariable=self.target, bg=CARD, fg=TEXT, insertbackground=TEXT,
                 relief="flat", font=("Segoe UI", 10)).pack(side="left", fill="x", expand=True, ipady=8)
        self._button(picker, "File", lambda: self._pick(filedialog.askopenfilename))
        self._button(picker, "Folder", lambda: self._pick(filedialog.askdirectory))

        actions = tk.Frame(self, bg=BG)
        actions.pack(fill="x", pady=(0, 12))
        self._button(actions, "Encrypt", self.encrypt, PRIMARY)
        self._button(actions, "Decrypt", self.decrypt, PRIMARY)
        self._button(actions, "Shred", self.shred, DANGER)

        self.log = scrolledtext.ScrolledText(self, bg=CARD, fg=TEXT, relief="flat", state="disabled",
                                             font=("Consolas", 10), padx=10, pady=10)
        self.log.pack(fill="both", expand=True)
        self.after(100, self._drain)

    def _button(self, parent, text, command, color=CARD):
        button = tk.Button(parent, text=text, command=command, bg=color, fg=TEXT, relief="flat",
                           activebackground=color, activeforeground=TEXT, padx=16, pady=7)
        button.pack(side="left", padx=(8, 0) if parent.winfo_children()[0] is not button else 0)
        self.buttons.append(button)

    def _pick(self, dialog):
        chosen = dialog()
        if chosen:
            self.target.set(chosen)

    def _path(self):
        text = self.target.get().strip()
        if text and Path(text).exists():
            return Path(text)
        messagebox.showwarning("Nothing selected", "Choose an existing file or folder first.")
        return None

    def encrypt(self):
        path = self._path()
        if not path:
            return
        key_path = filedialog.asksaveasfilename(
            title="Save the key first. Without it, your files can't be recovered.",
            defaultextension=".key", initialfile=f"{path.name}.key", confirmoverwrite=False)
        if not key_path:
            return
        key = vault.generate_key()

        def work():
            if path.is_dir():
                return self._summary(vault.encrypt_folder(path, key, Path(key_path), progress=self._say))
            vault.save_key(key, Path(key_path))
            vault.encrypt_file(path, key)
            return f"Encrypted {path.name}. Key saved to {key_path}"
        self._run(work)

    def decrypt(self):
        path = self._path()
        key_path = filedialog.askopenfilename(title="Choose the key file") if path else None
        if not key_path:
            return

        def work():
            key = vault.load_key(Path(key_path))
            if path.is_dir():
                return self._summary(vault.decrypt_folder(path, key, progress=self._say))
            vault.decrypt_file(path, key)
            return f"Decrypted {path.name}"
        self._run(work)

    def shred(self):
        path = self._path()
        if not path:
            return
        try:
            count = len(vault.list_files(path)) if path.is_dir() else 1
        except vault.VaultError as exc:
            messagebox.showerror("ZeroTrace", str(exc))
            return
        if not messagebox.askokcancel("Permanently delete?", f"Delete {count} file(s) from:\n{path}\n\n"
                                      "This can't be undone.", icon="warning", default="cancel"):
            return

        def work():
            if path.is_dir():
                return self._summary(vault.process_folder(path, vault.shred_file, progress=self._say))
            vault.shred_file(path)
            return f"Shredded {path.name}"
        self._run(work)

    @staticmethod
    def _summary(result: vault.FolderResult) -> str:
        lines = [f"failed: {p}: {reason}" for p, reason in result.failed]
        return "\n".join(lines + [f"{len(result.done)} done, {len(result.skipped)} skipped, "
                                  f"{len(result.failed)} failed"])

    def _say(self, message):
        self.messages.put(str(message))

    def _run(self, work):
        for button in self.buttons:
            button.configure(state="disabled")

        def target():
            try:
                self.messages.put(work())
            except (vault.VaultError, OSError) as exc:
                self.messages.put(f"Error: {exc}")
            finally:
                self.messages.put(None)
        threading.Thread(target=target).start()  # not a daemon: closing mustn't cut a write short

    def _drain(self):
        while not self.messages.empty():
            message = self.messages.get()
            if message is None:
                for button in self.buttons:
                    button.configure(state="normal")
                continue
            self.log.configure(state="normal")
            self.log.insert("end", message + "\n")
            self.log.see("end")
            self.log.configure(state="disabled")
        self.after(100, self._drain)


def run():
    App().mainloop()
