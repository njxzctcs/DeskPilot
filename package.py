"""Package a clean portable build. Never include workspace data or logs."""

from pathlib import Path
import zipfile

root = Path(__file__).resolve().parent
dist = root / "dist06a2"
app = dist / "app"
runtime = app / "_runtime06"
for name in ("index.html", "engine.exe", "actions.json"):
    if (runtime / name).read_bytes() != (root / "src" / name).read_bytes():
        raise RuntimeError(f"Build is out of date: {name}")
if (runtime / "NativeGuard.exe").read_bytes() != (root / "build/NativeGuard.exe").read_bytes():
    raise RuntimeError("NativeGuard build is out of date")
release = root / "release"
release.mkdir(exist_ok=True)
target = release / "DeskPilot-0.6.0-alpha.2-Windows-x64.zip"
files = [app / "DeskPilot.exe", dist / "Try-DeskPilot.cmd", *runtime.rglob("*")]
docs = [root / name for name in ("README.md", "ENGINE-LICENSE", "TEST-REPORT.md")]
docs.extend((root / "licenses").glob("*"))
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
    for base, items in ((dist, files), (root, docs)):
        for path in items:
            if not path.is_file():
                continue
            rel = path.relative_to(base)
            if not path.resolve().is_relative_to(base) or {
                "data",
                "beta-data",
                "connection.json",
                "spaces.json",
                "work",
            }.intersection(rel.parts):
                raise RuntimeError(f"Unexpected path: {rel}")
            archive.write(path, "DeskPilot/" + rel.as_posix())
with zipfile.ZipFile(target) as archive:
    if archive.testzip() is not None:
        raise RuntimeError("Archive verification failed")
    print(target, len(archive.namelist()), "files")
