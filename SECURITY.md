# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| 0.7.x | ✅ (latest release) |
| 0.6.x | ✅ |
| 0.5.x | ✅ (published as Shadevane) |
| 0.4.x | ✅ (published as BpyBridge) |
| 0.3.x | ✅ |
| 0.2.x | ✅ |
| 0.1.x | Security fixes only (published as Blender Agent Bridge) |
| < 0.1 | ❌ |

## Reporting a vulnerability

**Please do not open a public issue for security vulnerabilities.**

Report them privately using GitHub's **Security → Report a vulnerability** at https://github.com/zainabid734/shadevane/security/advisories/new.

Include as much as you can:

- Affected version of Shadevane and Blender
- Steps to reproduce or a proof of concept
- Potential impact (token bypass, unintended network exposure, unsafe defaults, etc.)

We will acknowledge your report promptly, investigate, and coordinate a fix and disclosure with you before publishing anything publicly.

## Threat model

Shadevane is designed as a **local-only** bridge:

- The add-on binds `127.0.0.1` only (default port `9876`) and requires a random per-session token on every `/rpc` call.
- The discovery file in the system temp directory holds the port and token; it is created with mode `0600` on POSIX. Any process running as your OS user can read it by design.
- `run_python` is **arbitrary code execution inside Blender**, which includes a full Python interpreter on your machine. This is intentional for flexibility; disable it in the add-on preferences if you only want the high-level tools.
- Do not expose the bridge port through tunnels, reverse proxies, or port forwarding. Remote use would require TLS and strong authentication in front, which is out of scope for this version.
