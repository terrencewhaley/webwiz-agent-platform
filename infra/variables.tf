variable "region" {
  description = "Everything lives in one Region: us-east-2 (Ohio), per the project rules."
  type        = string
  default     = "us-east-2"
}

variable "project" {
  description = "Prefix used in resource names."
  type        = string
  default     = "webwiz-agent"
}
