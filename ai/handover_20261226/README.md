# ExamPattern AI — final AI engineering handover

**LABIT | Role 4 — AI Engineering | 26 December 2026 | VERITAS E1**

This is the current handover entry point. Earlier AI reports and checklists
are preserved as historical records. No runtime source, benchmark, fixture,
IAM configuration or deployment is changed by this documentation package.

- [Technical report](technical_report.md): architecture, results and candidate selection.
- [Team integration contract](team_integration.md): actual development interface and proposed team mapping.
- [Release evidence](release_evidence.json): curated aggregate results and developer observations, not raw receipts.
- [PR preparation](pull_request.md): proposed review text and safe staging checklist.
- [Defense guide](defense_guide.md): demonstration and likely questions.

| Item | Status |
|---|---|
| Development code and regression suite | 495 tests passed in developer's Windows checkout |
| Frozen live synthetic comparison | Completed; provisional labels |
| E1 local fixed smoke and package | Passed |
| Separate E1 AWS mock deployment | Developer reported successful direct invocation and expected application result |
| Real-course live release | Not authorized or implemented in deployed candidate |
| Team interface approval / end-to-end integration | Pending |
| PR review, merge and final defense | Pending |

## Reproduce offline

From the repository root, using the same Python environment:

    & $Python -m unittest discover -s ai/tests -q
    & $Python -m ai.final_eval summarize --run-dir $Run
    & $Python -m ai.e1_release_handler --event ai/fixtures/lambda_smoke_event.json --output "ai/results/e1_handover_local_$(Get-Date -Format yyyyMMdd-HHmmss).json"

The summary requires the original final-comparison-v2 run folder with all
batch receipts and plan. Do not substitute a new plan or rerun live batches.
Keep original receipts privately. The local smoke generates scripted
responses only.

Optional offline comparison of saved cloud result to deterministic local
replay; first set $Output to the original e1_cloud_smoke timestamped JSON:

    & $Python -c "import json,sys; from pathlib import Path; from ai.e1_release_handler import process_event; actual=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')); expected=process_event({'schema_version':'0.1','operation':'smoke_test'}); print('Cloud response matches local fixed smoke:',actual==expected); sys.exit(0 if actual==expected else 1)" $Output

If different, preserve original evidence and investigate. This checks saved
response content, not authenticity or the remote ZIP digest. The developer's
package SHA-256 matched locally before upload; remote CodeSha256 was not
independently recorded in the supplied evidence.
