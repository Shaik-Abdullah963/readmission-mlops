output "artifacts_bucket" { value = aws_s3_bucket.artifacts.id }
output "pipeline_repository_url" { value = aws_ecr_repository.repo["pipeline"].repository_url }
output "api_repository_url" { value = aws_ecr_repository.repo["api"].repository_url }
output "state_machine_arn" { value = aws_sfn_state_machine.pipeline.arn }
output "ecs_cluster" { value = aws_ecs_cluster.main.name }
output "ecs_service" { value = aws_ecs_service.api.name }
output "model_package_group" { value = aws_sagemaker_model_package_group.readmission.model_package_group_name }
output "audit_trail" { value = aws_cloudtrail.audit.name }
