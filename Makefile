PY ?= .venv/bin/python
REGION ?= us-east-2
TF  = terraform -chdir=infra/terraform
# Images are tagged with the git commit (ECR tags are immutable). Commit before `make deploy`.
TAG ?= $(shell git rev-parse --short=7 HEAD 2>/dev/null)

.PHONY: setup data train evaluate test scan api kfp-up kfp-run kfp-down bootstrap deploy push aws-run smoke destroy

setup:            ## local virtualenv with dev dependencies
	python3 -m venv .venv && $(PY) -m pip install -r requirements-dev.txt "kfp>=2.9"

data:             ## download + clean + patient-grouped split
	PYTHONPATH=src $(PY) -m readmission.prepare --input https://archive.ics.uci.edu/static/public/296/diabetes+130-us+hospitals+for+years+1999-2008.zip --output data/processed

train:
	PYTHONPATH=src $(PY) -m readmission.train --processed data/processed --model-dir artifacts/model

evaluate:
	PYTHONPATH=src $(PY) -m readmission.evaluate --processed data/processed --model-dir artifacts/model --output artifacts/eval

test:
	$(PY) -m pytest -q

scan:             ## same DevSecOps checks as CI
	$(PY) -m bandit -q -r src serving pipelines -ll
	trivy fs --scanners vuln,secret --severity CRITICAL,HIGH --ignore-unfixed --exit-code 1 .
	trivy config --severity CRITICAL,HIGH --exit-code 1 .

api:              ## run the API locally in Docker with the local model
	docker build -f serving/Dockerfile -t readmission-api:local .
	docker run --rm -p 8080:8080 -v "$(PWD)/artifacts/model:/app/model:ro" readmission-api:local

kfp-up:   ; scripts/kfp_local_cluster.sh up
kfp-run:  ; scripts/kfp_local_cluster.sh run
kfp-down: ; scripts/kfp_local_cluster.sh down

bootstrap:        ## one time: state bucket + GitHub OIDC role (GITHUB_REPO=owner/repo)
	terraform -chdir=infra/bootstrap init && terraform -chdir=infra/bootstrap apply -var github_repo=$(GITHUB_REPO)

deploy:           ## TF_STATE_BUCKET=<from make bootstrap>: registries -> push images -> full apply
	@test -n "$(TF_STATE_BUCKET)" || (echo "set TF_STATE_BUCKET" && exit 1)
	@git diff --quiet HEAD || (echo "commit your changes first: images are tagged with the commit SHA" && exit 1)
	$(TF) init -input=false -backend-config="bucket=$(TF_STATE_BUCKET)" -backend-config="region=$(REGION)"
	$(TF) apply -auto-approve -target=aws_ecr_repository.repo -var image_tag=$(TAG)
	$(MAKE) push
	$(TF) apply -var image_tag=$(TAG)

push:             ## build and push both images to ECR, tagged with the commit SHA
	@PIPE=$$($(TF) output -raw pipeline_repository_url); API=$$($(TF) output -raw api_repository_url); \
	aws ecr get-login-password | docker login --username AWS --password-stdin $${API%%/*} && \
	for pair in "pipelines/Dockerfile $$PIPE" "serving/Dockerfile $$API"; do set -- $$pair; \
	  aws ecr describe-images --repository-name $${2##*/} --image-ids imageTag=$(TAG) >/dev/null 2>&1 && { echo "$$2:$(TAG) exists"; continue; }; \
	  docker build --platform linux/amd64 --provenance=false -f $$1 -t $$2:$(TAG) . && docker push $$2:$(TAG) || exit 1; done

aws-run:  ; scripts/aws_run_pipeline.sh
smoke:    ; scripts/aws_smoke_test.sh

destroy:          ## tear everything down (stops all costs)
	$(TF) destroy -var image_tag=$(TAG)
