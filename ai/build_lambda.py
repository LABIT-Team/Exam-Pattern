"""Create an allowlisted Lambda ZIP with no tests, private inputs or evaluation data."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
FILES = (
    "ai/__init__.py", "ai/lambda_handler.py", "ai/segmentation.py",
    "ai/bedrock_client.py", "ai/mock_client.py", "ai/classifier.py",
    "ai/prompting.py", "ai/retrieval.py", "ai/veritas.py",
    "ai/fixtures/syllabus.json", "ai/fixtures/prompt_dev_examples.json",
    "ai/fixtures/veritas_aliases.json", "ai/fixtures/veritas_demo_exam.json",
    "ai/fixtures/veritas_demo_responses.json",
)


def build(output, *, root=ROOT):
    output = Path(output)
    root = Path(root)
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            # Normalize archive metadata for repeatable packages.
            info = zipfile.ZipInfo(name, date_time=(2020,1,1,0,0,0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info,(root/name).read_bytes())
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None or tuple(archive.namelist()) != FILES:
            raise ValueError("Archive verification failed.")
    return {"path":str(output),"file_count":len(FILES),"bytes":output.stat().st_size,
            "sha256":hashlib.sha256(output.read_bytes()).hexdigest()}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args(argv)
    import json
    print(json.dumps(build(args.output),indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
