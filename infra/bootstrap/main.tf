# Bootstrap: creates the one S3 bucket that holds Terraform's "state" (its memory of what it built).
#
# Why a separate folder? Terraform needs somewhere to keep its state BEFORE it can build anything,
# and that somewhere is this bucket. So this tiny project runs first, with its state kept in a local
# file (infra/bootstrap/terraform.tfstate, git-ignored). It is run once and then rarely touched.
#
# Why S3 and not a file on your laptop: the state file is the only record of what Terraform owns.
# Losing it means losing track of your infrastructure. A versioned bucket is a few cents a month.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = "us-east-2"

  default_tags {
    tags = {
      Project   = "webwiz-agent-platform"
      ManagedBy = "terraform"
    }
  }
}

variable "state_bucket_name" {
  description = "S3 bucket names are unique across ALL of AWS, so change this if the name is taken."
  type        = string
  default     = "thewebwiz-agent-tfstate-use2"
}

resource "aws_s3_bucket" "state" {
  bucket = var.state_bucket_name

  # Never let a stray "terraform destroy" delete the memory of everything else.
  lifecycle {
    prevent_destroy = true
  }
}

# Keep every old version of the state file, so a bad write can be rolled back.
resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

# State can contain secrets (database passwords, for example): encrypt it, and make it impossible to expose.
resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Old versions pile up slowly; drop them after 90 days to keep the bill at zero.
resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    id     = "expire-old-state-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 90
    }
  }
}

output "state_bucket" {
  value = aws_s3_bucket.state.id
}
