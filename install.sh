#!/bin/sh
# Instala o Sense8 só para o seu usuário, em ~/.local (sem root).
#   ./install.sh              app, indicador, ícones e atalho no menu
#   ./install.sh --energia    também instala a parte root (ajudante de energia + regra do polkit), via pkexec
set -eu
cd "$(dirname "$(readlink -f "$0")")"

PASTA=$HOME/.local/share/monitor-temperatura
ICONES=$HOME/.local/share/icons/hicolor
ATALHO=$HOME/.local/share/applications/io.github.aaroncrvl.MonitorTemperatura.desktop

# dependências: só avisa, quem instala os pacotes é você
python3 - <<'PY' || echo "aviso: faltam pacotes do GTK4/libadwaita (veja o README: python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1)"
import gi
gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1')
from gi.repository import Adw, Gtk
PY
python3 -c "import gi; gi.require_version('AyatanaAppIndicator3', '0.1')" 2>/dev/null \
    || echo "aviso: sem gir1.2-ayatanaappindicator3-0.1 o indicador da barra não abre (a janela funciona normal)"

mkdir -p "$PASTA/sistema" "$ICONES/scalable/apps" "$ICONES/symbolic/apps" "$(dirname "$ATALHO")"
install -m 0755 src/monitor.py src/bandeja.py "$PASTA/"
install -m 0644 sistema/50-sense8.rules "$PASTA/sistema/"
install -m 0755 sistema/sense8-energia sistema/instalar.sh "$PASTA/sistema/"
install -m 0644 data/icons/hicolor/scalable/apps/*.svg "$ICONES/scalable/apps/"
install -m 0644 data/icons/hicolor/symbolic/apps/*.svg "$ICONES/symbolic/apps/"
sed "s|@PASTA@|$PASTA|g" data/io.github.aaroncrvl.MonitorTemperatura.desktop.in > "$ATALHO"
gtk-update-icon-cache -q -t -f "$ICONES" 2>/dev/null || true
update-desktop-database -q "$(dirname "$ATALHO")" 2>/dev/null || true
echo "Sense8 instalado em $PASTA (procure por Sense8 no menu ou rode: python3 $PASTA/monitor.py)"

if [ "${1:-}" = "--energia" ]; then
    pkexec sh "$PASTA/sistema/instalar.sh"
else
    echo
    echo "Opcional: modos de energia e freio de CPU precisam de uma parte root (veja docs/seguranca.md):"
    echo "  pkexec sh $PASTA/sistema/instalar.sh"
fi
