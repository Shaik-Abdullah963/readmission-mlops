# Hospital Readmission MLOps Pipeline on AWS

End-to-end MLOps project that predicts **30-day hospital readmission** for diabetic patients. The same model code
runs in three places:

| Where | Orchestration | Training / evaluation | Registry | Serving |
|---|---|---|---|---|
| **AWS** | AWS Step Functions | SageMaker Processing jobs (Training job optional) | SageMaker Model Registry | FastAPI on Amazon ECS Fargate |
| **Kubernetes (local)** | Kubeflow Pipelines v2 on `kind` | Containerized KFP steps | Versioned registry artifact | — |
| **Laptop** | `make` | Python modules | — | FastAPI in Docker |

Infrastructure is Terraform. CI/CD and DevSecOps run in GitHub Actions: pytest, Bandit, Trivy, OIDC deploys.
Audit logging uses CloudTrail, and monitoring uses CloudWatch.

> **Data:** the public, de-identified [UCI Diabetes 130-US Hospitals (1999–2008)](https://archive.ics.uci.edu/dataset/296)
> dataset: 101,766 encounters. It contains no PHI.

## Architecture (AWS)

```
GitHub Actions ──OIDC──► Terraform apply ──► ECR (immutable, scan-on-push) · S3 · IAM · Step Functions · ECS · CloudTrail
                                    │
         Step Functions state machine (readmission-pipeline)
  ┌───────────────┐   ┌──────────────┐   ┌───────────────┐   ┌─────────────┐   ┌────────────┐   ┌─────────┐   ┌──────────────┐
  │ PrepareData   │──►│ TrainModel   │──►│ EvaluateModel │──►│ QualityGate │──►│ Register   │──►│ Promote │──►│ DeployToECS  │
  │ SM Processing │   │ SM Processing│   │ SM Processing │   │ AUC ≥ 0.65? │   │ SM Model   │   │ S3 copy │   │ Fargate roll │
  └───────────────┘   └──────────────┘   └───────────────┘   └──────┬──────┘   │ Registry   │   └─────────┘   └──────────────┘
                                                                    └─ no ──► Fail (alarm)
  CloudWatch: SageMaker metrics · API p95 latency alarm · pipeline-failure alarm      CloudTrail: API calls + model-artifact access
```

## Results

Results from the local, Kubeflow and AWS runs. All three give the same numbers, because the patient-grouped split
is seeded.

| | Rows | Positive rate |
|---|---|---|
| Raw encounters | 101,766 | |
| After cleaning (expired/hospice removed) | 99,340 | 11.4% readmitted < 30 days |
| Train / validation / test | 69,613 / 14,868 / 14,859 | patient overlap between splits: **0** |

| Model | Validation ROC AUC | Validation PR AUC |
|---|---|---|
| Logistic regression (baseline) | 0.668 | 0.222 |
| **Histogram gradient boosting (selected)** | **0.670** | **0.230** |

**Held-out test:** ROC AUC **0.680**, PR AUC 0.237 (base rate 0.113), Brier score 0.216.

30-day readmission is hard to predict from administrative encounter data alone, so the result is modest. The
gradient-boosting model beats the logistic-regression baseline, and the quality gate is set at 0.65.

## AWS run

The full pipeline ran on AWS (us-east-2) on December 11, 2026, in 7 min 44 s, from commit `e09a042`. The stack was
torn down afterwards to stop costs, and `make deploy` recreates it.

![Step Functions execution with every step succeeded](docs/aws-run/screenshots/1-step-functions.png)

| Step | Result |
|---|---|
| Prepare, train, evaluate | 3 SageMaker Processing jobs on `ml.t3.large`, all completed |
| Quality gate | Test ROC AUC 0.680 ≥ 0.65: passed |
| Model Registry | Version 1, approved |
| ECS Fargate | 1/1 tasks running; `/health` and `/predict` smoke test passed |

<details><summary>SageMaker and ECS screenshots</summary>

![SageMaker Processing jobs completed](docs/aws-run/screenshots/2-sagemaker-jobs.png)
![ECS service running one Fargate task](docs/aws-run/screenshots/3-ecs-service.png)
</details>

Run records (step timings, job details, evaluation report, training log) are in [`docs/aws-run/`](docs/aws-run/).

## Design decisions

- **Patient-grouped splits** (`GroupShuffleSplit` on `patient_nbr`). The same patient never appears in both
  train and test. A random row split would leak and inflate the AUC.
- **Clinically impossible labels are removed.** Encounters that ended in death or hospice discharge can't be
  readmitted, so they are dropped.
- **One feature module** (`src/readmission/features.py`) is shared by training, evaluation and the API. This
  keeps training and serving consistent.
- **Configurable training backend.** New AWS accounts start with a SageMaker Training quota of 0, so the
  training step runs as a Processing job by default. With the quota in place, `training_job_type = "training"`
  switches it to a SageMaker Training job. Both write the model to the same S3 path, so later steps don't change.
- **Quality gate before registration.** Step Functions reads `evaluation.json` and only registers and deploys
  a model whose test AUC clears the threshold.
- **Immutable, commit-tagged images.** Every deployed API or pipeline version traces back to a git SHA.
- **Least-privilege IAM.**
  - The SageMaker role can access only this project's bucket and ECR repository.
  - The ECS task role can read only `models/approved/*`.
  - The Step Functions role can start only `rdm-*` jobs.
- **Drift monitoring.** `readmission.drift` computes a Population Stability Index (PSI) per numeric feature
  against the training data, so a scheduled job can trigger retraining.

## Repository layout

```
src/readmission/      prepare.py · features.py · train.py · evaluate.py · register.py · drift.py
serving/              FastAPI app + Dockerfile (non-root)
pipelines/kubeflow/   KFP v2 pipeline (prepare → train → evaluate → quality gate → register)
pipelines/sagemaker/  SageMaker training entry point
pipelines/Dockerfile  image used by both SageMaker jobs and Kubeflow steps
infra/bootstrap/      Terraform state bucket + GitHub OIDC deploy role (one time)
infra/terraform/      S3, ECR, IAM, SageMaker Model Registry, Step Functions, ECS Fargate, CloudWatch, CloudTrail
.github/workflows/    ci.yml (tests + DevSecOps) · deploy.yml (OIDC → Terraform → ECR → pipeline run)
tests/                feature, drift, and API tests
```

## Run it

### 1. Locally (about 2 minutes)
```bash
make setup data train evaluate test
make api   # then: curl -X POST localhost:8080/predict -H 'Content-Type: application/json' -d @scripts/sample_request.json
```

### 2. Kubeflow Pipelines on a local Kubernetes cluster
Needs Docker, `kind` and `kubectl`.
```bash
make kfp-up    # kind cluster + Kubeflow Pipelines 2.18 + step image (~10 min first time)
make kfp-run   # submits the pipeline and waits; UI at http://localhost:8080 while it runs
make kfp-down
```

### 3. AWS
Needs an AWS account, `awscli` and `terraform`. The cost is a few dollars, as long as you destroy everything
afterwards.
```bash
make bootstrap GITHUB_REPO=<owner>/readmission-mlops      # prints tf_state_bucket and github_deploy_role_arn
make deploy TF_STATE_BUCKET=<tf_state_bucket>              # registries → push images → full apply
make aws-run                                               # Step Functions execution; prints evaluation.json
make smoke                                                 # calls /health and /predict on the Fargate task
make destroy                                               # removes everything
```
The same flow can run from GitHub Actions instead (**Deploy** workflow). For that, set these repository
variables: `AWS_ROLE_ARN`, `AWS_REGION` and `TF_STATE_BUCKET`.

## Security notes

CI fails the build on any of these:
- Bandit findings of medium severity or higher.
- Trivy findings for vulnerable dependencies, secrets, Terraform/Dockerfile misconfiguration, and **fixable
  HIGH/CRITICAL CVEs in both images**.

The image scan caught OpenSSL and glibc CVEs in the base image. Both Dockerfiles now apply Debian security
updates.

Accepted trade-offs, listed in `.trivyignore`, were made for cost on a demo account:
- SSE-S3 and AWS-managed keys instead of customer-managed KMS keys.
- A public IP on the Fargate task, with ingress restricted by `api_allowed_cidr`, instead of an ALB plus NAT
  gateway.
- The pipeline image runs as root, because the SageMaker and KFP volume mounts require it. The API image is
  non-root.
- The GitHub deploy role is trusted only from this repository's `main` branch.

## Known issues handled

The default SeaweedFS 4.x artifact store in Kubeflow Pipelines 2.18 sometimes panics with
`fips140/drbg: failed to obtain initial entropy` on some Docker runtimes. `scripts/kfp_local_cluster.sh` pins
SeaweedFS 3.85, which starts reliably.
