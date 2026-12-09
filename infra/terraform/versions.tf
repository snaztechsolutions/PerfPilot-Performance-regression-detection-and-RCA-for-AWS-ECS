terraform {
  required_version = ">= 1.5"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Team me kaam kar rahe hain to state ko S3 me rakhein.
  # Warna state local rehti hai aur doosri machine par kaam nahi karegi.
  #
  # backend "s3" {
  #   bucket = "my-tfstate-bucket"
  #   key    = "perf-pipeline/terraform.tfstate"
  #   region = "us-east-1"
  # }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "perf-pipeline"
      ManagedBy = "terraform"
    }
  }
}
