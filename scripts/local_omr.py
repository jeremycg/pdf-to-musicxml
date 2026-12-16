"""Run Audiveris once in a fresh, private job directory."""
import os
from pathlib import Path
import shutil
import subprocess


def launch(pdf, folder):
    folder = folder.resolve()
    folder.mkdir(mode=0o700)
    source = folder / "input.pdf"
    shutil.copyfile(pdf, source)
    env = os.environ.copy()
    exe = shutil.which("audiveris") or shutil.which("Audiveris")
    if not exe:
        if not shutil.which("flatpak"):
            raise RuntimeError("Install Audiveris or supply --omr PATH")
        location = subprocess.run(["flatpak", "info", "--show-location", "org.audiveris.audiveris"],
                                  capture_output=True, text=True, check=True).stdout.strip()
        files = Path(location) / "files"
        exe = str(files / "bin/Audiveris")
        env["JAVA_HOME"] = str(files / "jre")
    home = folder / "runtime"
    (home / "tmp").mkdir(parents=True)
    env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
               XDG_DATA_HOME=str(home / "data"), XDG_CACHE_HOME=str(home / "cache"),
               JAVA_OPTS=f'-Duser.home="{home}" -Djava.awt.headless=true '
                         f'-Djava.io.tmpdir="{home / "tmp"}" -XX:ActiveProcessorCount=2 -Xmx3g')
    with (folder / "run.log").open("wb") as log:
        proc = subprocess.run([exe, "-batch", "-export", "-output", str(folder), "--", str(source)],
                              cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT)
    matches = [p for ext in ("*.mxl", "*.musicxml") for p in folder.rglob(ext)]
    if proc.returncode or len(matches) != 1:
        raise RuntimeError(f"Audiveris exited {proc.returncode}, found {len(matches)} scores. "
                           f"Check {folder / 'run.log'}")
    return matches[0]
