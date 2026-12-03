#!/bin/sh
# Remove o Sense8 do seu usuário.
#   ./uninstall.sh            app, indicador, ícones, atalho e o início automático
#   ./uninstall.sh --tudo     também apaga histórico, logs e configurações (~/.local/state e ~/.config)
#   ./uninstall.sh --energia  também remove a parte root (ajudante + regra do polkit), via pkexec
set -eu

if pgrep -f 'monitor-temperatura/(monitor|bandeja)\.py' >/dev/null 2>&1; then
    echo "Feche o Sense8 antes (menu > Sair): ao sair ele retoma os processos pausados e solta o freio da CPU." >&2
    exit 1
fi

PASTA=$HOME/.local/share/monitor-temperatura
ICONES=$HOME/.local/share/icons/hicolor
rm -rf "$PASTA"
rm -f "$ICONES/scalable/apps/io.github.aaroncrvl.MonitorTemperatura.svg" \
      "$ICONES/symbolic/apps/io.github.aaroncrvl.MonitorTemperatura-symbolic.svg" \
      "$ICONES"/symbolic/apps/io.github.aaroncrvl.Sense8-*-symbolic.svg \
      "$HOME/.local/share/applications/io.github.aaroncrvl.MonitorTemperatura.desktop" \
      "$HOME/.config/autostart/io.github.aaroncrvl.MonitorTemperatura.desktop"
gtk-update-icon-cache -q -t -f "$ICONES" 2>/dev/null || true
echo "Sense8 removido"

for op in "$@"; do
    case "$op" in
        --tudo)
            rm -rf "$HOME/.local/state/monitor-temperatura" "$HOME/.config/monitor-temperatura"
            echo "histórico e configurações apagados" ;;
        --energia)
            pkexec sh -c 'rm -f /usr/local/bin/sense8-energia /etc/polkit-1/rules.d/50-sense8.rules'
            echo "ajudante de energia e regra do polkit removidos" ;;
    esac
done
