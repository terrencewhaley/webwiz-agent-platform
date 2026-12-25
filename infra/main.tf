# The main infrastructure for the Web Wiz agent platform (Milestone 5), in us-east-2.
#
# File map (one topic per file, so each is short enough to read in a sitting):
#   main.tf       this file: Terraform and provider settings, plus lookups of things AWS already has
#   variables.tf  the few settings you may want to change
#   outputs.tf    values printed after `terraform apply`
#   s3.tf         YOURS: the bucket for clients' uploaded documents
#   ecr.tf        YOURS: the repository that stores our Docker images
#   secrets.tf    YOURS: the empty "shells" that hold API keys (you fill in the values in the AWS console)
#   (later)       network, database, load balancer, ECS service, IAM, CI/CD, budget alert, email

terraform {
  required_version = ">= 1.10" # 1.10 added native S3 state locking (no DynamoDB table needed)

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # State lives in the bucket created by infra/bootstrap. The bucket name is NOT written here: it
  # comes from a git-ignored file, so it stays out of the public repo.
  #   terraform init -backend-config=backend.hcl      (copy backend.hcl.example to backend.hcl)
  backend "s3" {}
}

provider "aws" {
  region = var.region

  # Every resource we create gets these tags, so the AWS bill can be filtered by project.
  default_tags {
    tags = {
      Project   = "webwiz-agent-platform"
      ManagedBy = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

# The account's default VPC (a private network AWS creates for you) and its subnets. Using it
# avoids building a network from scratch, and a public-subnet task needs no NAT gateway ($32/month).
data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}
