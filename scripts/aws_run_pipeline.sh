#!/usr/bin/env bash
# Start a Step Functions execution of the training pipeline and wait for it to finish.
set -euo pipefail
ARN=$(terraform -chdir=infra/terraform output -raw state_machine_arn)
NAME="run-$(date -u +%Y%m%d-%H%M%S)"
EXEC=$(aws stepfunctions start-execution --state-machine-arn "$ARN" --name "$NAME" --query executionArn --output text)
echo "started $NAME"
while true; do
  STATUS=$(aws stepfunctions describe-execution --execution-arn "$EXEC" --query status --output text)
  echo "$(date +%H:%M:%S) $STATUS"
  [ "$STATUS" != "RUNNING" ] && break
  sleep 30
done
BUCKET=$(terraform -chdir=infra/terraform output -raw artifacts_bucket)
aws s3 cp "s3://$BUCKET/runs/$NAME/evaluation/evaluation.json" - 2>/dev/null || true
[ "$STATUS" = "SUCCEEDED" ]
