import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import requests

LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")

def find_md_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*.md") if p.is_file()]

def extract_links(md_text: str) -> list[str]:
    links = []
    for _, url in LINK_RE.findall(md_text):
        url = url.strip()
        # Skip anchors, mailto, and local relative paths
        if url.startswith("#") or url.startswith("mailto:"):
            continue
        # Remove surrounding <>
        url = url.strip("<>")
        links.append(url)
    return links

def is_http_url(url: str) -> bool:
    try:
        scheme = urlparse(url).scheme
        return scheme in ("http", "https")
    except Exception:
        return False

def check_url(session: requests.Session, url: str, timeout: float) -> dict:
    try:
        # HEAD first (faster); fall back to GET if blocked
        r = session.head(url, allow_redirects=True, timeout=timeout)
        if r.status_code in (405, 403):  # some servers block HEAD
            r = session.get(url, allow_redirects=True, timeout=timeout, stream=True)
        return {"ok": 200 <= r.status_code < 400, "status": r.status_code}
    except requests.RequestException as e:
        return {"ok": False, "status": None, "error": str(e)}

def main():
    ap = argparse.ArgumentParser(description="Check HTTP/HTTPS links in Markdown files.")
    ap.add_argument("path", nargs="?", default=".", help="Folder to scan (default: current).")
    ap.add_argument("--timeout", type=float, default=6.0, help="Request timeout in seconds.")
    ap.add_argument("--json", dest="json_out", help="Write results to a JSON file.")
    ap.add_argument("--max", type=int, default=0, help="Max links to check (0 = no limit).")
    args = ap.parse_args()

    root = Path(args.path).resolve()
    if not root.exists():
        print(f"Path not found: {root}", file=sys.stderr)
        sys.exit(2)

    md_files = find_md_files(root)
    if not md_files:
        print("No markdown files found.")
        sys.exit(0)

    # Collect links
    items = []
    for f in md_files:
        text = f.read_text(encoding="utf-8", errors="ignore")
        for url in extract_links(text):
            items.append({"file": str(f.relative_to(root)), "url": url})

    # Filter to http(s)
    items = [it for it in items if is_http_url(it["url"])]

    if args.max > 0:
        items = items[: args.max]

    if not items:
        print("No HTTP/HTTPS links found to check.")
        sys.exit(0)

    results = []
    session = requests.Session()
    session.headers.update({"User-Agent": "md-link-checker/1.0"})

    print(f"Checking {len(items)} links...\n")
    for it in items:
        url = it["url"]
        res = check_url(session, url, args.timeout)
        results.append({**it, **res})
        status = res["status"] if res["status"] is not None else "ERR"
        mark = "OK " if res["ok"] else "BAD"
        print(f"{mark} [{status}] {url}  ({it['file']})")

    bad = [r for r in results if not r["ok"]]
    print("\n" + "-" * 60)
    print(f"Total: {len(results)} | Bad: {len(bad)}")

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"Wrote JSON report to: {args.json_out}")

    sys.exit(1 if bad else 0)

if __name__ == "__main__":
    main()
