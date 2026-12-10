#!/usr/bin/env bash
# Find the public IP of the running Fargate task and call /health and /predict.
set -euo pipefail
CLUSTER=$(terraform -chdir=infra/terraform output -raw ecs_cluster)
SERVICE=$(terraform -chdir=infra/terraform output -raw ecs_service)
TASK=$(aws ecs list-tasks --cluster "$CLUSTER" --service-name "$SERVICE" --desired-status RUNNING --query 'taskArns[0]' --output text)
ENI=$(aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$TASK" \
  --query "tasks[0].attachments[0].details[?name=='networkInterfaceId'].value" --output text)
IP=$(aws ec2 describe-network-interfaces --network-interface-ids "$ENI" --query 'NetworkInterfaces[0].Association.PublicIp' --output text)
echo "API: http://$IP:8080"
curl -sf "http://$IP:8080/health"; echo
curl -sf -X POST "http://$IP:8080/predict" -H 'Content-Type: application/json' -d @scripts/sample_request.json; echo
