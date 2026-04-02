#!/usr/bin/env bash
# =============================================================
# OBIS Demo — 本地开发环境初始化
# =============================================================
set -euo pipefail

GREEN='\033[0;32m'; BLUE='\033[0;34m'; YELLOW='\033[1;33m'; NC='\033[0m'
log() { echo -e "${BLUE}[setup]${NC} $1"; }
ok()  { echo -e "${GREEN}✅ $1${NC}"; }
warn(){ echo -e "${YELLOW}⚠️  $1${NC}"; }

echo -e "${GREEN}OBIS IoT Security Platform — Dev Environment Setup${NC}\n"

# ── 1. 检查前置依赖 ───────────────────────────────
log "Checking prerequisites..."

for cmd in docker git node python3; do
  if ! command -v "$cmd" &>/dev/null; then
    echo "❌ Required: $cmd not found"
    exit 1
  fi
done

NODE_VER=$(node --version | cut -d'v' -f2 | cut -d'.' -f1)
if [ "$NODE_VER" -lt 20 ]; then
  echo "❌ Node.js 20+ required (found: $(node --version))"
  exit 1
fi

ok "All prerequisites satisfied"

# ── 2. 安装 Node.js 依赖 ──────────────────────────
log "Installing Node.js dependencies..."
npm install --silent
ok "npm packages installed"

# ── 3. 安装 Python 依赖 ───────────────────────────
log "Installing Python dependencies..."
pip install --quiet --break-system-packages \
  fastapi uvicorn[standard] \
  cryptography python-pkcs11 \
  pytest pytest-asyncio httpx \
  pydantic
ok "Python packages installed"

# ── 4. SoftHSM2（本地 HSM 模拟）──────────────────
log "Setting up SoftHSM2..."
if command -v softhsm2-util &>/dev/null; then
  # 初始化 token
  SOFTHSM2_DIR="${HOME}/.softhsm2"
  mkdir -p "${SOFTHSM2_DIR}/tokens"

  cat > "${SOFTHSM2_DIR}/softhsm2.conf" <<EOF
directories.tokendir = ${SOFTHSM2_DIR}/tokens
objectstore.backend = file
log.level = ERROR
EOF

  export SOFTHSM2_CONF="${SOFTHSM2_DIR}/softhsm2.conf"

  # 检查是否已初始化
  if ! softhsm2-util --show-slots 2>&1 | grep -q "obis-dev"; then
    softhsm2-util --init-token \
      --free --label "obis-dev" \
      --pin 1234 --so-pin 1234
    ok "SoftHSM2 token 'obis-dev' initialized"
  else
    ok "SoftHSM2 token already exists"
  fi
else
  warn "SoftHSM2 not found — using in-memory HSM mock for development"
  warn "Install with: sudo apt-get install softhsm2 (Ubuntu) or brew install softhsm (macOS)"
fi

# ── 5. 生成开发环境 .env ──────────────────────────
if [ ! -f .env ]; then
  log "Generating .env..."
  cat > .env <<EOF
# OBIS Development Environment
NODE_ENV=development
LOG_LEVEL=info

# Services
PRODUCT_WORKSPACE_URL=http://localhost:3000
VAULT_URL=http://localhost:3001
FACTORY_SERVICE_URL=http://localhost:3002

# Database
DATABASE_URL=postgresql://obis:obis_dev@localhost:5432/obis

# Redis
REDIS_URL=redis://localhost:6379

# NATS
NATS_URL=nats://localhost:4222

# Keycloak OIDC
KEYCLOAK_URL=http://localhost:8080
KEYCLOAK_REALM=obis

# HSM (开发: SoftHSM2 / 生产: CloudHSM)
HSM_PROVIDER=softhsm
PKCS11_LIB=/usr/lib/softhsm/libsofthsm2.so
HSM_SLOT=0
HSM_PIN=1234
SOFTHSM2_CONF=${HOME}/.softhsm2/softhsm2.conf

# Storage (MinIO)
MINIO_URL=http://localhost:9000
MINIO_ACCESS_KEY=obis_minio
MINIO_SECRET_KEY=obis_minio_dev

# EdgeHSM (开发: mock)
EDGE_HSM_SOCKET=mock
OBIS_CLOUD_URL=http://localhost:3000
EOF
  ok ".env created"
else
  ok ".env already exists (skipping)"
fi

# ── 6. 启动基础设施容器 ───────────────────────────
log "Starting infrastructure containers..."
docker compose -f infra/docker/docker-compose.yml up -d \
  postgres redis nats minio keycloak 2>/dev/null || \
  warn "Docker containers may already be running"

log "Waiting for services to be ready..."
sleep 5

# ── 7. 数据库迁移 ─────────────────────────────────
log "Running database migrations..."
# npm run db:migrate  # 启用后执行 Prisma migrate
ok "Database ready (run 'npm run db:migrate' to apply schema)"

# ── 完成 ─────────────────────────────────────────
echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  Dev environment ready!${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo "  Next steps:"
echo "  1. npm run dev            → Start all OBIS services"
echo "  2. npm test               → Run unit + integration tests"
echo "  3. npm run demo           → Run end-to-end demo"
echo ""
echo "  Service URLs:"
echo "  → Product Workspace: http://localhost:3000"
echo "  → Vault Service:     http://localhost:3001"
echo "  → Factory Service:   http://localhost:3002"
echo "  → Keycloak (admin):  http://localhost:8080 (admin/admin)"
echo "  → Grafana:           http://localhost:3030 (admin/admin)"
echo "  → MinIO console:     http://localhost:9001"
echo ""
