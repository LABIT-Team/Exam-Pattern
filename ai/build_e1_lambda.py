"""Build an allowlisted mock-only E1 Lambda candidate; no deployment operations."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parent.parent
FILES=(
    "ai/__init__.py","ai/e1_release_handler.py",
    "ai/extraction_adapter.py","ai/page_normalization.py",
    "ai/segmentation.py","ai/classifier.py","ai/bedrock_client.py",
    "ai/mock_client.py","ai/prompting.py","ai/retrieval.py",
    "ai/benchmark_audit.py","ai/veritas_level1.py","ai/level1_processing.py",
    "ai/fixtures/team_synthetic_extraction.json","ai/fixtures/team_synthetic_syllabus.json",
    "ai/fixtures/team_synthetic_enrichment.json",
)


def build(output,*,root=ROOT):
    path=Path(output);root=Path(root)
    if path.exists():
        raise ValueError("Preserve prior artifacts; choose a fresh ZIP path.")
    payloads={name:(root/name).read_bytes() for name in FILES}
    path.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(path,"x",zipfile.ZIP_DEFLATED) as archive:
        for name,data in payloads.items():
            # Stable metadata and CRLF normalization for platform-repeatable archives.
            info=zipfile.ZipInfo(name,date_time=(2020,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=0o644<<16
            archive.writestr(info,data.replace(b"\r\n",b"\n"))
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None or tuple(archive.namelist())!=FILES:
            raise ValueError("Archive integrity check failed.")
        if any(archive.read(n)!=data.replace(b"\r\n",b"\n") for n,data in payloads.items()):
            raise ValueError("Archive bytes differ from the allowlisted source.")
    return {"path":str(path),"file_count":len(FILES),"bytes":path.stat().st_size,
            "sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
            "handler":"ai.e1_release_handler.lambda_handler","mode":"mock_only",
            "live_aws_requests":0,"deployment_performed":False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        print(json.dumps(build(args.output),indent=2))
        return 0
    except (OSError,ValueError,zipfile.BadZipFile) as exc:
        print(f"Candidate build stopped: {exc}")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
