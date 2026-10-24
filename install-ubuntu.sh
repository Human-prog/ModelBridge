#!/usr/bin/env bash
#==============================================================================
# ModelBridge Ubuntu Server Installer
# Installs ModelBridge as a systemd service on Ubuntu 22.04+
#
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/modelbridge/modelbridge/main/install-ubuntu.sh | sudo bash
#   or
#   sudo bash install-ubuntu.sh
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

# Step 1: Update package lists
log_info "[1/7] Updating package lists..."
apt-get update -y

# Step 2: Install Python 3.12 and dependencies
log_info "[2/7] Installing Python 3.12 and build dependencies..."
if ! command_exists python3.12; then
    # Add deadsnakes PPA for Python 3.12 on older Ubuntu
    if ! command_exists add-apt-repository; then
        apt-get install -y software-properties-common
    fi
    add-apt-repository -y ppa:deadsnakes/ppa
    apt-get update -y
fi
apt-get install -y \
    python3.12 \
    python3.12-venv \
    python3.12-dev \
    python3-pip \
    curl \
    git \
    build-essential

# Step 3: Create modelbridge user and directories
log_info "[3/7] Creating system user and directories..."
if ! id "$MODELBRIDGE_USER" &>/dev/null; then
    useradd -r -m -s /usr/sbin/nologin -d "$MODELBRIDGE_HOME" "$MODELBRIDGE_USER"
fi

install -d -o "$MODELBRIDGE_USER" -g "$MODELBRIDGE_GROUP" -m 0755 \
    "$MODELBRIDGE_HOME" \
    "$MODELBRIDGE_CONFIG_DIR" \
    "$MODELBRIDGE_DATA_DIR" \
    "$MODELBRIDGE_CACHE_DIR"

# Step 4: Copy application files
log_info "[4/7] Copying ModelBridge application files..."
# Determine source directory (where this script lives)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

# Copy application files
cp -r "$PROJECT_ROOT/src" "$MODELBRIDGE_HOME/"
cp "$PROJECT_ROOT/pyproject.toml" "$MODELBRIDGE_HOME/"
cp "$PROJECT_ROOT/README.md" "$MODELBRIDGE_HOME/"

# Set ownership
chown -R "$MODELBRIDGE_USER:$MODELBRIDGE_GROUP" "$MODELBRIDGE_HOME"

# Step 5: Create virtual environment and install dependencies
log_info "[5/7] Creating virtual environment and installing dependencies..."
sudo -u "$MODELBRIDGE_USER" python3.12 -m venv "$MODELBRIDGE_HOME/.venv"
sudo -u "$MODELBRIDGE_USER" "$MODELBRIDGE_HOME/.venv/bin/python" -m pip install --upgrade pip setuptools wheel
sudo -u "$MODELBRIDGE_USER" "$MODELBRIDGE_HOME/.venv/bin/python" -m pip install -e "$MODELBRIDGE_HOME/.[dev]"

# Step 6: Create systemd service
log_info "[6/7] Installing systemd service unit..."
cp "$PROJECT_ROOT/deploy/modelbridge.service" /etc/systemd/system/modelbridge.service

# Reload systemd and enable service
systemctl daemon-reload
systemctl enable modelbridge.service

# Step 7: Start the service
log_info "[7/7] Starting ModelBridge service..."
systemctl start modelbridge.service

# Verify service is running
sleep 2
if systemctl is-active --quiet modelbridge.service; then
    log_info "ModelBridge service is running!"
else
    log_warn "ModelBridge service may not have started. Check status with: systemctl status modelbridge"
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
log_info "  sudo -u modelbridge $MODELBRIDGE_HOME/.venv/bin/python -m modelbridge.cli --help"
echo ""
log_info "Or run as the modelbridge user:"
log_info "  sudo -u modelbridge -i $MODELBRIDGE_HOME/.venv/bin/modelbridge --help"
echo ""
log_info "Web API: http://localhost:8765"
log_info "Dashboard: http://localhost:8766"
echo ""
log_info "Configuration: $MODELBRIDGE_CONFIG_DIR"
log_info "Data:          $MODELBRIDGE_DATA_DIR"
log_info "Cache:         $MODELBRIDGE_CACHE_DIR"
echo ""
log_info "Example usage:"
log_info "  sudo -u modelbridge $MODELBRIDGE_HOME/.venv/bin/modelbridge status"
log_info "  sudo -u modelbridge $MODELBRIDGE_HOME/.venv/bin/modelbridge providers list"
log_info "  sudo -u modelbridge $MODELBRIDGE_HOME/.venv/bin/modelbridge route explain 'code generation'"
echo ""
