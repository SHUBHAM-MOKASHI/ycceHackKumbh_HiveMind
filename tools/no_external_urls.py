"""Fail when runtime sources or the built UI reference a non-local URL."""

from __future__ import annotations

import re
import sys
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = (
    REPO_ROOT / "server",
    REPO_ROOT / "part_a",
    REPO_ROOT / "part_b",
    REPO_ROOT / "ui" / "src",
    REPO_ROOT / "ui" / "dist",
)
URL_RE = re.compile(r"(?:(?:https?|wss?)://|(?:stun|turn):)[^\s\"'<>)}\]]+", re.IGNORECASE)
KNOWN_XML_NAMESPACE = "http://www.w3.org/"
INERT_DEPENDENCY_LINKS = {
    "https://rolldown.rs/in-depth/bundling-cjs#require-external-modules",
    "https://github.com/yjs/yjs/issues/438",
}
SOURCE_SUFFIXES = {".py", ".js", ".css", ".html"}


def is_local_endpoint(url: str) -> bool:
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in {"http", "https", "ws", "wss"} or not parsed.hostname:
        return False
    hostname = parsed.hostname.lower()
    if hostname == "localhost" or hostname.endswith(".local"):
        return True
    try:
        return ip_address(hostname).is_private or ip_address(hostname).is_loopback or ip_address(hostname).is_link_local
    except ValueError:
        return False


def external_urls(text: str) -> list[str]:
    urls = (match.group(0).rstrip(".,;`") for match in URL_RE.finditer(text))
    return [
        url for url in urls
        if not is_local_endpoint(url)
        and not url.startswith(KNOWN_XML_NAMESPACE)
        and url not in INERT_DEPENDENCY_LINKS
    ]


def scan(root: Path = REPO_ROOT) -> list[tuple[Path, str]]:
    findings = []
    for base in SCAN_DIRS:
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in SOURCE_SUFFIXES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for url in external_urls(text):
                findings.append((path.relative_to(root), url))
    return findings


def main() -> int:
    findings = scan()
    if findings:
        for path, url in findings:
            print(f"External URL: {path}: {url}")
        return 1
    print("Offline URL audit passed: no non-local network endpoints in runtime sources or built UI.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
