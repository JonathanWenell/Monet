# Monet 0.9.9-3 release qualification

[Download Monet 0.9.9-3](https://github.com/JonathanWenell/Monet/releases/tag/v0.9.9-3) · [Release workflow](https://github.com/JonathanWenell/Monet/actions/runs/50544400035) · [Installation guide](INSTALL.md)

Published 2026-12-19 UTC from [`2f8b57fa6f3a`](https://github.com/JonathanWenell/Monet/commit/2f8b57fa6f3a3b9986789289fdf480b83a2386e4).
The full release promotes the signed OS images tested in
[beta 3](https://github.com/JonathanWenell/Monet/releases/tag/v0.9.9-3-beta.3).
Open **Settings → Updates** to install the regular update. A beta 3
installation can return to the stable channel with the same OS payload.

## Downloads and signatures

All five public packages were downloaded anonymously and matched both
the published [SHA256SUMS.txt](https://github.com/JonathanWenell/Monet/releases/download/v0.9.9-3/SHA256SUMS.txt)
and GitHub’s SHA-256 digests. Both graphics variants passed signature
verification with [Monet’s update key](../image/monet-update.pub). At
publication, each version tag and its corresponding `latest` tag matched.

| Image | Manifest digest |
| --- | --- |
| NVIDIA | `sha256:b70fd40ca2b291cd863adbf35c63b6b2657223a4e05f41f247c5090c6bbfe80f` |
| AMD and Intel | `sha256:63ff55431e6087274b0cdb943c9276f3a51fe44efa1555ae653e283dd282c7fd` |

## Installation and updates

The hosted workflow built the Linux and Windows packages and tested the
desktop and a fresh installation. After publication, the installed updater in a virtual
machine running the refreshed 0.9.9-2 found the regular update, installed
it and restarted into the expected AMD and Intel image. Secure Boot was
enabled, SELinux was enforcing and the desktop started. Checks covered
47 installed files, the desktop package, preserved settings and the
previous deployment’s availability for rollback.

Local testing of the [signed beta build](https://github.com/JonathanWenell/Monet/actions/runs/49672126295)
also covered a second boot and a rollback trial on this OS image.
The stable-channel test checked that the prior deployment remained
available. It did not repeat the rollback.

## Hardware coverage

Monet remains a preview. Physical GPU performance, sleep and wake on
battery, mixed displays, repeat CS2 launch times and a complete Windows
round trip on current hardware still need hands-on testing.
