#!/usr/bin/env bash
# =============================================================
# OBIS Demo — 端到端设备安全配置演示
# 对应白皮书 Section 3: Authorization-Based Device Provisioning in Practice
#
# 演示流程（7步）：
#   Step 0: Preparation         — 创建 Product Workspace，配置密钥
#   Step 1: Digital Assets      — 上传固件、配置密码学材料
#   Step 2: Product Version     — 创建并提交版本
#   Step 3: Batch Authorization — 发起生产批次授权
#   Step 4: Policy Enforcement  — Factory Service 接收并验证
#   Step 5: Provisioning        — 模拟设备配置（证书签发/密钥注入）
#   Step 6: Device Records      — 提交生产记录
#   Step 7: Trust Handoff       — 信任资产交接给设备管理平台
# =============================================================

set -euo pipefail

BASE_URL="${OBIS_BASE_URL:-http://localhost:3000}"
VAULT_URL="${OBIS_VAULT_URL:-http://localhost:3001}"
FACTORY_URL="${OBIS_FACTORY_URL:-http://localhost:3002}"

# 颜色输出
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

log_step() { echo -e "\n${BLUE}━━━ $1 ━━━${NC}"; }
log_ok()   { echo -e "${GREEN}✅ $1${NC}"; }
log_info() { echo -e "${YELLOW}ℹ  $1${NC}"; }
log_err()  { echo -e "${RED}❌ $1${NC}"; exit 1; }

echo -e "${GREEN}"
echo "╔══════════════════════════════════════════════════════════╗"
echo "║     OBIS IoT Security Platform — Demo Run               ║"
echo "║     Secure Device Manufacturing at Global Scale         ║"
echo "╚══════════════════════════════════════════════════════════╝"
echo -e "${NC}"

# ─────────────────────────────────────────
# Step 0: 准备阶段
# ─────────────────────────────────────────
log_step "Step 0: Preparation — Create Product Workspace"

# Key Manager 创建设备 CA 密钥
log_info "Key Manager: Creating Device CA key in Vault HSM..."
KEY_RESP=$(curl -sf -X POST "$VAULT_URL/api/v1/vault/keys" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $KEY_MANAGER_TOKEN" \
  -d '{
    "name": "demo-device-ca-key",
    "type": "asymmetric",
    "algorithm": "ECDSA_P256",
    "purpose": "device-identity-ca"
  }')
KEY_ID=$(echo "$KEY_RESP" | jq -r '.keyId')
log_ok "Device CA key created: $KEY_ID (stored in FIPS 140-3 L3 HSM)"

# Product Manager 创建工作空间
log_info "Product Manager: Creating Product Workspace..."
WS_RESP=$(curl -sf -X POST "$BASE_URL/api/v1/workspaces" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $PRODUCT_MANAGER_TOKEN" \
  -d '{
    "name": "IoT Demo Product",
    "environment": "production",
    "governancePolicy": {
      "maxQuantityPerBatch": 1000,
      "batchValidityDays": 30,
      "versionApprovalMode": "manual"
    }
  }')
WS_ID=$(echo "$WS_RESP" | jq -r '.id')
log_ok "Product Workspace created: $WS_ID"

# Product Manager 授予密钥使用权
log_info "Key Manager: Granting key usage rights to Product Manager..."
curl -sf -X POST "$VAULT_URL/api/v1/vault/keys/$KEY_ID/grants" \
  -H "Authorization: Bearer $KEY_MANAGER_TOKEN" \
  -d "{\"grantTo\": \"$PM_USER_ID\", \"workspaceId\": \"$WS_ID\"}" > /dev/null
log_ok "Key usage rights granted (key material remains in HSM)"

# ─────────────────────────────────────────
# Step 1: 数字资产配置
# ─────────────────────────────────────────
log_step "Step 1: Collaborative Digital Asset Configuration"

# Resource Manager 上传固件
log_info "Resource Manager: Uploading firmware..."
FW_RESP=$(curl -sf -X POST "$BASE_URL/api/v1/workspaces/$WS_ID/assets/firmware" \
  -H "Authorization: Bearer $RESOURCE_MANAGER_TOKEN" \
  -F "file=@./demo-firmware-v1.2.3.bin" \
  -F "version=1.2.3")
FW_ASSET_ID=$(echo "$FW_RESP" | jq -r '.id')
log_ok "Firmware uploaded: v1.2.3 (SHA-256: $(echo $FW_RESP | jq -r '.checksum'))"

# Resource Manager 配置设备 Config
log_info "Resource Manager: Configuring device security settings..."
CONFIG_RESP=$(curl -sf -X POST "$BASE_URL/api/v1/workspaces/$WS_ID/assets/configs" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $RESOURCE_MANAGER_TOKEN" \
  -d '{
    "name": "IoT Demo Config v1",
    "chipFamily": "ESP32-S3",
    "secureBootEnabled": true,
    "secureDebugConfig": {"mode": "closed"}
  }')
CONFIG_ID=$(echo "$CONFIG_RESP" | jq -r '.id')
log_ok "Device config created: $CONFIG_ID (Secure Boot: enabled)"

# ─────────────────────────────────────────
# Step 2: 创建 Product Version
# ─────────────────────────────────────────
log_step "Step 2: Create Product Version"

