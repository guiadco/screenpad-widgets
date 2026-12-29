#!/bin/sh
# Installe l'app pour l'utilisateur courant et la lance à l'ouverture de session.
set -eu
cd "$(dirname "$0")"
data="${XDG_DATA_HOME:-$HOME/.local/share}/screenpad-widgets"
autostart="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
mkdir -p "$data" "$autostart"
cp board.py media.py metrics.py screen.py screenpad_widgets.py spotify.py touchpad.py style.css "$data/"
cat > "$autostart/dev.screenpad.Widgets.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Widgets ScreenPad
Exec=/usr/bin/python3 "$data/screenpad_widgets.py"
Icon=input-touchpad
X-GNOME-Autostart-enabled=true
EOF
echo "Installé dans $data. L'app démarrera à la prochaine ouverture de session."
