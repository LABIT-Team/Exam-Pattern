# AI engineering — handover and acceptance checklist

This checklist separates completed development evidence from production
acceptance. It does not authorize deployment changes or merging.

## Reproduce the development milestone

From the repository root with the configured Python environment:

```bash
python -m ai.verify_release --output ai/results/release_verification.json
```

The verifier runs the complete unittest suite, fixed segmentation and
VERITAS smoke events, actual held-out retrieval, and scripted security
replay. It checks expected results and inference provenance without
invoking AWS. To compare the existing local copy of the cloud response
and the previously deployed archive, run:

```bash
python -m ai.verify_release --cloud-response ai/results/lambda_smoke_cloud.json --deployed-zip ai/results/veritas_lambda.zip --expected-zip-sha256 b5da546bdf12e1e314c6dea0dbc12dc4d66476ad5b3beb18d273df9e631c284e --output ai/results/release_verification.json
```

The digest is specific to the observed deployment artifact. All packaged
members must match the current runtime sources byte for byte. The smoke
comparison checks the complete saved deterministic response against local
execution, but does not authenticate the source of the saved response.
Check the CLI exit status and inspect the report. A failed command writes
no new success report; an older report must not be mistaken for current
evidence. Preserve original deployment evidence and investigate any
mismatch before proceeding. No new invocation is required for this check.

## Development acceptance evidence

- [x] Question and subquestion segmentation with source-page provenance.
- [x] Structured syllabus classification adapters A–D implemented.
- [x] Output validation, review flags and draft-only behavior.
- [x] Scripted prompt-security and VERITAS decision-path verification.
- [x] Deterministic held-out lexical retrieval measurement.
- [x] Comparative live-evaluation harness with bounded calls.
- [x] Reference regression suite verified locally (236 tests).
- [x] Allowlisted Lambda package and successful synthetic cloud invocation
  observed in developer CLI logs.
- [ ] Reproduce complete release verification in the target checkout,
  comparing its saved cloud response and deployment archive.
- [ ] Team review of branch changes, documentation and recorded limitations.

## Production acceptance dependencies

| Owner | Required confirmation |
| --- | --- |
| Role 1 — infrastructure/security | Deployment identity, target region, approved execution permissions, inference availability, log policy and runtime configuration |
| Role 2 — backend/data | Versioned approved syllabus, authenticated course scope, draft storage, error handling and review/publish enforcement |
| Role 3 — PDF processing | Ordered page text, stable paper/course identifiers, extraction failures and representative authorized OCR samples |
| Role 4 — AI engineering | Live model connectivity, independent label review, representative evaluation, bounded model usage and integration verification |
| Role 5 — instructor interface | Display source evidence, review flags, null topics and instructor corrections |
| Role 6 — analytics/student interface | Consume only approved, published question records; never treat draft output as historical evidence |

Do not enable live inference until the infrastructure and backend owners
confirm the configuration and the model has demonstrated usable access.
A successful mock smoke invocation does not meet this production gate.

## Review package

Review the changes under `ai/` against Issue #6 and the shared contracts.
Include run steps, regression counts, measured retrieval results,
synthetic smoke provenance, and known limitations in the pull request.
Keep generated local artifacts under `ai/results/` out of the commit,
and exclude credentials, private examination documents and account
identifiers. Do not change shared contracts without review. Request peer
review before merging. Do not describe the complete team system as
production-ready on the basis of this development milestone.
