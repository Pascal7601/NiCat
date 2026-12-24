"""Restore a source ZIP to a temporary directory and compare it with a trusted Git ref."""
import argparse
from pathlib import Path, PurePosixPath
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def git(*args):
    return subprocess.check_output(["git", *args])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("ref", nargs="?", default="HEAD")
    args = parser.parse_args()
    commit = git("rev-parse", "--verify", "--end-of-options", args.ref + "^{commit}").decode().strip()
    expected = {}
    for entry in git("ls-tree", "-rz", commit).split(b"\0"):
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        mode, kind, oid = meta.split()
        path = PurePosixPath(raw.decode())
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise SystemExit("Unexpected file type in source tree")
        if any(part.startswith(".env") and part not in (".env.example", ".env.production.example")
               or part in {"private_document_uploads", "backups", ".coverage", "__pycache__"}
               or part.endswith((".dump", ".dump.partial", ".pyc")) or ".sqlite3" in part
               for part in path.parts):
            raise SystemExit("Local data in source tree. Do not share this revision.")
        expected[path.as_posix()] = oid.decode()
    with ZipFile(args.archive) as archive, TemporaryDirectory() as folder:
        files = [x.filename for x in archive.infolist() if not x.is_dir()]
        if len(files) != len(expected) or set(files) != set(expected):
            raise SystemExit("Archive has missing, duplicate or unexpected files")
        for name, oid in expected.items():
            restored = Path(archive.extract(name, folder))
            if restored.read_bytes() != git("cat-file", "blob", oid):
                raise SystemExit("Restored file differs from Git: " + name)
    print(f"Verified {len(expected)} restored files against {commit}")


if __name__ == "__main__":
    main()
