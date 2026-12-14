"""Offline release installer. Never starts services or edits site configuration."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def replace(src, dst):
    if not src.exists():
        dst.unlink(missing_ok=True)
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as temp:
        tmp = Path(temp.name)
    try:
        shutil.copy2(src, tmp)
        if dst.exists():
            shutil.copymode(dst, tmp)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("check", "apply", "rollback", "check-rollback"))
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    manifest = json.loads((HERE / "manifest.json").read_text("utf8"))
    backup = root.with_name(root.name + ".backup-" + manifest["version"])
    files = manifest["files"]
    back = args.action in ("rollback", "check-rollback")
    if not (root / "aftn_web/parser.py").is_file():
        raise SystemExit("Wrong project directory")
    for name, info in files.items():
        dest = root / name
        if dest.resolve() != dest or root not in dest.resolve().parents:
            raise SystemExit("Unexpected path: " + name)
        if digest(HERE / "payload" / name) != info["after"]:
            raise SystemExit("Invalid payload: " + name)
        expected = [info["before"], info["after"]] if back else [info["before"]]
        if digest(dest) not in expected:
            raise SystemExit("Baseline mismatch: " + name)
        if back and (not backup.is_dir() or digest(backup / name) != info["before"]):
            raise SystemExit("Backup mismatch: " + name)
    if args.action == "apply":
        backup.mkdir(mode=0o700)
        for name, info in files.items():
            if info["before"]:
                replace(root / name, backup / name)
                if digest(backup / name) != info["before"]:
                    raise SystemExit("Backup verification failed: " + name)
    if args.action in ("apply", "rollback"):
        for name, info in files.items():
            replace((backup if back else HERE / "payload") / name, root / name)
            if digest(root / name) != info["before" if back else "after"]:
                raise SystemExit("Verification failed: " + name)
    print(args.action, "OK", len(files), manifest["version"])


if __name__ == "__main__":
    main()
