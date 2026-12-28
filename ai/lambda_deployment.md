# Lambda deployment and local smoke verification

## Local verification

From the repository root:

```bash
python -m unittest discover -s ai/tests -q
python -m ai.lambda_handler --event ai/fixtures/lambda_smoke_event.json --output ai/results/lambda_smoke_local.json
python -m ai.lambda_handler --event ai/fixtures/lambda_segment_event.json --output ai/results/lambda_segment_local.json
python -m ai.build_lambda --output ai/results/veritas_lambda.zip
```

The smoke result contains eight synthetic questions, three labeled drafts,
five records with null topic labels, 12 scripted generation calls, and zero live
model invocations. The segmentation event produces four draft questions
and no generation calls. Tests verify the extracted ZIP artifact independently
of the development directory.

The builder includes only required runtime modules and the fixed synthetic
smoke fixtures. The archive excludes evaluation labels, local outputs,
development tests, virtual environments and credentials. The smoke package
uses standard-library Python; Boto3 is imported only on live inference.
A live deployment should explicitly verify/pin its SDK dependencies and
test the model in the selected runtime.

## Development deployment configuration

| Setting | Development smoke configuration |
| --- | --- |
| Function name | exampattern-member4-ai-dev |
| Runtime | Python 3.14 |
| Architecture | x86_64 |
| Handler | ai.lambda_handler.lambda_handler |
| Memory | 128 MB |
| Timeout | 15 seconds |
| Environment | AI_ENABLE_LIVE=false |
| Invocation | Direct synchronous invoke |
| Trigger / function URL | None |
| Execution role | Dedicated, approved Lambda role with basic logging permissions |

AWS Lambda's execution role must trust the Lambda service and grant only
the required permissions. The smoke function does not require Bedrock
permissions, database access or S3 access. Obtain the approved execution
role ARN from the infrastructure owner, or use a dedicated basic logging
role in your authorized development account. Never reuse an interactive
administrator role as the function execution role. No automatic deployment,
role creation, public URL or event source is included in this package.

After verifying account and region, deploy a new function using the ZIP
artifact, after checking that its selected name does not already exist.
Do not overwrite another team member's function. Invoke the fixed
`lambda_smoke_event.json` once and inspect both invocation metadata and
the response's `ok` field. Record observed execution duration, memory,
request identifier and inference provenance from the actual deployment.
A Lambda transport success does not establish that the application accepted
the event.

The smoke deployment can create CloudWatch Logs and incur usage; apply an
appropriate short retention period with the infrastructure owner's approval.
Remove unused development resources only after the team confirms they are
no longer needed. Do not configure provisioned concurrency or public triggers
for the smoke test.

## Live inference configuration (future integration)

Live classification remains disabled in the smoke deployment. Enable it
only after approved Bedrock invocation is verified, execution role
permissions are scoped to the selected model/inference profile and the
team's contract is confirmed. Choose a timeout consistent with the
bounded call budget (at least 112 seconds of remaining time for three
calls under the handler's conservative deadline rule), and monitor usage.
Do not pass credentials or client-selected model configuration in events.

References:

- [Python Lambda runtimes](https://docs.aws.amazon.com/lambda/latest/dg/lambda-python.html)
- [Lambda ZIP packages](https://docs.aws.amazon.com/lambda/latest/dg/python-package.html)
- [Lambda execution roles](https://docs.aws.amazon.com/lambda/latest/dg/lambda-intro-execution-role.html)
- [Lambda create-function CLI](https://docs.aws.amazon.com/cli/latest/reference/lambda/create-function.html)
- [CloudWatch logging](https://docs.aws.amazon.com/lambda/latest/dg/monitoring-cloudwatchlogs.html)

## Observed development smoke execution

On 26 December 2026, the developer reported a successful direct invocation
(HTTP 200 and application `ok: true`) of the fixed synthetic smoke event.
The AWS REPORT line recorded 51.21 ms duration, 196 ms billed duration,
144.08 ms initialization and 38 MB maximum memory use out of 128 MB.
There were three classified drafts, two controller-status unclassified
records, one invalid output, one injection-review skip and one no-evidence
skip. Twelve scripted generations and zero live model invocations occurred.
This is one development observation and excludes actual Bedrock latency.
See [technical report](technical_report.md) and [handover checklist](handover_checklist.md).
