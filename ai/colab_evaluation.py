"""Optional hosted notebook evaluation using downloaded Qwen2.5 weights.

Runs inference inside the notebook's process, not a paid inference endpoint.
The same synthetic evaluation and robustness controllers are reused.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
from time import perf_counter

from ai.bedrock_client import GenerationResult
from ai.evaluation import evaluate_live
from ai.local_evaluation import run_smoke
from ai.robustness_eval import create_plan, execute, fingerprint, load_inputs

MODEL = "Qwen/Qwen2.5-1.5B-Instruct"
MAX_CALLS = 24
MAX_OUTPUT = 64
MAX_CONTEXT = 4096


class NotebookClient:
    """Bounded wrapper around an in-process generation function."""
    def __init__(self, backend, max_calls):
        if type(max_calls) is not int or not 1 <= max_calls <= MAX_CALLS:
            raise ValueError("Set generation budget from 1 to 24.")
        self.backend = backend
        self.model_id = backend["model_id"]
        self.max_calls = max_calls
        self.attempts = 0
        self.returned = 0

    def generate(self, prompt, *, system_prompt=None, max_tokens=64):
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Empty prompt.")
        if type(max_tokens) is not int or not 1 <= max_tokens <= MAX_OUTPUT:
            raise ValueError("Output limit must be 1 to 64 tokens.")
        if self.attempts >= self.max_calls:
            raise RuntimeError("Generation budget exhausted.")
        messages = ([{"role":"system","content":system_prompt}] if system_prompt else [])
        messages.append({"role":"user","content":prompt})
        self.attempts += 1
        start = perf_counter()
        response = self.backend["infer"](messages,max_tokens)
        elapsed = round((perf_counter()-start)*1000)
        text = response["text"]
        if not isinstance(text,str) or not text.strip():
            raise ValueError("Empty or invalid model output.")
        for field in ("input_tokens","output_tokens"):
            if type(response[field]) is not int or response[field] < 0:
                raise ValueError("Invalid model token accounting.")
        if response["output_tokens"] > max_tokens:
            raise ValueError("Generation exceeded output budget.")
        self.returned += 1
        return GenerationResult(text,self.model_id,False,response["input_tokens"],
                                response["output_tokens"],elapsed,response["stop_reason"])


def load_backend(*, allow_cpu=False, revision=None):
    """Fetch public model weights and execute locally within the Colab runtime."""
    import torch
    import transformers
    from huggingface_hub import HfApi
    from transformers import AutoModelForCausalLM, AutoTokenizer, GenerationConfig
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu" and not allow_cpu:
        raise RuntimeError("No GPU detected. Choose a free GPU runtime, or explicitly enable a small CPU pilot.")
    revision = revision or HfApi().model_info(MODEL,token=False).sha
    if not isinstance(revision,str) or not re.fullmatch(r"[a-f0-9]{40}",revision):
        raise ValueError("Use a full Hugging Face model commit SHA.")
    dtype = torch.float16 if device == "cuda" else torch.float32
    tokenizer = AutoTokenizer.from_pretrained(MODEL,revision=revision,token=False,trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(MODEL,revision=revision,token=False,
                                               trust_remote_code=False,use_safetensors=True,
                                               torch_dtype=dtype).to(device).eval()
    eos = model.generation_config.eos_token_id
    if eos is None:
        eos = tokenizer.eos_token_id
    eos_ids = {eos} if isinstance(eos,int) else set(eos or [])
    pad = tokenizer.pad_token_id
    if pad is None:
        pad = tokenizer.eos_token_id
    def infer(messages,max_tokens):
        rendered = tokenizer.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
        inputs = tokenizer(rendered,return_tensors="pt",add_special_tokens=False).to(device)
        count = inputs["input_ids"].shape[1]
        if count+max_tokens > MAX_CONTEXT:
            raise ValueError("Prompt and output exceed the 4096-token experiment context.")
        settings = GenerationConfig(do_sample=False,num_beams=1,max_new_tokens=max_tokens,
                                    eos_token_id=eos,pad_token_id=pad,use_cache=True)
        if device == "cuda":
            torch.cuda.synchronize()
        with torch.inference_mode():
            output = model.generate(**inputs,generation_config=settings)
        if device == "cuda":
            torch.cuda.synchronize()
        ids = output[0,count:].tolist()
        stop = "end_turn" if ids and ids[-1] in eos_ids else ("max_tokens" if len(ids)>=max_tokens else "other")
        return {"text":tokenizer.decode(ids,skip_special_tokens=True),"input_tokens":count,
                "output_tokens":len(ids),"stop_reason":stop}
    return {"model_id":MODEL+"@"+revision,"revision":revision,
            "device":device,"hardware":torch.cuda.get_device_name(0) if device=="cuda" else "CPU",
            "dtype":str(dtype),"torch_version":torch.__version__,"transformers_version":transformers.__version__,
            "infer":infer}


def _label(value):
    if isinstance(value,dict):
        names = {"live_invocation_count":"colab_model_invocation_count",
                 "attempted_model_calls":"attempted_colab_model_calls",
                 "max_live_calls_per_run":"max_colab_calls_per_run",
                 "estimated_model_cost_usd":"estimated_remote_model_cost_usd"}
        result={names.get(k,k):_label(v) for k,v in value.items()}
        if result.get("inference_mode") in ("live","local"):
            result["inference_mode"]="colab_transformers"
        return result
    if isinstance(value,(list,tuple)):
        return [_label(v) for v in value]
    return value


def run_experiment(backend, experiment, output, *, max_calls, fixtures=None,
                   start_case=None,max_cases=None,case_ids=None,repeats=None):
    """Execute one explicit bounded batch. Retain failure evidence, no retries."""
    client = NotebookClient(backend,max_calls)
    output = Path(output)
    if experiment == "smoke":
        if max_calls!=1 or any(v is not None for v in (start_case,max_cases,case_ids,repeats)):
            raise ValueError("Smoke requires one call and no case selection.")
    elif experiment == "classification":
        if (type(start_case) is not int or not 1<=start_case<=30
                or type(max_cases) is not int or not 1<=max_cases<=4
                or start_case+max_cases-1>30 or max_calls<6*max_cases
                or case_ids is not None or repeats is not None):
            raise ValueError("Use a valid case window of 1–4 cases with six calls per case.")
    elif experiment in ("security","stability"):
        if not case_ids or start_case is not None or max_cases is not None:
            raise ValueError("Robustness runs require an explicit case list.")
    else:
        raise ValueError("Unknown experiment.")
    inputs = load_inputs(fixtures or Path(__file__).resolve().parent/"fixtures") if experiment!="smoke" else None
    plan = create_plan(inputs,experiment,case_ids,repeats) if experiment in ("security","stability") else None
    if plan and max_calls<plan["worst_case_model_calls"]:
        raise ValueError("Reserve the full planned maximum request count.")
    meta = {
        "provider":"colab_transformers","model_id":backend["model_id"],"model_revision":backend["revision"],
        "device":backend["device"],"hardware":backend["hardware"],"dtype":backend["dtype"],
        "torch_version":backend["torch_version"],"transformers_version":backend["transformers_version"],
        "synthetic_input":True,"aws_requests":0,"aws_bedrock_invocation_count":0,
        "request_budget":max_calls,"generation_mode":"greedy","context_token_limit":MAX_CONTEXT,
        "output_token_limit_per_request":MAX_OUTPUT,
        "limitations":"Provisional synthetic labels. Colab Qwen results do not measure Bedrock Nova Micro or quantized Ollama performance."
    }
    if inputs:
        meta["fixture_fingerprints"]={k+".json":fingerprint(v) for k,v in inputs.items()}
        meta["fingerprint_format"]="canonical_json_sha256"
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open("x",encoding="utf-8") as f:
        json.dump({**meta,"execution_status":"started","attempted_colab_model_calls":None,
                   "colab_model_invocation_count":None},f)
    try:
        if experiment=="smoke":
            result=run_smoke(client)
        elif experiment=="classification":
            result=evaluate_live(inputs["ground_truth"],inputs["syllabus"],inputs["prompt_dev_examples"],
                                 inputs["veritas_aliases"],client,start_case=start_case,max_cases=max_cases,
                                 max_calls=max_calls)
            result["execution_status"]="completed"
        else:
            result=execute(inputs,plan,client,max_calls)
        result=_label(result)
        result["evaluation_type"]="colab_model_"+experiment
    except Exception as exc:
        result={"evaluation_type":"colab_model_"+experiment,"execution_status":"aborted",
                "error_code":type(exc).__name__,"error":str(exc)}
    report={**result,**meta,"attempted_colab_model_calls":client.attempts,
            "colab_model_invocation_count":client.returned}
    with output.open("w",encoding="utf-8") as f:
        json.dump(report,f,indent=2,ensure_ascii=True)
        f.write("\n")
    return report
