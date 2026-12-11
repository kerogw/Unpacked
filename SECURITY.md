# Security

Unpacked handles private data: your messages and everything Discord logged about you. These are the promises it
makes, and how to report a way to break one.

## What Unpacked does and doesn't do

- It runs only on your computer. The server listens on `127.0.0.1` and accepts only requests addressed to it.
- It never uploads anything and never contacts Discord or any other service. The page runs under a
  Content-Security-Policy that blocks connections to anything but your own computer.
- It never asks for your Discord password or token.
- It opens the imported database read-only and never changes your package ZIP.
- It has no third-party dependencies, only Python's standard library and its own files.
- Attachment links point to Discord's servers. They open only when you click one.

## Reporting a vulnerability

Please report security problems **privately**: on this repository, open the **Security** tab and choose
**Report a vulnerability**. Don't open a public issue for them.

**Never send your data package, your `data` folder, or screenshots of your messages**, not even privately. Describe
the problem, or reproduce it with the demo data (`py -m app.demo` writes the made-up package).

## Downloads

This repository is the only official source of Unpacked. Each release lists the SHA-256 checksum of every file in
`SHA256SUMS.txt`. To check a download on Windows:

```bat
certutil -hashfile Unpacked-1.2.0-windows.zip SHA256
```

On Mac or Linux: `shasum -a 256 Unpacked-1.2.0-source.zip`. The result has to match the line in `SHA256SUMS.txt`.
A copy from anywhere else may have been changed.
