#!/usr/bin/env bash
# Create a local Kubernetes cluster (kind) with Kubeflow Pipelines and run the training pipeline on it.
#   scripts/kfp_local_cluster.sh up      # cluster + KFP + images
#   scripts/kfp_local_cluster.sh run     # port-forward UI and submit the pipeline (waits for completion)
#   scripts/kfp_local_cluster.sh down    # delete the cluster
set -euo pipefail
CLUSTER=readmission-kfp
KFP_VERSION=${KFP_VERSION:-2.18.3}
# SeaweedFS 4.x (KFP's default artifact store) intermittently panics with "failed to obtain initial entropy"
# on some Docker runtimes (Go 1.24+ crypto). 3.85 starts reliably and is API-compatible for KFP.
SEAWEEDFS_IMAGE=${SEAWEEDFS_IMAGE:-chrislusf/seaweedfs:3.85}
PY=${PY:-.venv/bin/python}

case "${1:-}" in
  up)
    kind create cluster --name "$CLUSTER"
    kubectl apply -k "github.com/kubeflow/pipelines/manifests/kustomize/cluster-scoped-resources?ref=$KFP_VERSION"
    kubectl wait --for condition=established --timeout=120s crd/applications.app.k8s.io
    kubectl apply -k "github.com/kubeflow/pipelines/manifests/kustomize/env/platform-agnostic?ref=$KFP_VERSION"
    docker pull -q "$SEAWEEDFS_IMAGE" && kind load docker-image "$SEAWEEDFS_IMAGE" --name "$CLUSTER"
    kubectl -n kubeflow set image deploy/seaweedfs seaweedfs="$SEAWEEDFS_IMAGE"
    docker build -f pipelines/Dockerfile -t readmission-pipeline:local .
    kind load docker-image readmission-pipeline:local --name "$CLUSTER"
    kubectl -n kubeflow wait --for=condition=Available deployment --all --timeout=900s
    ;;
  run)
    kubectl -n kubeflow port-forward svc/ml-pipeline-ui 8080:80 >/dev/null 2>&1 &
    PF=$!; trap 'kill $PF' EXIT
    until curl -sf -o /dev/null localhost:8080/apis/v2beta1/healthz; do sleep 1; done
    "$PY" pipelines/kubeflow/pipeline.py --submit http://localhost:8080 --wait
    ;;
  down)
    kind delete cluster --name "$CLUSTER"
    ;;
  *) echo "usage: $0 up|run|down"; exit 1 ;;
esac
