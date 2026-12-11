variable "region" {
  description = "Deployment region (new AWS accounts may be limited to a single home region)"
  type        = string
  default     = "us-east-2"
}

variable "processing_instance_type" {
  description = "SageMaker Processing instance type (prepare, evaluate, and train when training_job_type = processing)"
  type        = string
  default     = "ml.t3.large"
}

variable "training_job_type" {
  description = "SageMaker job type for the training step: processing (new AWS accounts have a Training quota of 0) or training"
  type        = string
  default     = "processing"
  validation {
    condition     = contains(["processing", "training"], var.training_job_type)
    error_message = "training_job_type must be \"processing\" or \"training\"."
  }
}

variable "training_instance_type" {
  description = "SageMaker Training instance type (used when training_job_type = training)"
  type        = string
  default     = "ml.m5.large"
}

variable "min_auc" {
  description = "Quality gate: minimum test ROC AUC required to register and deploy a model"
  type        = number
  default     = 0.65
}

variable "data_url" {
  description = "Public, de-identified UCI Diabetes 130-US Hospitals dataset"
  type        = string
  default     = "https://archive.ics.uci.edu/static/public/296/diabetes+130-us+hospitals+for+years+1999-2008.zip"
}

variable "image_tag" {
  description = "Git commit SHA the pipeline and API images were built from (ECR tags are immutable)"
  type        = string
}

variable "api_allowed_cidr" {
  description = "CIDR allowed to call the API on port 8080 (set to your IP/32)"
  type        = string
  default     = "0.0.0.0/0"
}

variable "alarm_email" {
  description = "Optional email for CloudWatch alarm notifications (confirm the SNS subscription email)"
  type        = string
  default     = ""
}
