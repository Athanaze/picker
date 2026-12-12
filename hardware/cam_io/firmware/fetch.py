"""Rebuildable, hash-checked vendor inputs. No submodules or host install."""
import hashlib
import pathlib
import subprocess
import tarfile

DEPS = (
    ("tinyusb", "hathach/tinyusb", "dae3f9a366bfcddbf9dcf1b48d7500286a849539",
     "efcaf00d35fc8f0e2d1ffc3c052f4dcb3672038ee567070dc0bf1cad1b403824", "src"),
    ("device", "STMicroelectronics/cmsis-device-f0", "f6fbbfcdc80797779a7a1eec87f1002516ef0483",
     "cb8744632efce52c93b575af4dec46b135b47363c01be7ff325ae12e0b879dad", "Include"),
    ("cmsis", "ARM-software/CMSIS_6", "refs/tags/v6.1.0",
     "d8a044e4b50b7112476d6855a12c729ae2b70b3f77a2a038c23890e9a3515973", "CMSIS/Core/Include"),
)

base = pathlib.Path(__file__).resolve().parent / 'build' / 'deps'
base.mkdir(parents=True, exist_ok=True)
for name, repo, ref, sha, subdir in DEPS:
    archive = base / (name + '.tgz')
    def valid():
        return archive.exists() and hashlib.sha256(archive.read_bytes()).hexdigest() == sha
    if not valid():
        subprocess.run(['curl', '-fsSL', '--retry', '3',
                        f'https://codeload.github.com/{repo}/tar.gz/{ref}', '-o', archive], check=True)
    if not valid():
        raise RuntimeError(f'{name} SHA-256 mismatch')
    with tarfile.open(archive, "r:gz") as src:
        for item in src:
            if not item.isfile() or "/" not in item.name:
                continue
            member = item.name.split("/", 1)[1]
            if not (member.startswith(subdir + '/') or member.startswith('LICENSE')):
                continue
            dest = base / name / member
            if not dest.resolve().is_relative_to(base / name):
                raise ValueError(f'unsafe path {member}')
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(src.extractfile(item).read())
    print(f'OK {name} {ref}')
