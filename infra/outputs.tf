# Values worth printing after `terraform apply` are added here as resources are added.
output "account_id" {
  value = data.aws_caller_identity.current.account_id
}
