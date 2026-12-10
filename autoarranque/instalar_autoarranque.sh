#!/bin/bash
# Instala TzukuCare como servicio de systemd. Ejecútalo DESDE la carpeta del proyecto
# (donde está main.py), con tu usuario normal (no con sudo):
#     bash autoarranque/instalar_autoarranque.sh
set -e
AQUI="$(cd "$(dirname "$0")" && pwd)"
CARPETA="$(pwd)"
USUARIO="$(id -un)"
UID_USUARIO="$(id -u)"

if [ ! -f "$CARPETA/main.py" ]; then
    echo "No encuentro main.py en $CARPETA. Entra primero a la carpeta del proyecto (cd ...)."
    exit 1
fi
if [ "$USUARIO" = "root" ]; then
    echo "Ejecútalo con tu usuario normal, sin sudo (el script pide sudo cuando lo necesita)."
    exit 1
fi

# Python: usa el entorno virtual si existe
if [ -x "$CARPETA/venv/bin/python" ]; then PY="$CARPETA/venv/bin/python"
elif [ -x "$CARPETA/.venv/bin/python" ]; then PY="$CARPETA/.venv/bin/python"
else PY="$(command -v python3)"; fi

echo "Usuario:  $USUARIO (UID $UID_USUARIO)"
echo "Carpeta:  $CARPETA"
echo "Python:   $PY"

# 1. Genera el servicio con tus datos
TMP="$(mktemp)"
sed -e "s|/home/TU_USUARIO/tzukucare/venv/bin/python|$PY|" \
    -e "s|/home/TU_USUARIO/tzukucare|$CARPETA|" \
    -e "s|/home/TU_USUARIO|$HOME|" \
    -e "s|TU_USUARIO|$USUARIO|" \
    -e "s|/run/user/1000|/run/user/$UID_USUARIO|" \
    "$AQUI/tzukucare.service" > "$TMP"
sudo install -m 644 "$TMP" /etc/systemd/system/tzukucare.service
rm -f "$TMP"

# 2. Permiso para cambiar el Wi-Fi desde el servicio (botón Wi-Fi)
sudo install -m 644 "$AQUI/50-tzukucare-wifi.rules" /etc/polkit-1/rules.d/50-tzukucare-wifi.rules
groups "$USUARIO" | grep -qw netdev || sudo usermod -aG netdev "$USUARIO"

# 3. Activa el servicio
sudo systemctl daemon-reload
sudo systemctl enable tzukucare.service
echo
echo "Listo. Reinicia con:  sudo reboot"
echo "Ver si está corriendo:  systemctl status tzukucare"
echo "Ver los mensajes:       journalctl -u tzukucare -f"
