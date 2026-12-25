"""Synthetic release check: exact runtime file names/bytes, no data disclosure."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys

PATH = re.compile(r"(?:requirements\.lock\.txt|(?:agent|backend|memory|voice)/[a-z0-9_]+\.py|app/[a-z0-9_.-]+\.(?:js|html|css|webmanifest))")
HEX = re.compile(r"[a-f0-9]{64}")


def require(condition):
    if not condition:
        raise ValueError("Exact runtime file inventory refused")


def allowed(keys):
    require(type(keys) is list and 1 <= len(keys) <= 256
            and all(type(key) is str and PATH.fullmatch(key) for key in keys)
            and keys == sorted(set(keys)) and "requirements.lock.txt" in keys)
    return keys


def hash_file(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_size <= 16 * 1024 * 1024)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected(root, manifest):
    paths = allowed(manifest.read_text(encoding="utf-8").splitlines())
    return {name: hash_file(root / name) for name in paths}


def verify(root, hashes):
    require(type(hashes) is dict)
    paths = allowed(list(hashes))
    require(all(type(v) is str and HEX.fullmatch(v) for v in hashes.values()))
    directories = {"agent", "app", "backend", "memory", "voice"}
    require({p.name for p in root.iterdir()} == directories | {"requirements.lock.txt"})
    seen = {"requirements.lock.txt": hash_file(root / "requirements.lock.txt")}
    for directory in sorted(directories):
        base = root / directory
        require(stat.S_ISDIR(base.lstat().st_mode))
        for child in base.iterdir():
            name = child.relative_to(root).as_posix()
            require(name in hashes)
            seen[name] = hash_file(child)
    require(set(seen) == set(paths) and seen == hashes)
    return len(seen)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected-context", type=Path)
    parser.add_argument("--verify-image", action="store_true")
    args = parser.parse_args()
    try:
        require(bool(args.expected_context) != args.verify_image)
        if args.verify_image:
            raw = sys.stdin.buffer.read(65537)
            require(len(raw) <= 65536)
            def pairs(entries):
                require(len(entries) == len(dict(entries)))
                return dict(entries)
            count = verify(Path("/srv/k01"), json.loads(raw, object_pairs_hook=pairs))
            print(f"K-01 exact runtime allowlist: {count} files; synthetic canaries excluded: OK")
        else:
            hashes = expected(args.expected_context, Path("scripts/runtime-files.txt"))
            print(json.dumps(hashes, sort_keys=True, separators=(",", ":")))
    except (OSError, ValueError, TypeError):
        print("Exact runtime file inventory refused", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
