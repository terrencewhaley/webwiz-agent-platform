# YOUR TURN (2 of 3): the ECR repository that stores our Docker images.
#
# What it is: ECR is a private Docker Hub inside your AWS account. GitHub Actions will `docker push`
# the built image here, and ECS will pull it from here to start the container.
#
# What to write:
#   aws_ecr_repository         name "webwiz-agent-api"; turn on scan_on_push (free basic vulnerability
#                              scan); image_tag_mutability = "IMMUTABLE" (a tag can never be silently
#                              replaced, so "what is running?" always has one answer)
#   aws_ecr_lifecycle_policy   keep only the last ~10 images: old ones cost $0.10 per GB-month forever
#
# Check your work:  terraform fmt && terraform validate && terraform plan
