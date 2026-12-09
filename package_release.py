"""Make the portable Windows release after building VoyageAngler.spec."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
ASSET = "LifeAfter-Voyage-Angler-Windows-x64.zip"


def main():
    executable = DIST / "VoyageAngler.exe"
    if not executable.is_file():
        raise SystemExit("请先用 VoyageAngler.spec 构建 Windows EXE。")
    guide = (ROOT / "src" / "使用说明.txt").read_text(encoding="utf-8-sig")
    manual = DIST / "使用说明.txt"
    manual.write_text(guide, encoding="utf-8-sig", newline="\r\n")
    archive = DIST / ASSET
    temporary = archive.with_suffix(".zip.tmp")
    with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as bundle:
        bundle.write(executable, "赏金远航垂钓助手.exe")
        bundle.write(manual, manual.name)
    temporary.replace(archive)
    print(archive)


if __name__ == "__main__":
    main()
