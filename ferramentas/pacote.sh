#!/bin/sh
# Monta o pacote .deb do Sense8 (Debian 12+, Ubuntu 23.04+).
#   ferramentas/pacote.sh [pasta-de-saída]   gera <saída>/sense8.deb (padrão: dist/)
set -eu
cd "$(dirname "$(readlink -f "$0")")/.."
saida=${1:-dist}
versao=$(sed -n 's/^## \[\([0-9][0-9.]*\)\].*/\1/p' CHANGELOG.md | head -n 1)
raiz=$(mktemp -d)
trap 'rm -rf "$raiz"' EXIT
chmod 0755 "$raiz"
umask 022
app=$raiz/usr/share/sense8
icones=$raiz/usr/share/icons/hicolor
mkdir -p "$raiz/DEBIAN" "$raiz/usr/bin" "$raiz/usr/share/applications" "$raiz/usr/share/doc/sense8" \
         "$app/sistema" "$icones/scalable/apps" "$icones/symbolic/apps"

install -m 0755 src/monitor.py src/bandeja.py "$app/"
install -m 0755 sistema/sense8-energia sistema/instalar.sh "$app/sistema/"
install -m 0644 sistema/50-sense8.rules "$app/sistema/"
install -m 0644 data/icons/hicolor/scalable/apps/*.svg "$icones/scalable/apps/"
install -m 0644 data/icons/hicolor/symbolic/apps/*.svg "$icones/symbolic/apps/"
install -m 0644 LICENSE "$raiz/usr/share/doc/sense8/copyright"
sed "s|@PASTA@|/usr/share/sense8|g" data/io.github.aaroncrvl.MonitorTemperatura.desktop.in \
    > "$raiz/usr/share/applications/io.github.aaroncrvl.MonitorTemperatura.desktop"
printf '#!/bin/sh\nexec python3 /usr/share/sense8/monitor.py "$@"\n' > "$raiz/usr/bin/sense8"
chmod 0755 "$raiz/usr/bin/sense8"

cat > "$raiz/DEBIAN/control" <<FIM
Package: sense8
Version: $versao
Architecture: all
Maintainer: AaronCrvl <AaronCrvl@users.noreply.github.com>
Section: utils
Priority: optional
Depends: python3, python3-gi, python3-gi-cairo, python3-cairo, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.2)
Recommends: gir1.2-ayatanaappindicator3-0.1, pkexec | policykit-1
Suggests: xdotool, wmctrl, pulseaudio-utils, tlp
Homepage: https://github.com/AaronCrvl/Sense8
Description: monitor de temperatura com contramedidas contra o calor
 Freia a CPU e pausa processos antes que o notebook chegue ao limite.
FIM

mkdir -p "$saida"
dpkg-deb --root-owner-group --build "$raiz" "$saida/sense8.deb"
