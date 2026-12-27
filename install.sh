#!/bin/bash
set -e

echo "Installing Mark, a personal AI Assistant"
MARK_DIR="$HOME/mark"

pip install rich faster-whisper feedparser yfinance requests psutil \
    aiohttp beautifulsoup4 python-dotenv schedule ollama python-nmap \
    reportlab sounddevice soundfile numpy openwakeword scapy --break-system-packages

sudo apt update
sudo apt install -y nmap gobuster whatweb hashcat espeak-ng ffmpeg \
    portaudio19-dev python3-pyaudio searchsploit alsa-utils \
    picom python3-gi gir1.2-gtk-3.0 libgtk-3-0 mpv yt-dlp

if ! command -v ollama &> /dev/null; then
    curl -fsSL https://ollama.ai/install.sh | sh
fi
ollama pull llama3.2

mkdir -p "$MARK_DIR/voice/models"
cd "$MARK_DIR/voice/models"
wget -q https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx
wget -q https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json
if ! command -v piper &> /dev/null; then
    echo "Note: piper binary not found. Install from https://github.com/rhasspy/piper/releases"
    echo "Falling back to espeak-ng for TTS until piper is installed."
fi
cd "$MARK_DIR"

mkdir -p ~/mark/logs/sessions ~/mark/memory ~/projects
chmod +x ~/mark/main.py ~/mark/ask.py ~/mark/startup.py

mkdir -p ~/.config/picom
cp -n "$MARK_DIR/config/picom.conf" ~/.config/picom/picom.conf 2>/dev/null || true

mkdir -p ~/.config/systemd/user
cp "$MARK_DIR/config/picom.service" ~/.config/systemd/user/picom.service
cp "$MARK_DIR/config/mark-daemon.service" ~/.config/systemd/user/mark-daemon.service
cp "$MARK_DIR/config/mark-dashboard.service" ~/.config/systemd/user/mark-dashboard.service

mkdir -p ~/.config/autostart
cp "$MARK_DIR/config/mark-startup.desktop" ~/.config/autostart/mark-startup.desktop

systemctl --user daemon-reload
systemctl --user enable picom.service mark-daemon.service mark-dashboard.service
systemctl --user restart picom.service mark-daemon.service mark-dashboard.service

sudo apt install -y wmctrl

if command -v xfconf-query &> /dev/null; then
    xfconf-query -c xfce4-keyboard-shortcuts -p "/commands/custom/<Super>m" -n -t string -s "python3 $MARK_DIR/ask.py" || true
    xfconf-query -c xfce4-keyboard-shortcuts -p "/commands/custom/<Super>s" -n -t string -s "python3 $MARK_DIR/ask.py" || true
fi

echo ""
echo "Mark installation complete."
echo "Mark's dashboard is now embedded permanently on your desktop (systemctl --user status mark-dashboard)."
echo "Use the 'Ask Mark' entry at the bottom of the dashboard, or press Super+M to bring it forward."
echo "Say 'hey mark' (once openwakeword/mic are set up) for hands-free activation."
