"""Register an approved model version.

In AWS this is done by Step Functions calling SageMaker CreateModelPackage (Model Registry). For the Kubeflow /
local pipeline, this writes an immutable, versioned registry entry: model files + metadata + evaluation.

    python -m readmission.register --model-dir artifacts/model --evaluation artifacts/eval/evaluation.json \
        --registry artifacts/registry
"""
from __future__ import annotations

import argparse
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--model-dir", required=True)
    p.add_argument("--evaluation", required=True)
    p.add_argument("--registry", required=True)
    p.add_argument("--approval-status", default="PendingManualApproval",
                   choices=["PendingManualApproval", "Approved"])
    a = p.parse_args(argv)

    eval_path = Path(a.evaluation)
    if eval_path.is_dir():  # a pipeline artifact directory containing evaluation.json
        eval_path = eval_path / "evaluation.json"
    evaluation = json.loads(eval_path.read_text())
    if not evaluation.get("passed"):
        raise SystemExit("refusing to register: model did not pass the evaluation gate")

    registry = Path(a.registry)
    registry.mkdir(parents=True, exist_ok=True)
    version = 1 + max((int(d.name.removeprefix("v")) for d in registry.glob("v*") if d.name[1:].isdigit()),
                      default=0)
    dest = registry / f"v{version}"
    shutil.copytree(a.model_dir, dest)
    entry = {
        "model_package_version": version,
        "approval_status": a.approval_status,
        "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "metrics": {k: evaluation[k] for k in ("test_roc_auc", "test_pr_auc", "test_brier")},
    }
    (dest / "registry_entry.json").write_text(json.dumps(entry, indent=2))
    print(json.dumps(entry, indent=2))


if __name__ == "__main__":
    main()
