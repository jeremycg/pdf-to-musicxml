# Linux / WSL setup and Audiveris CLI

Use native Linux Audiveris in Verified (default) and OMR modes. Direct mode skips this installation. This is a local installation workflow, not an instruction to upload music.

1. Identify `uname -m`, `/etc/os-release`, and whether WSL is in use. Check `command -v audiveris`, documented installation paths, and `flatpak info org.audiveris.audiveris` if Flatpak exists. Verify candidate CLI with `-help` and `-version` if supported. A native Flatpak counts as a Linux installation.
2. If no working Linux installation exists, install the latest stable compatible official binary. Consult https://github.com/Audiveris/audiveris/releases and https://audiveris.github.io/audiveris/_pages/tutorials/install/binaries/ ; choose the asset matching the distro/version and CPU architecture. Do not guess a release URL, install an incompatible Ubuntu build, use an unofficial mirror, or execute arbitrary remote shell scripts. Verify checksums if provided. Official packages include a JRE.
3. On compatible Ubuntu/Debian systems, download the verified official `.deb` to a temporary directory and install with `sudo apt install /absolute/path/to/downloaded.deb` (or `apt install` if already root). Request any required host approval; never bypass a denied permission. If a compatible native package is unavailable or cannot be installed, consider official Flathub user installation if supported:

```sh
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak install --user flathub org.audiveris.audiveris
flatpak run org.audiveris.audiveris -help
```

Do not enable systemd or change WSL system configuration automatically just to make Flatpak work. Prefer the official `.deb` on compatible WSL Ubuntu. Use a fresh local workspace accessible to Flatpak (grant only necessary scoped filesystem access if needed).
4. Verify actual command and log its version; execute a batch export in a fresh directory, not the source library. E.g.:

```sh
mkdir -p "$out"
audiveris -batch -export -output "$out" -- "$pdf"
# Or, if installed through Flatpak:
flatpak run org.audiveris.audiveris -batch -export -output "$out" -- "$pdf"
```

Use absolute paths and quote arguments. Inspect the exit status and logs, locate the exported MXL recursively, confirm that it parses and covers the expected pages; exit status alone does not establish success. For a smoke test use a local synthetic fixture or the authorized input. Do not upload PDFs.
5. If native installation is blocked by network, permissions, incompatible architecture, or runtime dependencies, log the actual error and try an existing Windows Audiveris only if WSL interop and the user's permissions allow. Locate the real launcher, translate both input and output paths with `wslpath -w`, use the correct Windows executable or `cmd.exe` for a batch launcher, and verify the output. Do not install on Windows automatically. If all routes fail, complete direct extraction if feasible and report that OMR validation was unavailable.

Keep source files and job results private. Downloading the software is permitted by this workflow; uploading sheet music is not. No installer is bundled with the skill.
