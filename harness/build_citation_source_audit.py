#!/usr/bin/env python3
"""Regenerate source availability checks for paper/references.bib."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import Path


BIB = Path("paper/references.bib")
OUT = Path("paper/results/citation_source_audit.json")
USER_AGENT = "MetroidvaniaScientistCitationAudit/1.0"


def field(entry: str, name: str) -> str | None:
    match = re.search(rf"^\s*{name}\s*=\s*\{{(.+?)\}},?\s*$", entry, flags=re.MULTILINE)
    return match.group(1).strip() if match else None


def parse_entries() -> list[dict]:
    text = BIB.read_text(encoding="utf-8")
    matches = list(re.finditer(r"@(\w+)\s*\{\s*([^,\s]+),", text))
    entries: list[dict] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end]
        entries.append(
            {
                "type": match.group(1),
                "key": match.group(2),
                "title": field(body, "title"),
                "year": field(body, "year"),
                "url": field(body, "url"),
                "doi": field(body, "doi"),
                "eprint": field(body, "eprint"),
            }
        )
    return entries


def check_url(url: str) -> dict:
    request = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return {
                "ok": 200 <= response.status < 400,
                "status": response.status,
                "final_url": response.geturl(),
                "content_type": response.headers.get("content-type"),
            }
    except urllib.error.HTTPError as error:
        return {
            "ok": 200 <= error.code < 400,
            "status": error.code,
            "final_url": error.geturl(),
            "content_type": error.headers.get("content-type") if error.headers else None,
        }
    except Exception as error:  # noqa: BLE001 - audit output should preserve failures.
        return {"ok": False, "error": type(error).__name__, "detail": str(error)}


def main() -> int:
    rows = []
    for entry in parse_entries():
        checks = {}
        if entry.get("url"):
            checks["url"] = check_url(entry["url"])
        if entry.get("doi"):
            checks["doi"] = check_url(f"https://doi.org/{entry['doi']}")
        if entry.get("eprint"):
            checks["arxiv"] = check_url(f"https://arxiv.org/abs/{entry['eprint']}")
        row = dict(entry)
        row["checks"] = checks
        rows.append(row)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    failures = [
        (row["key"], check_name, check)
        for row in rows
        for check_name, check in row["checks"].items()
        if not check.get("ok")
    ]
    if failures:
        for key, check_name, check in failures:
            print(f"{key}:{check_name}: {check}")
        return 1
    print(f"checked={len(rows)} failures=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