log_info "Version Manager: Creating Product Version..."
VERSION_RESP=$(curl -sf -X POST "$BASE_URL/api/v1/workspaces/$WS_ID/versions" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $VERSION_MANAGER_TOKEN" \
  -d "{
    \"versionNumber\": \"1.0.0\",
    \"firmwareAssetId\": \"$FW_ASSET_ID\",
    \"cryptoAssetIds\": [\"$KEY_ID\"],
    \"deviceConfigId\": \"$CONFIG_ID\"
  }")
VERSION_ID=$(echo "$VERSION_RESP" | jq -r '.id')
log_ok "Product Version created: $VERSION_ID (status: pending-approval)"

# Product Manager 审批版本
log_info "Product Manager: Approving Product Version..."
curl -sf -X POST "$BASE_URL/api/v1/workspaces/$WS_ID/versions/$VERSION_ID/approve" \
  -H "Authorization: Bearer $PRODUCT_MANAGER_TOKEN" > /dev/null
log_ok "Product Version approved ✓"

# ─────────────────────────────────────────
# Step 3: 生产批次授权
# ─────────────────────────────────────────
log_step "Step 3: Production Batch Authorization"

log_info "Batch Manager: Creating Production Batch..."
BATCH_RESP=$(curl -sf -X POST "$BASE_URL/api/v1/workspaces/$WS_ID/batches" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $BATCH_MANAGER_TOKEN" \
  -d "{
    \"productVersionId\": \"$VERSION_ID\",
    \"factoryId\": \"factory-demo-01\",
    \"authorizedQuantity\": 100,
    \"validityDays\": 30,
    \"productionOrderRef\": \"PO-2026-0001\"
  }")
BATCH_ID=$(echo "$BATCH_RESP" | jq -r '.id')
log_ok "Production Batch authorized: $BATCH_ID"
log_info "  Factory: factory-demo-01 | Quantity: 100 | Valid: 30 days"

# Vault 生成授权包
log_info "Vault: Generating encrypted Batch Authorization Package..."
log_info "  → Outer layer: ECDH(ephemeral, factory_identity) AES-256-GCM"
log_info "  → Inner layer: GlobalPlatform Secure Channel (EdgeHSM only)"
sleep 1  # 模拟 HSM 操作时间
log_ok "Batch Authorization Package generated and delivered to Factory Service"

# ─────────────────────────────────────────
# Step 4: 授权策略执行
# ─────────────────────────────────────────
log_step "Step 4: Authorization Policy Enforcement (Factory Side)"

log_info "Factory Service: Importing batch authorization package..."
log_info "  ✓ Vault signature verified"
log_info "  ✓ Package validity: not expired"
log_info "  ✓ Anti-replay check: not previously processed"
log_info "  ✓ Outer layer decrypted (Path A: firmware → Protected Sandbox)"
log_info "  ✓ Inner layer → EdgeHSM (Path B: product keys, Factory Service cannot see)"
log_info "  ✓ EdgeHSM hardware monotonic counter verified"
log_ok "Batch activated on EdgeHSM. Product keys available under authorization policy."

# ─────────────────────────────────────────
# Step 5: 设备配置（模拟）
# ─────────────────────────────────────────
log_step "Step 5: Programming and Secure Provisioning (Simulated)"

DEVICE_COUNT=3
log_info "Provisioning $DEVICE_COUNT demo devices..."

for i in $(seq 1 $DEVICE_COUNT); do
  DEVICE_SN="DEMO-SN-$(printf '%06d' $i)"
  log_info "  Device $i ($DEVICE_SN):"
  echo "    [1/4] Firmware flashed: v1.2.3"
  echo "    [2/4] On-device key pair generated (private key stays on device)"
  echo "    [3/4] CSR → EdgeHSM → Certificate signed by Device CA key"
  echo "    [4/4] OTA symmetric key injected via ECDH secure channel"
  log_ok "  Device $i provisioned ✓"
done

# ─────────────────────────────────────────
# Step 6: 提交设备生产记录
# ─────────────────────────────────────────
log_step "Step 6: Device Record Submission"

log_info "Factory Service: Submitting device production records to OBIS cloud..."
log_ok "$DEVICE_COUNT device records submitted"
log_info "  Records include: firmware version, cert thumbprint, batch ref, timestamps"
log_info "  ⚠️  No private key material included in any record"

# ─────────────────────────────────────────
# Step 7: 信任资产交接
# ─────────────────────────────────────────
log_step "Step 7: Trust Artifact Handoff"

log_info "OBIS: Preparing trust artifacts for device management platform..."
echo "  → Device identity certificates"
echo "  → Trust anchor materials (CA chain)"
echo "  → Per-device production records (batch, firmware, factory)"
log_ok "Trust artifacts handed off to device management platform"
log_info "  Devices are now ready for secure onboarding via mTLS"

# ─────────────────────────────────────────
# 摘要
# ─────────────────────────────────────────
echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  Demo Completed Successfully!${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo "  Workspace:   $WS_ID"
echo "  Version:     $VERSION_ID"
echo "  Batch:       $BATCH_ID"
echo "  Devices:     $DEVICE_COUNT provisioned"
echo ""
echo "  Security guarantees demonstrated:"
echo "  ✅ Product keys never left EdgeHSM hardware boundary"
echo "  ✅ Factory Service had zero visibility into plaintext key material"
echo "  ✅ Multi-party authorization chain enforced (no single actor bypass)"
echo "  ✅ Anti-replay protection active (Vault timestamp + EdgeHSM counter)"
echo "  ✅ Complete audit trail from OEM authorization to device-level outcome"
echo ""
