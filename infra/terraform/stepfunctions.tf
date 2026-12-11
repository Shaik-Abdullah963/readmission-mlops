resource "aws_iam_role" "sfn" {
  name = "${local.name}-pipeline-sfn"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "states.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

locals {
  sm_arn = "arn:${data.aws_partition.current.partition}:sagemaker:${var.region}:${local.account_id}"
}

resource "aws_iam_role_policy" "sfn" {
  role = aws_iam_role.sfn.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "SageMakerJobs"
        Effect = "Allow"
        Action = ["sagemaker:CreateProcessingJob", "sagemaker:DescribeProcessingJob", "sagemaker:StopProcessingJob",
        "sagemaker:CreateTrainingJob", "sagemaker:DescribeTrainingJob", "sagemaker:StopTrainingJob", "sagemaker:AddTags"]
        Resource = ["${local.sm_arn}:processing-job/rdm-*", "${local.sm_arn}:training-job/rdm-*"]
      },
      {
        Sid      = "ModelRegistry"
        Effect   = "Allow"
        Action   = ["sagemaker:CreateModelPackage", "sagemaker:DescribeModelPackage"]
        Resource = ["${local.sm_arn}:model-package-group/${aws_sagemaker_model_package_group.readmission.model_package_group_name}", "${local.sm_arn}:model-package/${aws_sagemaker_model_package_group.readmission.model_package_group_name}/*"]
      },
      {
        Sid      = "ValidateServingImage"
        Effect   = "Allow"
        Action   = ["ecr:BatchGetImage", "ecr:DescribeImages", "ecr:GetDownloadUrlForLayer"]
        Resource = aws_ecr_repository.repo["api"].arn
      },
      {
        Sid       = "PassSageMakerRole"
        Effect    = "Allow"
        Action    = "iam:PassRole"
        Resource  = aws_iam_role.sagemaker.arn
        Condition = { StringEquals = { "iam:PassedToService" = "sagemaker.amazonaws.com" } }
      },
      {
        Sid    = "SyncIntegrationEventRules"
        Effect = "Allow"
        Action = ["events:PutTargets", "events:PutRule", "events:DescribeRule"]
        Resource = [
          "arn:${data.aws_partition.current.partition}:events:${var.region}:${local.account_id}:rule/StepFunctionsGetEventsForSageMakerTrainingJobsRule",
          "arn:${data.aws_partition.current.partition}:events:${var.region}:${local.account_id}:rule/StepFunctionsGetEventsForSageMakerProcessingJobsRule",
        ]
      },
      {
        Sid      = "ArtifactsReadAndPromote"
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject"]
        Resource = "${aws_s3_bucket.artifacts.arn}/*"
      },
      {
        Sid      = "DeployService"
        Effect   = "Allow"
        Action   = ["ecs:UpdateService", "ecs:DescribeServices"]
        Resource = aws_ecs_service.api.id
      },
      {
        Sid    = "ExecutionLogging"
        Effect = "Allow"
        Action = ["logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery", "logs:DeleteLogDelivery",
        "logs:ListLogDeliveries", "logs:PutResourcePolicy", "logs:DescribeResourcePolicies", "logs:DescribeLogGroups"]
        Resource = "*"
      },
    ]
  })
}

resource "aws_cloudwatch_log_group" "sfn" {
  name              = "/aws/vendedlogs/states/${local.name}-pipeline"
  retention_in_days = 30
}

resource "aws_sfn_state_machine" "pipeline" {
  name     = "${local.name}-pipeline"
  role_arn = aws_iam_role.sfn.arn
  definition = templatefile("${path.module}/state_machine.asl.json.tftpl", {
    sagemaker_role_arn       = aws_iam_role.sagemaker.arn
    pipeline_image           = local.pipeline_image
    api_image                = local.api_image
    bucket                   = aws_s3_bucket.artifacts.id
    data_url                 = var.data_url
    processing_instance_type = var.processing_instance_type
    training_job_type        = var.training_job_type
    training_instance_type   = var.training_instance_type
    min_auc                  = tostring(var.min_auc)
    model_package_group      = aws_sagemaker_model_package_group.readmission.model_package_group_name
    ecs_cluster              = aws_ecs_cluster.main.name
    ecs_service              = aws_ecs_service.api.name
  })
  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.sfn.arn}:*"
    include_execution_data = true
    level                  = "ALL"
  }
  depends_on = [aws_iam_role_policy.sfn]
}
