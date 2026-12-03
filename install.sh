#!/usr/bin/env bash
set -euo pipefail

# DeckHA installer for Raspberry Pi (any model with USB-A ports)
# Run as root or with sudo

cd "$(dirname "$0")"

# --keep-logs: keep the system logs across restarts (written to the SD card, 50 MB at most).
KEEP_LOGS=no
for option in "$@"; do
    case "$option" in
        --keep-logs) KEEP_LOGS=yes ;;
        *) echo "Unknown option: $option (known: --keep-logs)"; exit 1 ;;
    esac
done

INSTALL_DIR="/opt/deckha"
CONFIG_DIR="/etc/deckha"
SERVICE_USER="deckha"

echo "=== DeckHA Installer ==="
echo ""

# Check we're on Linux
if [[ "$(uname)" != "Linux" ]]; then
    echo "Error: DeckHA runs on Linux (Raspberry Pi). Detected: $(uname)"
    exit 1
fi

# Check Python 3.11+
PYTHON=""
for py in python3.13 python3.12 python3.11 python3; do
    if command -v "$py" &>/dev/null; then
        ver=$("$py" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
        major="${ver%%.*}"
        minor="${ver##*.}"
        if [[ "$major" -ge 3 && "$minor" -ge 11 ]]; then
            PYTHON="$py"
            break
        fi
    fi
done

if [[ -z "$PYTHON" ]]; then
    echo "Error: Python 3.11+ required. Install with: sudo apt install python3"
    exit 1
fi
echo "Using $PYTHON ($($PYTHON --version))"

# System dependencies
echo "Installing system dependencies..."
apt-get update -qq
# The last four are needed by the prebuilt Pillow of piwheels on 32-bit Raspberry Pi OS.
apt-get install -y -qq python3-pip python3-venv liblcms2-2 libopenjp2-7 libwebpdemux2 libwebpmux3

# The service gets its own account: never reuse a person's login.
if id "$SERVICE_USER" &>/dev/null && [[ "$(id -u "$SERVICE_USER")" -ge 1000 ]]; then
    echo "Error: '$SERVICE_USER' is a login account. DeckHA needs that name for its service user."
    exit 1
fi

# Create service user
if ! id "$SERVICE_USER" &>/dev/null; then
    useradd -r --user-group -s /usr/sbin/nologin "$SERVICE_USER"
    echo "Created user: $SERVICE_USER"
fi

# Install DeckHA in a venv
echo "Installing DeckHA..."
mkdir -p "$INSTALL_DIR"
"$PYTHON" -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/pip" install --quiet --upgrade pip
"$INSTALL_DIR/venv/bin/pip" install --quiet .

# Symlink the CLI
ln -sf "$INSTALL_DIR/venv/bin/deckha" /usr/local/bin/deckha

# Config
mkdir -p "$CONFIG_DIR"
if [[ ! -f "$CONFIG_DIR/keys.yaml" ]]; then
    cp examples/first-run.yaml "$CONFIG_DIR/keys.yaml"
    echo "Config created at $CONFIG_DIR/keys.yaml"
else
    echo "Config already exists at $CONFIG_DIR/keys.yaml (not overwritten)"
fi
# The config holds the Home Assistant token: open to root and the service only. The service
# writes it when it is changed from the web editor, and keeps the previous one beside it.
chown root:"$SERVICE_USER" "$CONFIG_DIR" "$CONFIG_DIR/keys.yaml"
chmod 770 "$CONFIG_DIR"
chmod 660 "$CONFIG_DIR/keys.yaml"
if [[ -f "$CONFIG_DIR/keys.yaml.bak" ]]; then
    chown root:"$SERVICE_USER" "$CONFIG_DIR/keys.yaml.bak"
    chmod 660 "$CONFIG_DIR/keys.yaml.bak"
fi

# udev rule for HID access
cp systemd/99-deckha.rules /etc/udev/rules.d/
udevadm control --reload-rules
udevadm trigger
echo "udev rules installed"

if [[ "$KEEP_LOGS" == yes ]]; then
    mkdir -p /etc/systemd/journald.conf.d /var/log/journal
    cp systemd/journald-deckha.conf /etc/systemd/journald.conf.d/50-deckha.conf
    systemctl restart systemd-journald
    journalctl --flush
    echo "System logs are now kept across restarts"
fi

# systemd service
cp systemd/deckha.service /etc/systemd/system/
systemctl daemon-reload

echo ""
echo "=== Installation complete ==="
echo ""
bash systemd/enable-service.sh "$CONFIG_DIR/keys.yaml"
