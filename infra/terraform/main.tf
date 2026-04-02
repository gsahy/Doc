# OBIS Platform — AWS Infrastructure (Terraform)
# 对应白皮书 Section 8.1: SaaS / On-Prem / Hybrid 部署

terraform {
  required_version = ">= 1.7"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.40"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.27"
    }
  }

  backend "s3" {
    bucket = "obis-terraform-state"
    key    = "prod/terraform.tfstate"
    region = "us-east-1"
    # 生产：启用 DynamoDB 锁
    # dynamodb_table = "obis-terraform-locks"
    # encrypt        = true
  }
}

provider "aws" {
  region = var.aws_region
}

# ── 变量 ──────────────────────────────────────────────

variable "aws_region"    { default = "us-east-1" }
variable "environment"   { default = "prod" }
variable "vpc_cidr"      { default = "10.0.0.0/16" }
variable "db_password"   { sensitive = true }
variable "hsm_pin"       { sensitive = true }

locals {
  name_prefix = "obis-${var.environment}"
  common_tags = {
    Project     = "OBIS"
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

# ── VPC & 网络 ────────────────────────────────────────

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.0"

  name = "${local.name_prefix}-vpc"
  cidr = var.vpc_cidr

  azs             = ["${var.aws_region}a", "${var.aws_region}b", "${var.aws_region}c"]
  private_subnets = ["10.0.1.0/24", "10.0.2.0/24", "10.0.3.0/24"]
  public_subnets  = ["10.0.101.0/24", "10.0.102.0/24", "10.0.103.0/24"]

  enable_nat_gateway   = true
  enable_vpn_gateway   = false
  enable_dns_hostnames = true

  tags = local.common_tags
}

# ── AWS CloudHSM (FIPS 140-3 Level 3) ────────────────
# 对应白皮书 Section 4.4.1:
# "All cloud-side keys are generated, stored, and used exclusively within
#  FIPS 140-3 Level 3 certified cloud Hardware Security Modules"

resource "aws_cloudhsm_v2_cluster" "obis_hsm" {
  hsm_type   = "hsm1.medium"
  subnet_ids = module.vpc.private_subnets

  tags = merge(local.common_tags, {
    Name        = "${local.name_prefix}-hsm-cluster"
    Compliance  = "FIPS-140-3-Level-3"
    KeyBoundary = "hardware"
  })
}

resource "aws_cloudhsm_v2_hsm" "primary" {
  cluster_id        = aws_cloudhsm_v2_cluster.obis_hsm.cluster_id
  subnet_id         = module.vpc.private_subnets[0]
  availability_zone = "${var.aws_region}a"
}

# 高可用：第二个 HSM 实例
resource "aws_cloudhsm_v2_hsm" "secondary" {
  cluster_id        = aws_cloudhsm_v2_cluster.obis_hsm.cluster_id
  subnet_id         = module.vpc.private_subnets[1]
  availability_zone = "${var.aws_region}b"
}

# ── EKS 集群 ──────────────────────────────────────────

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.0"

  cluster_name    = "${local.name_prefix}-eks"
  cluster_version = "1.29"

  vpc_id     = module.vpc.vpc_id
  subnet_ids = module.vpc.private_subnets

  # Vault Service 节点：需要高内存，与 CloudHSM 同 AZ
  eks_managed_node_groups = {
    vault_nodes = {
      name           = "vault"
      instance_types = ["m6i.xlarge"]
      min_size       = 2
      max_size       = 6
      desired_size   = 3
      labels = {
        role = "vault-service"
      }
      taints = [{
        key    = "role"
        value  = "vault"
        effect = "NO_SCHEDULE"
      }]
    }

    app_nodes = {
      name           = "app"
      instance_types = ["m6i.large"]
      min_size       = 2
      max_size       = 20
      desired_size   = 4
    }
  }

  tags = local.common_tags
}

# ── RDS PostgreSQL (Multi-AZ) ─────────────────────────

resource "aws_db_subnet_group" "obis" {
  name       = "${local.name_prefix}-db-subnet"
  subnet_ids = module.vpc.private_subnets
}

resource "aws_db_instance" "obis_primary" {
  identifier        = "${local.name_prefix}-postgres"
  engine            = "postgres"
  engine_version    = "16.2"
  instance_class    = "db.r6g.large"
  allocated_storage = 100
  storage_type      = "gp3"
  storage_encrypted = true  # 静态加密

  db_name  = "obis"
  username = "obis"
  password = var.db_password

  multi_az               = true   # 高可用
  backup_retention_period = 30    # 30 天备份
  backup_window          = "02:00-04:00"
  maintenance_window     = "sun:04:00-sun:06:00"

  deletion_protection = true      # 防止意外删除

  db_subnet_group_name = aws_db_subnet_group.obis.name

  tags = local.common_tags
}

# ── ElastiCache Redis ─────────────────────────────────

resource "aws_elasticache_replication_group" "obis_redis" {
  replication_group_id = "${local.name_prefix}-redis"
  description          = "OBIS session cache and pub/sub"

  engine               = "redis"
  engine_version       = "7.2"
  node_type            = "cache.r6g.large"
  num_cache_clusters   = 3  # 1 主 + 2 副本
  automatic_failover_enabled = true
  multi_az_enabled     = true

  at_rest_encryption_enabled  = true
  transit_encryption_enabled  = true

  subnet_group_name = aws_elasticache_subnet_group.obis.name

  tags = local.common_tags
}

resource "aws_elasticache_subnet_group" "obis" {
  name       = "${local.name_prefix}-redis-subnet"
  subnet_ids = module.vpc.private_subnets
}

# ── S3（固件存储）─────────────────────────────────────

resource "aws_s3_bucket" "obis_artifacts" {
  bucket = "${local.name_prefix}-artifacts-${data.aws_caller_identity.current.account_id}"
  tags   = local.common_tags
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.obis_artifacts.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.obis.arn
    }
  }
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.obis_artifacts.id
  versioning_configuration {
    status = "Enabled"
  }
}

# KMS Key（用于 S3 加密，与 CloudHSM 独立）
resource "aws_kms_key" "obis" {
  description             = "OBIS artifacts encryption key"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  tags                    = local.common_tags
}

data "aws_caller_identity" "current" {}

# ── 输出 ──────────────────────────────────────────────

output "eks_cluster_endpoint" {
  value     = module.eks.cluster_endpoint
  sensitive = true
}

output "cloudhsm_cluster_id" {
  value = aws_cloudhsm_v2_cluster.obis_hsm.cluster_id
}

output "rds_endpoint" {
  value     = aws_db_instance.obis_primary.address
  sensitive = true
}

output "redis_endpoint" {
  value     = aws_elasticache_replication_group.obis_redis.primary_endpoint_address
  sensitive = true
}

output "artifacts_bucket" {
  value = aws_s3_bucket.obis_artifacts.bucket
}
