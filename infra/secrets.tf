# YOUR TURN (3 of 3): Secrets Manager "shells" for the keys the app needs in production.
#
# What it is: a locked safe in AWS. ECS reads the values and hands them to the container as
# environment variables at start. The values NEVER appear in Terraform, git, or chat: you create the
# shell here, then paste the real value yourself in the AWS console (Secrets Manager > Store a new
# secret value). That is why they are called "shells".
#
# What to write: aws_secretsmanager_secret (NOT aws_secretsmanager_secret_version, which would put
# the value in your Terraform state). Two secrets, $0.40/month each:
#   "webwiz/agent/prod/app"   one JSON secret holding ADMIN_API_KEY, ANTHROPIC_API_KEY, OPENAI_API_KEY
#   (the database password gets its own secret later, created and rotated by RDS itself)
#
# Also set a short recovery_window_in_days (7 is plenty): it is how long a deleted secret lingers.
#
# Check your work:  terraform fmt && terraform validate && terraform plan
