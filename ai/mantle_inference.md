# Amazon Bedrock Mantle inference adapter

## Scope

This development adapter supports GPT-OSS-20B through Mantle Chat Completions
in US East (N. Virginia). It implements the existing
`generate(prompt, system_prompt=..., max_tokens=...)` interface and returns
`GenerationResult` with model ID, usage, latency and termination state.

## Observed live development evidence

The developer reported a successful direct synthetic smoke request through
the Responses API on 26 December 2026. The model selected the expected
Searching topic (T02). The subsequent integrated Method C Responses API
requests did not produce a usable final assistant message. The 128-token
request exhausted its output budget and the draft remained unclassified.

A controlled alternative used Chat Completions, low reasoning effort,
temperature 0, and a 128-token output ceiling. The actual Method C pipeline
classified its synthetic question correctly (T02), using one live request,
544 input tokens and 37 completion tokens. Observed latency was 1,502 ms.
BM25 retrieved Arrays before Searching, and the selected topic was supported
by the versioned syllabus. The result remained a draft with source page 1.
This is a single integration smoke observation, not a classification
accuracy estimate. Raw model reasoning is not included in the report.

## Output and resource controls

- Sign requests with the existing AWS credential chain using SigV4.
- Separate the system and user messages.
- Use low reasoning effort, temperature 0, bounded output tokens and no tools.
- Extract only one completed assistant text choice. Ignore reasoning content,
  refuse malformed choices and withhold labels for incomplete outputs.
- Remove only an exact, single surrounding JSON fence if present.
- Leave schema checks, duplicate key rejection, approved topic validation and
  draft-only enforcement to the existing classifier.
- Bound attempts, with no automatic retries, model switching or mock fallback.
- Preserve the 64-token default for previous classifier callers. The synthetic
  Mantle smoke explicitly requests 128 total completion tokens and records
  that setting.

## Run a fixed synthetic Method C smoke test

The offline regression suite requires no live inference. The explicit live
smoke command uses at most one request following authorization checks and
writes an optional new evidence file. It uses a fixed synthetic question and
the versioned synthetic syllabus; it does not accept private exam documents.

```bash
python -m unittest discover -s ai/tests -q
python -m ai.mantle_smoke --live --profile YOUR_PROFILE --output ai/results/mantle_method_c_smoke.json
```

Synthetic input provenance and actual model inference are tracked separately.

## Limitations

The alternative live request and the Method C result were observed in
developer-provided console output. The permanent adapter uses that request
format and is regression-tested offline. The initial Lambda mock deployment
has not been modified. Deployment permissions, deadline, team contracts,
reproducible comparative evaluation and security experiments remain to be
verified. One successful response is not evidence of sustained availability,
throughput or production readiness.

## Permanent adapter verification (Stage 21 close-out)

Developer console, 26 December 2026: 348 regression tests passed. The
permanent Chat Completions adapter then performed the fixed synthetic Method C
smoke on the developer's Windows machine. HTTP 200; one live request; expected
and selected topic T02; 544 input and 59 completion tokens; 1,452 ms model
latency; finish reason stop; valid output; draft status and source page 1
preserved. The developer reported the Free Plan still active after inference.
No further smoke requests are required merely to repeat this observation.
