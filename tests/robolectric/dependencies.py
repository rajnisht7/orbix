"""Prepare a fresh directory of pinned test jars."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile


def prepare(entry, folder):
    expected, path = entry.split()
    base = ("https://dl.google.com/dl/android/maven2/" if path.startswith("androidx/")
            else "https://repo.maven.apache.org/maven2/")
    archive = folder / Path(path).name
    subprocess.run(["curl", "-fsSL", "--retry", "3", "--proto", "=https", "--max-time", "240",
                    base + path, "-o", str(archive)], check=True)
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != expected:
        raise ValueError(f"Checksum mismatch for {archive.name}")
    if archive.suffix == ".aar":
        with zipfile.ZipFile(archive) as bundle, bundle.open("classes.jar") as source:
            with archive.with_suffix(".jar").open("wb") as target:
                shutil.copyfileobj(source, target)


if __name__ == "__main__":
    destination = Path(sys.argv[1])
    destination.mkdir()
    entries = Path(__file__).with_suffix(".lock").read_text().splitlines()
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda entry: prepare(entry, destination), entries))
