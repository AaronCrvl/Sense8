#!/bin/sh
# Instala o ajudante de energia do Sense8 e a regra do polkit (rode com: pkexec sh ~/.local/share/monitor-temperatura/sistema/instalar.sh)
# A regra libera só o usuário que chamou o pkexec (ou o sudo)
set -eu
pasta=$(dirname "$(readlink -f "$0")")
if [ -n "${PKEXEC_UID:-}" ]; then
    usuario=$(id -nu "$PKEXEC_UID")
else
    usuario=${SUDO_USER:-}
fi
case "$usuario" in ''|root|*[!a-zA-Z0-9._-]*) echo "rode com pkexec ou sudo a partir do seu usuário" >&2; exit 2 ;; esac
install -o root -g root -m 0755 "$pasta/sense8-energia" /usr/local/bin/sense8-energia
sed "s/@USUARIO@/$usuario/g" "$pasta/50-sense8.rules" > /etc/polkit-1/rules.d/50-sense8.rules
chown root:root /etc/polkit-1/rules.d/50-sense8.rules
chmod 0644 /etc/polkit-1/rules.d/50-sense8.rules
echo "ajudante instalado; regra do polkit liberada para $usuario"
