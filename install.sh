#!/bin/sh
# Установка: зависимости, сервис systemd --user, команда layoutfix-toggle
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
command -v pacman >/dev/null && sudo pacman -S --needed wtype python-evdev libnotify
id -nG | grep -qw input || { echo "Добавь себя в группу input: sudo usermod -aG input $USER и перелогинься"; }
mkdir -p ~/.config/systemd/user ~/.local/bin
sed "s|%h/layoutfix|$DIR|" "$DIR/layoutfix.service" > ~/.config/systemd/user/layoutfix.service
install -m755 "$DIR/layoutfix-toggle" ~/.local/bin/layoutfix-toggle
systemctl --user daemon-reload
systemctl --user enable --now layoutfix.service
echo "Готово: journalctl --user -u layoutfix -f"
