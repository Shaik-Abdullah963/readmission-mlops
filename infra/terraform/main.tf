terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
  # Remote state in S3 with native locking. Bucket comes from infra/bootstrap:
  #   terraform init -backend-config="bucket=<state bucket>" -backend-config="region=us-east-1"
  backend "s3" {
    key          = "readmission-mlops/terraform.tfstate"
    use_lockfile = true
    encrypt      = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "readmission-mlops", managed_by = "terraform" }
  }
}

data "aws_caller_identity" "current" {}
data "aws_partition" "current" {}

locals {
  name       = "readmission"
  account_id = data.aws_caller_identity.current.account_id
  bucket     = "${local.name}-mlops-${local.account_id}-${var.region}"
}
