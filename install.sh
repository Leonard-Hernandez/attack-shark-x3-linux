#!/bin/sh
# Links x3ctl into ~/.local and installs the udev rule. Pass --no-udev to skip sudo.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
bin="$HOME/.local/bin"
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

mkdir -p "$bin" "$apps"
ln -sfn "$here/x3ctl.py" "$bin/x3ctl"
ln -sfn "$here/x3ctl_gui.py" "$bin/x3ctl-gui"
cat > "$apps/io.github.x3ctl.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Attack Shark X3
Comment=Configure the Attack Shark X3 mouse
Exec="$bin/x3ctl-gui"
Icon=input-mouse
Categories=Settings;HardwareSettings;
Keywords=mouse;dpi;polling;
EOF

if [ "${1:-}" != "--no-udev" ]; then
    sudo install -Dm644 "$here/70-x3ctl.rules" /etc/udev/rules.d/70-x3ctl.rules
    sudo udevadm control --reload-rules
    sudo udevadm trigger --subsystem-match=hidraw --action=add
    sudo udevadm settle --timeout=5
fi
echo "Installed. Try: $bin/x3ctl status"
