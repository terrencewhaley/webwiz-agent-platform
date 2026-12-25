# YOUR TURN (1 of 3): the S3 bucket for clients' uploaded documents (PDFs and text files).
#
# What it is: S3 is AWS's file storage, like a folder on a server that never fills up and costs
# cents. Our app's `STORAGE_BACKEND=s3` saves each uploaded file here (locally it saves to ./local_storage).
#
# What to write (resource types to look up in the Terraform AWS provider docs):
#   aws_s3_bucket                                   the bucket itself
#   aws_s3_bucket_public_access_block               all four "block" settings = true
#   aws_s3_bucket_versioning                        keep old versions (a deleted upload is recoverable)
#   aws_s3_bucket_server_side_encryption_configuration   AES256 is fine and free
#
# Rules from the project: a name like "webwiz-agent-sources-prod" (names are global: add a suffix if
# it is taken), nothing public, no ACLs. Anything private about a client's documents is a critical failure.
#
# Check your work:  terraform fmt && terraform validate && terraform plan
