# Skills & Technical Concepts Reference

This document categorizes the core engineering concepts, architecture patterns, and learning outcomes demonstrated throughout the implementation of **Secure Data Annihilator**.

---

## 1. Technologies & Libraries Used

* **Language**: Python (Standard Library focus)
* **User Interface Framework**: Tkinter (GUI layouts, event binding, and GUI thread management)
* **Cryptographic Primitives**: `cryptography` package (specifically the PyCA Hazmat layer)
  - `cryptography.hazmat.primitives.ciphers` (AES algorithms and cipher modes)
  - `cryptography.hazmat.primitives.padding` (PKCS7 block alignment)
  - `cryptography.hazmat.backends.default_backend` (OpenSSL cryptographic engine binding)

---

## 2. Core Security & Cryptography Concepts

* **Symmetric Encryption (AES-CBC)**: Implements AES in Cipher Block Chaining (CBC) mode. Demonstrates understanding of how initialization vectors (IVs) ensure unique ciphertexts even when identical plaintext blocks are encrypted multiple times.
* **PKCS7 Padding Mechanics**: Implements block padding to guarantee arbitrary file sizes fit the strict 16-byte block sizes required by the AES algorithm.
* **Secure Entropy Generation**: Utilizes OS-provided hardware entropy (`os.urandom`) for cryptographic key and IV generation, ensuring unpredictability.
* **Storage-Level Overwrite (Shredding)**: Demonstrates local sanitization of storage media by overwriting sectors containing target data with high-entropy random bytes before unlinking.

---

## 3. UI/UX Design & Architecture Patterns

* **Single Window navigation (Grid Stack / Frame Switch)**: Illustrates a clean separation of views (`MainFrame`, `EncryptFrame`, `DecryptFrame`) managed by a central coordinating window `App`.
* **State Encapsulation**: Shared state is encapsulated in a central controller (`App`) and accessed by subviews, preventing global namespace pollution.
* **Tkinter Event Handling & Variables**: Employs Tkinter variables (`StringVar`, `IntVar`) for two-way data binding with entry widgets and radio buttons.
* **Asynchronous Log Streaming**: Standardizes status notifications inside the desktop interface via programmatic updates to read-only ScrolledText components.

---

## 4. Learning Outcomes

By studying this codebase, contributors and assessors can expect to learn:
1. How to coordinate and build Python Tkinter desktop applications with modular, page-swapping user interfaces.
2. The operational workflow of symmetric block ciphers, pad/unpad sequences, and ciphertext storage.
3. The fundamentals of secure file deletion mechanics and the underlying security caveats of modern storage controllers (e.g. SSD write reallocation).
4. Best practices for separating user-facing application guides from low-level developer-oriented system audit logs.
