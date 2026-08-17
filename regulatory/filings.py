"""Filing bundle archive and per-cycle checklist state.

Every compile writes a complete, self-contained bundle under
data/filings/<as-of-date>/ — upload artifacts, supporting docs, QA report,
and the input snapshots that produced them — plus a manifest with SHA-256
hashes. That directory IS the audit trail for the cycle."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

CHECKLIST_TEMPLATE = [
    {"id": "compile", "label": "Compile filing bundle", "auto": True},
    {"id": "qa", "label": "Review QA report (all findings resolved or waived)"},
    {"id": "map", "label": "Review coverage footprints on the map preview"},
    {"id": "attest", "label": ("Attest: no material network change between the "
                               "as-of date and compile time")},
    {"id": "docs", "label": "Review methodology and certification documents"},
    {"id": "bdc-upload", "label": "BDC portal: upload availability polygons "
                                  "and enter record attributes"},
    {"id": "bdc-cert", "label": "BDC portal: complete engineering "
                                "certification and submit filing"},
    {"id": "f477", "label": "Form 477: file subscription data"},
    {"id": "confirm", "label": "Record confirmation numbers in notes"},
]


def bundle_dir(filings_dir: str | Path, as_of: str) -> Path:
    return Path(filings_dir) / as_of


def write_bundle(directory: Path, files: dict) -> dict:
    """Write {name: text-or-dict} into the bundle and return the manifest."""
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for name, content in sorted(files.items()):
        if isinstance(content, (dict, list)):
            content = json.dumps(content, indent=1)
        data = content.encode()
        (directory / name).write_bytes(data)
        entries.append({"name": name, "bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest()})
    manifest = {
        "as_of": directory.name,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": entries,
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def update_bundle(directory: Path, files: dict) -> dict:
    """Rewrite a subset of bundle files after a QA re-check, refreshing their
    manifest entries. The original compile timestamp is preserved as
    provenance; rechecked_at records the refresh."""
    manifest = read_manifest(directory)
    if manifest is None:
        raise RuntimeError("no bundle to update; compile first")
    entries = {e["name"]: e for e in manifest["files"]}
    for name, content in sorted(files.items()):
        if isinstance(content, (dict, list)):
            content = json.dumps(content, indent=1)
        data = content.encode()
        (directory / name).write_bytes(data)
        entries[name] = {"name": name, "bytes": len(data),
                         "sha256": hashlib.sha256(data).hexdigest()}
    manifest["files"] = [entries[k] for k in sorted(entries)]
    manifest["rechecked_at"] = datetime.now(timezone.utc).isoformat(
        timespec="seconds")
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def read_manifest(directory: Path) -> dict | None:
    path = directory / "manifest.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (ValueError, OSError):
        return None


def list_cycles(filings_dir: str | Path) -> list:
    """Archived cycles, newest first."""
    root = Path(filings_dir)
    if not root.exists():
        return []
    out = []
    for directory in sorted(root.iterdir(), reverse=True):
        if directory.is_dir():
            manifest = read_manifest(directory)
            if manifest:
                out.append({"as_of": directory.name,
                            "generated_at": manifest.get("generated_at"),
                            "files": [f["name"] for f in manifest["files"]]})
    return out


def load_checklist(directory: Path) -> list:
    path = directory / "checklist.json"
    if path.exists():
        try:
            return json.loads(path.read_text())
        except (ValueError, OSError):
            pass
    return [dict(item, done=False, note="") for item in CHECKLIST_TEMPLATE]


def update_checklist(directory: Path, item_id: str, done: bool | None,
                     note: str | None) -> list:
    items = load_checklist(directory)
    for item in items:
        if item["id"] == item_id:
            if done is not None:
                item["done"] = bool(done)
            if note is not None:
                item["note"] = str(note)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "checklist.json").write_text(json.dumps(items, indent=1))
    return items
