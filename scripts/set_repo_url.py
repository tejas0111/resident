#!/usr/bin/env python3
"""Set the repo URL shown by the demo renderers.

The final video and demo cut must point at the public repository, not the
placeholder. This rewrites the REPO_URL constant in every renderer and fails
loudly if any file no longer matches.

    python3 scripts/set_repo_url.py https://github.com/you/resident
    make set-repo-url URL=https://github.com/you/resident
"""

import argparse
import re
import sys
from pathlib import Path

TARGETS = (
    "demo/brand_film.py",
    "demo/render_demo.py",
    "demo/3d/overlay.py",
    "demo/3d/film.py",
    "demo/3d/film2d.py",
)
LINE = re.compile(r'^REPO_URL = ".*"$', re.MULTILINE)


def normalize(url: str) -> str:
    """Display form: host/path, no scheme, no trailing slash or .git."""
    url = url.strip()
    url = re.sub(r"^[a-z]+://", "", url)
    url = url.rstrip("/")
    if url.endswith(".git"):
        url = url[: -len(".git")]
    return url


def set_url(root: Path, url: str) -> list[str]:
    display = normalize(url)
    if not re.fullmatch(r"[\w.-]+\.[\w.-]+/\S+", display):
        raise ValueError(f"not a repo URL: {url!r} (want e.g. github.com/you/resident)")
    changed = []
    for rel in TARGETS:
        path = root / rel
        text = path.read_text(encoding="utf-8")
        new, n = LINE.subn(f'REPO_URL = "{display}"', text)
        if n != 1:
            raise ValueError(f"{rel}: expected one REPO_URL line, found {n}")
        path.write_text(new, encoding="utf-8")
        changed.append(rel)
    return changed


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="set_repo_url", description=__doc__.splitlines()[0])
    p.add_argument("url", help="public repo URL, e.g. https://github.com/you/resident")
    p.add_argument("--root", default=Path(__file__).resolve().parent.parent, type=Path)
    args = p.parse_args(argv)
    try:
        changed = set_url(args.root, args.url)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"REPO_URL = {normalize(args.url)}")
    for rel in changed:
        print(f"  updated {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
