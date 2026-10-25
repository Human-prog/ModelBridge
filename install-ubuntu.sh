#!/usr/bin/env bash
#==============================================================================
# ModelBridge Ubuntu Server Installer
# Installs ModelBridge as a systemd service on Ubuntu 22.04+
#
# Usage:
#   git clone https://github.com/Human-prog/ModelBridge.git
#   cd ModelBridge
#   sudo bash install-ubuntu.sh
#
# Security note: the API and dashboard have no authentication. The service
# binds 0.0.0.0 so it is reachable, and the host firewall must restrict ports
# 8765/8766 to trusted networks. For a loopback-only install, edit
# /etc/systemd/system/modelbridge.service and set MODELBRIDGE_HOST=127.0.0.1
# and MODELBRIDGE_ALLOW_REMOTE=0.
#==============================================================================

set -euo pipefail

#------------------------------------------------------------------------------
# Configuration
#------------------------------------------------------------------------------
MODELBRIDGE_VERSION="0.6.0"
MODELBRIDGE_USER="modelbridge"
MODELBRIDGE_GROUP="modelbridge"
MODELBRIDGE_HOME="/opt/modelbridge"
MODELBRIDGE_CONFIG_DIR="/etc/modelbridge"
MODELBRIDGE_DATA_DIR="/var/lib/modelbridge"
MODELBRIDGE_CACHE_DIR="/var/cache/modelbridge"
PYTHON_VERSION="3.12"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

#------------------------------------------------------------------------------
# Helper functions
#------------------------------------------------------------------------------
log_info()  { echo -e "${GREEN}[INFO]${NC}  $1"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC}  $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

check_root() {
    if [[ $EUID -ne 0 ]]; then
        log_error "This script must be run as root (use sudo)"
        exit 1
    fi
}

command_exists() {
    command -v "$1" >/dev/null 2>&1
}

#------------------------------------------------------------------------------
# Installation steps
#------------------------------------------------------------------------------

check_root

log_info "=============================================="
log_info "  ModelBridge Installer v${MODELBRIDGE_VERSION}"
log_info "  Ubuntu Server Installation"
log_info "=============================================="
echo ""

# The script lives in the repository root; all sources are copied from here.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"

for required in pyproject.toml README.md src deploy/modelbridge.service; do
    if [[ ! -e "$PROJECT_ROOT/$required" ]]; then
        log_error "Missing $PROJECT_ROOT/$required"
        log_error "Run this script from a full clone of the ModelBridge repository."
        exit 1
    fi
done

# Step 1: Update package lists
log_info "[1/7] Updating package lists..."
apt-get update -y

# Step 2: Install Python 3.12 and dependencies
log_info "[2/7] Installing Python ${PYTHON_VERSION} and build dependencies..."
if ! command_exists "python${PYTHON_VERSION}"; then
    # Add deadsnakes PPA for Python 3.12 on older Ubuntu
    if ! command_exists add-apt-repository; then
        apt-get install -y software-properties-common
    fi
    add-apt-repository -y ppa:deadsnakes/ppa
    apt-get update -y
fi
apt-get install -y \
    "python${PYTHON_VERSION}" \
    "python${PYTHON_VERSION}-venv" \
    "python${PYTHON_VERSION}-dev" \
    python3-pip \
    curl \
    git \
    build-essential

# Step 3: Create modelbridge user and directories
log_info "[3/7] Creating system user and directories..."
if ! getent group "$MODELBRIDGE_GROUP" >/dev/null; then
    groupadd -r "$MODELBRIDGE_GROUP"
fi
if ! id "$MODELBRIDGE_USER" &>/dev/null; then
    useradd -r -m -g "$MODELBRIDGE_GROUP" -s /usr/sbin/nologin -d "$MODELBRIDGE_HOME" "$MODELBRIDGE_USER"
fi

