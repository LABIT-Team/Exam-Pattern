"""Explicit acquisition and offline loading of the two approved local models.

No imports of ML libraries at module import time. No AWS/remote inference.
Download only when explicitly requested; evaluations require a local lock.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
from time import perf_counter

MODELS={"embedding":"sentence-transformers/all-MiniLM-L6-v2",
        "reranker":"cross-encoder/ms-marco-MiniLM-L6-v2"}
COMMON=("config.json","model.safetensors","tokenizer.json","tokenizer_config.json",
        "special_tokens_map.json","vocab.txt")
EMBED_EXTRA=("modules.json","1_Pooling/config.json","2_Normalize/config.json",
             "sentence_bert_config.json","config_sentence_transformers.json")
REQUIRED={"embedding":("config.json","model.safetensors","tokenizer.json","modules.json",
                       "1_Pooling/config.json"),
          "reranker":("config.json","model.safetensors","tokenizer.json")}
_SHA=re.compile(r"[a-f0-9]{40}")
_HASH=re.compile(r"[a-f0-9]{64}")


def _allowed(kind):
    return COMMON+(EMBED_EXTRA if kind=="embedding" else ())


def sha_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()


def file_manifest(path,kind):
    rows={name:sha_file(path/name) for name in _allowed(kind) if (path/name).is_file()}
    if not set(REQUIRED[kind])<=set(rows):
        raise ValueError("Required local model files are absent; no online fallback.")
    return rows


def verify_lock(lock,*,need_reranker=False):
    if (not isinstance(lock,dict) or lock.get("schema_version")!="level2-model-lock-v1"
            or not isinstance(lock.get("models"),dict)
            or set(lock["models"]) not in ({"embedding"},{"embedding","reranker"})
            or (need_reranker and "reranker" not in lock["models"])):
        raise ValueError("Expected a complete local model lock.")
    for kind,row in lock["models"].items():
        if (not isinstance(row,dict) or row.get("repo_id")!=MODELS[kind]
                or not isinstance(row.get("revision"),str) or not _SHA.fullmatch(row["revision"])
                or not isinstance(row.get("snapshot_path"),str)
                or not isinstance(row.get("files"),dict)
                or any(not isinstance(v,str) or not _HASH.fullmatch(v) for v in row["files"].values())):
            raise ValueError("Invalid model lock metadata.")
        path=Path(row["snapshot_path"])
        if not path.is_absolute() or path.name!=row["revision"] or not path.is_dir():
            raise ValueError("Pinned local model snapshot path is missing or mismatched.")
        if file_manifest(path,kind)!=row["files"]:
            raise ValueError("Local model file fingerprint mismatch; stop without downloading.")
        # The loader is intentionally restricted to safetensors. This lock
        # does not imply that arbitrary third-party checkpoints are trusted.
    return lock


def download_models(cache_dir,lock_path,*,include_reranker=False):
    """Only this explicitly invoked operation contacts the model repository."""
    if lock_path.exists():
        raise FileExistsError("Model lock already exists; choose a new path.")
    os.environ["HF_HUB_DISABLE_TELEMETRY"]="1"
    from huggingface_hub import HfApi,snapshot_download
    rows={}
    for kind in ("embedding","reranker") if include_reranker else ("embedding",):
        repo=MODELS[kind]
        info=HfApi().model_info(repo,revision="main",token=False)
        revision=info.sha
        if not isinstance(revision,str) or not _SHA.fullmatch(revision):
            raise ValueError("Could not resolve a full model revision.")
        snapshot=Path(snapshot_download(repo_id=repo,revision=revision,
                        cache_dir=str(cache_dir),allow_patterns=list(_allowed(kind)),
                        token=False,local_files_only=False)).absolute()
        rows[kind]={"repo_id":repo,"revision":revision,"snapshot_path":str(snapshot),
                    "files":file_manifest(snapshot,kind)}
    lock={"schema_version":"level2-model-lock-v1","models":rows}
    verify_lock(lock,need_reranker=include_reranker)
    lock_path.parent.mkdir(parents=True,exist_ok=True)
    with lock_path.open("x",encoding="utf-8") as f:
        json.dump(lock,f,indent=2);f.write("\n")
    return lock


def _offline():
    # Set before importing the actual libraries, with local path and
    # local_files_only at every load. There is no remote service fallback.
    os.environ["HF_HUB_OFFLINE"]="1"
    os.environ["TRANSFORMERS_OFFLINE"]="1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"]="1"


def dependency_versions():
    return {name:importlib.metadata.version(name) for name in
            ("sentence-transformers","torch","transformers","huggingface-hub","numpy")}


def model_identity(row,kind):
    # Exclude the local user's path from reports.
    return {"repo_id":row["repo_id"],"revision":row["revision"],"files":dict(row["files"]),
            "backend":"cpu_sentence_transformer" if kind=="embedding" else "cpu_cross_encoder_logits",
            "dependency_versions":dependency_versions()}


class LocalEmbedder:
    def __init__(self,row):
        _offline()
        from sentence_transformers import SentenceTransformer
        start=perf_counter()
        self._model=SentenceTransformer(row["snapshot_path"],device="cpu",
                                       local_files_only=True,trust_remote_code=False,
                                       model_kwargs={"use_safetensors":True})
        dimension=self._model.get_sentence_embedding_dimension()
        if dimension!=384:
            raise ValueError("Unexpected embedding dimension for locked MiniLM model.")
        self.metadata={**model_identity(row,"embedding"),"dimension":384,
                       "max_sequence_tokens":self._model.max_seq_length,
                       "model_load_ms":round((perf_counter()-start)*1000,3)}

    def encode(self,texts):
        return self._model.encode(list(texts),batch_size=8,show_progress_bar=False,
                                  normalize_embeddings=True,convert_to_numpy=True).tolist()


class LocalReranker:
    def __init__(self,row):
        _offline()
        import torch
        from transformers import AutoModelForSequenceClassification,AutoTokenizer
        start=perf_counter()
        self._torch=torch
        self._tokenizer=AutoTokenizer.from_pretrained(row["snapshot_path"],
                                      local_files_only=True,trust_remote_code=False)
        self._model=AutoModelForSequenceClassification.from_pretrained(row["snapshot_path"],
                    local_files_only=True,trust_remote_code=False,use_safetensors=True).to("cpu").eval()
        if self._model.config.num_labels!=1:
            raise ValueError("Expected a one-logit passage ranking model.")
        self.metadata={**model_identity(row,"reranker"),"max_sequence_tokens":512,
                       "model_load_ms":round((perf_counter()-start)*1000,3)}

    def score(self,pairs):
        if not pairs:
            return []
        out=[]
        for start in range(0,len(pairs),8):
            batch=pairs[start:start+8]
            features=self._tokenizer([pair[0] for pair in batch],[pair[1] for pair in batch],
                          padding=True,truncation=True,max_length=512,return_tensors="pt")
            with self._torch.inference_mode():
                logits=self._model(**features).logits
            out.extend(logits.reshape(-1).tolist())
        return out


def load_local_models(lock_path,*,include_reranker=False):
    lock=json.loads(lock_path.read_text(encoding="utf-8-sig"))
    verify_lock(lock,need_reranker=include_reranker)
    embedding=LocalEmbedder(lock["models"]["embedding"])
    reranker=LocalReranker(lock["models"]["reranker"]) if include_reranker else None
    return embedding,reranker


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download",action="store_true")
    parser.add_argument("--cache-dir",type=Path,required=True)
    parser.add_argument("--lock",type=Path,required=True)
    parser.add_argument("--include-reranker",action="store_true")
    args=parser.parse_args(argv)
    if not args.download:
        parser.error("Model acquisition requires explicit --download.")
    try:
        lock=download_models(args.cache_dir,args.lock,include_reranker=args.include_reranker)
        print(json.dumps({"execution_status":"downloaded_and_locked",
                         "models":{k:{"repo_id":v["repo_id"],"revision":v["revision"]}
                                   for k,v in lock["models"].items()},
                         "aws_calls":0,"lock":str(args.lock)},indent=2))
        return 0
    except (OSError,ValueError,ImportError,RuntimeError) as exc:
        print(f"Local model setup stopped: {exc}")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
