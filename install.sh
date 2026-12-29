#!/bin/sh
# Installs the app for the current user and starts it at login.
set -eu
cd "$(dirname "$0")"
data="${XDG_DATA_HOME:-$HOME/.local/share}/screenpad-widgets"
autostart="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
mkdir -p "$data" "$autostart"
cp board.py media.py metrics.py screen.py screenpad_widgets.py spotify.py touchpad.py style.css "$data/"
cat > "$autostart/dev.screenpad.Widgets.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ScreenPad Widgets
Exec=/usr/bin/python3 "$data/screenpad_widgets.py"
Icon=input-touchpad
X-GNOME-Autostart-enabled=true
EOF
echo "Installed in $data. The app will start at your next login."
