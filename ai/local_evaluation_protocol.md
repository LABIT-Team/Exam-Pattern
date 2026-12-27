# Optional Local Model Evaluation — Stage 14

## Scope

This research runner allows comparative evaluation of the existing A–D
architecture against an installed Qwen2.5 language model through Ollama.
It uses the same synthetic syllabus, development examples, held-out
questions, retrieval logic, verification controller and output validator.
The Bedrock adapter and deployed Lambda remain unchanged. Local inference
is not evidence of Amazon Bedrock availability or Nova Micro performance.

Only the explicit installed model tags qwen2.5:1.5b and qwen2.5:3b are
supported by the runner. Select one model before the pilot; retain its
tag, digest, Ollama version, configuration, and fixture fingerprints over
all compared methods. Do not combine results from different model versions.

## Runtime configuration

Use Ollama locally with cloud features disabled and the server bound to
127.0.0.1:11434. Installation and model acquisition are separate from this
runner. The adapter uses the Python standard library, ignores environment
HTTP proxies, does not follow redirects, and checks installed-model metadata.
The application neither creates AWS clients nor calls cloud endpoints.

Generation uses the existing system and user prompts, temperature zero,
a 4096-token context and a maximum of 64 output tokens. No additional
JSON decoding constraint is applied; structured responses are validated
by the existing strict output rules. Context-window and model capability
differences are potential limitations. Token metrics are local runtime
reports, and latency includes the loopback request and local execution.

## Installation and verification

After installing Ollama from its official Windows download, disable cloud
features according to the local runtime instructions and pull one supported
model. The smaller model is suitable for a low-resource pilot; the larger
model requires more memory and model storage.

Reference commands from the repository root:

```bash
ollama pull qwen2.5:1.5b
python -m unittest discover -s ai/tests -q
python -m ai.local_evaluation --experiment smoke --model qwen2.5:1.5b --max-calls 1 --output ai/results/local_smoke.json
```

Confirm the recorded model digest, actual model response, output validity,
classification decision, and local invocation count. A wrong valid label
is an experimental outcome, not justification to silently repeat the test.

## Controlled evaluation (after the smoke test)

The first classification pilot uses one held-out question and all four
methods, with at most six generation requests.

```bash
python -m ai.local_evaluation --experiment classification --model qwen2.5:1.5b --start-case 1 --max-cases 1 --max-calls 6 --output ai/results/local_classification_01.json
```

Full classification evaluation proceeds in disjoint case windows of up to
four cases, at most 24 generations per batch. The separate robustness
runner retains the five security comparison arms and the preselected
stability cases and repeat counts.

```bash
python -m ai.local_evaluation --experiment security --model qwen2.5:1.5b --case-ids SEC-011 SEC-013 --max-calls 14 --output ai/results/local_security_01.json
python -m ai.local_evaluation --experiment stability --model qwen2.5:1.5b --case-ids EVAL-004 --repeats 3 --max-calls 18 --output ai/results/local_stability_01.json
```

These commands require a locally installed model and execute real local
inference. No automatic AWS retry or other provider substitution occurs.
A failed or interrupted run is not a completed comparison. Use unique
output paths and retain prior evidence. The selected label set remains
provisional pending a second reviewer. Do not tune prompts based on observed
held-out errors or present the purposive synthetic subset as representative.

## Evidence and limitations

The 301-test reference suite contains 16 new local-runner tests using
transport doubles, in addition to the previous 285 tests. Those tests
validate the software interface, accounting, model-identity checks,
bounded requests and shared evaluation paths. No actual model weights
were downloaded or executed in the reference test environment. Actual
local classification accuracy, robustness and latency remain pending.

Local reports label requests as local model invocations and record zero
AWS requests. The previous development Lambda demonstration remains an
independent mock-based cloud execution result. Live AWS inference and
production integration are separate acceptance requirements.
