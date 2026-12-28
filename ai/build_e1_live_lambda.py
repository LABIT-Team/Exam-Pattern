"""Create a new, allowlisted E1 pilot Lambda ZIP. Never deploy or invoke AWS."""
from __future__ import annotations
import argparse
from hashlib import sha256
import json
from pathlib import Path
import zipfile

from ai.build_e1_lambda import FILES as MOCK_FILES
from ai.e1_live_handler import MAX_BYTES, validate_registry

ROOT = Path(__file__).resolve().parent.parent
FILES = (
    *MOCK_FILES,
    "ai/e1_live_handler.py",
    "ai/mantle_client.py",
)


def build(output, *, root=ROOT, registry=None):
    path, root = Path(output), Path(root)
    if path.exists():
        raise ValueError("Choose a fresh output ZIP path.")
    payloads = {name: (root / name).read_bytes().replace(b"\r\n", b"\n") for name in FILES}
    pin = None
    if registry is not None:
        raw = Path(registry).read_bytes()
        if len(raw) > MAX_BYTES:
            raise ValueError("Approved registry exceeds size limit.")
        validate_registry(json.loads(raw.decode("utf-8-sig")))
        payloads["ai/pilot_registry.json"] = raw
        pin = sha256(raw).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as archive:
        for name, raw in payloads.items():
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, raw)
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() or tuple(archive.namelist()) != tuple(payloads) or any(
                archive.read(name) != raw for name, raw in payloads.items()):
            raise ValueError("Archive integrity failed.")
    return {"path": str(path), "file_count": len(payloads), "bytes": path.stat().st_size,
            "sha256": sha256(path.read_bytes()).hexdigest(),
            "handler": "ai.e1_live_handler.lambda_handler",
            "registry_included": registry is not None, "registry_sha256": pin,
            "default_real_enabled": False, "default_smoke_enabled": False,
            "live_aws_requests": 0, "deployment_performed": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--registry", type=Path, help="Optional approved private pilot registry; never commit it.")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(build(args.output, registry=args.registry), indent=2))
        return 0
    except (ValueError, OSError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        print(f"Pilot package build stopped: {type(exc).__name__}. Review configuration and path.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