install -d -o "$MODELBRIDGE_USER" -g "$MODELBRIDGE_GROUP" -m 0755 \
    "$MODELBRIDGE_HOME" \
    "$MODELBRIDGE_CONFIG_DIR" \
    "$MODELBRIDGE_DATA_DIR" \
    "$MODELBRIDGE_CACHE_DIR"

# Step 4: Copy application files
log_info "[4/7] Copying ModelBridge application files..."
cp -r "$PROJECT_ROOT/src" "$MODELBRIDGE_HOME/"
cp "$PROJECT_ROOT/pyproject.toml" "$MODELBRIDGE_HOME/"
cp "$PROJECT_ROOT/README.md" "$MODELBRIDGE_HOME/"
chown -R "$MODELBRIDGE_USER:$MODELBRIDGE_GROUP" "$MODELBRIDGE_HOME"

# Step 5: Create virtual environment and install dependencies
log_info "[5/7] Creating virtual environment and installing dependencies..."
sudo -H -u "$MODELBRIDGE_USER" "python${PYTHON_VERSION}" -m venv "$MODELBRIDGE_HOME/.venv"
sudo -H -u "$MODELBRIDGE_USER" "$MODELBRIDGE_HOME/.venv/bin/python" -m pip install --upgrade pip setuptools wheel
sudo -H -u "$MODELBRIDGE_USER" "$MODELBRIDGE_HOME/.venv/bin/python" -m pip install "$MODELBRIDGE_HOME"

# Step 6: Create systemd service
log_info "[6/7] Installing systemd service unit..."
cp "$PROJECT_ROOT/deploy/modelbridge.service" /etc/systemd/system/modelbridge.service

systemctl daemon-reload
systemctl enable modelbridge.service

# Step 7: Start the service
log_info "[7/7] Starting ModelBridge service..."
systemctl restart modelbridge.service

# Verify the HTTP surface, not just the unit state.
HEALTH_URL="http://127.0.0.1:8765/health"
for _ in $(seq 1 15); do
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
    log_info "ModelBridge is serving the API on port 8765 and the dashboard on port 8766."
else
    log_warn "The service did not answer ${HEALTH_URL} within 15 seconds."
    log_warn "Inspect the logs with: journalctl -u modelbridge -n 100 --no-pager"
    systemctl status modelbridge.service --no-pager || true
fi

echo ""
log_info "=============================================="
log_info "  ModelBridge Installation Complete!"
log_info "=============================================="
echo ""
log_info "Service status:   systemctl status modelbridge"
log_info "View logs:        journalctl -u modelbridge -f"
log_info "Stop service:     systemctl stop modelbridge"
log_info "Start service:    systemctl start modelbridge"
log_info "Restart service:  systemctl restart modelbridge"
echo ""
log_info "ModelBridge CLI is available at:"
log_info "  sudo -H -u modelbridge $MODELBRIDGE_HOME/.venv/bin/modelbridge --help"
echo ""
log_info "API:       http://<server-ip>:8765"
log_info "Dashboard: http://<server-ip>:8766"
log_info "Health:    ${HEALTH_URL}"
echo ""
log_info "Security: the API has no authentication. Firewall ports 8765/8766 or"
log_info "switch the unit to loopback-only (MODELBRIDGE_HOST=127.0.0.1)."
echo ""
log_info "Configuration: $MODELBRIDGE_CONFIG_DIR"
log_info "Data:          $MODELBRIDGE_DATA_DIR"
log_info "Cache:         $MODELBRIDGE_CACHE_DIR"
echo ""
log_info "Example usage:"
log_info "  sudo -H -u modelbridge $MODELBRIDGE_HOME/.venv/bin/modelbridge status"
log_info "  sudo -H -u modelbridge $MODELBRIDGE_HOME/.venv/bin/modelbridge providers list"
log_info "  sudo -H -u modelbridge $MODELBRIDGE_HOME/.venv/bin/modelbridge models refresh"
log_info "  sudo -H -u modelbridge $MODELBRIDGE_HOME/.venv/bin/modelbridge serve --help"
echo ""
