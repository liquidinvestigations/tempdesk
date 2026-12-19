#!/bin/sh
# Installs the XP-like look into a rootfs (run inside the rootfs build container).
# Usage: install.sh <B00merang Windows-XP source dir> <this dir>
# - theme "tempdesk-luna" = the Luna variant (GTK2/3 + xfwm4 parts only) + panel.css
# - xfconf defaults in /etc/xdg, so every new user starts with the look
# - wallpaper (rendered from our own SVG) + the start button logo (logo.svg, the brand kit A8 mark) in /usr/share/tempdesk
set -eu
src=$1; here=$2
t=/usr/share/themes/tempdesk-luna
mkdir -p "$t"
for d in gtk-2.0 gtk-3.0 gtk-3.20 xfwm4; do cp -r "$src/Windows XP Luna/$d" "$t/"; done
cp "$src/LICENSE.md" "$t/LICENSE.md"
sed -e 's/^Name=.*/Name=tempdesk Luna/' -e 's/^GtkTheme=.*/GtkTheme=tempdesk-luna/' \
    -e 's/^MetacityTheme=.*/MetacityTheme=tempdesk-luna/' -e 's/^IconTheme=.*/IconTheme=elementary-xfce/' \
    "$src/Windows XP Luna/index.theme" > "$t/index.theme"
for f in "$t/gtk-3.0/gtk.css" "$t/gtk-3.20/gtk.css"; do cat "$here/panel.css" >> "$f"; done
mkdir -p /usr/share/tempdesk /etc/xdg/xfce4/xfconf/xfce-perchannel-xml
rsvg-convert -w 1920 -h 1200 "$here/wallpaper.svg" -o /usr/share/tempdesk/wallpaper.png
cp "$here/logo.svg" /usr/share/tempdesk/logo.svg
cp "$here"/xfconf/*.xml /etc/xdg/xfce4/xfconf/xfce-perchannel-xml/
