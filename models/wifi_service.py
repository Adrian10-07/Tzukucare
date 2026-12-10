# models/wifi_service.py
"""[WIFI] Escaneo y conexión a redes Wi-Fi con nmcli (NetworkManager).

Raspberry Pi OS Bookworm usa NetworkManager por defecto, así que `nmcli` ya viene instalado.
Este módulo NO usa Qt ni toca el detector/Firebase: solo ejecuta nmcli y devuelve datos.

En Windows (o si no hay nmcli) todas las funciones fallan con WifiError y la interfaz
muestra un aviso. Para probar la interfaz sin Raspberry: define TZUKU_WIFI_DEMO=1.
"""
import os
import shutil
import subprocess
from dataclasses import dataclass

TIMEOUT_ESCANEO_SEG = 25
TIMEOUT_CONEXION_SEG = 45
DEMO = os.environ.get("TZUKU_WIFI_DEMO") == "1"


class WifiError(Exception):
    """Error con un mensaje listo para mostrar al usuario."""


@dataclass
class RedWifi:
    ssid: str
    senal: int          # 0-100
    seguridad: str      # "" si es abierta, p. ej. "WPA2", "WPA1 WPA2", "WPA3"
    conectada: bool = False
    perfil: str = ""        # nombre del perfil guardado en NetworkManager ("" si no hay)

    @property
    def guardada(self) -> bool:
        return bool(self.perfil)

    @property
    def abierta(self) -> bool:
        return self.seguridad.strip() in ("", "--")

    @property
    def empresarial(self) -> bool:
        return "802.1X" in self.seguridad


# ---------- Utilidades ----------
def disponible() -> bool:
    return DEMO or shutil.which("nmcli") is not None


def _nmcli(args, timeout=15) -> str:
    if DEMO:
        raise WifiError("Modo demo")
    if shutil.which("nmcli") is None:
        raise WifiError("No se encontró nmcli. El Wi-Fi solo se puede configurar en la Raspberry Pi.")
    try:
        r = subprocess.run(["nmcli"] + list(args), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise WifiError("NetworkManager tardó demasiado en responder. Intenta de nuevo.")
    if r.returncode != 0:
        raise WifiError(_mensaje_amigable(r.stderr or r.stdout))
    return r.stdout


def _mensaje_amigable(err: str) -> str:
    e = (err or "").strip()
    bajo = e.lower()
    if "secrets were required" in bajo or "password" in bajo and "invalid" in bajo \
            or "802-11-wireless-security.psk" in bajo:
        return "Contraseña incorrecta. Revísala e inténtalo de nuevo."
    if "not authorized" in bajo or "insufficient privileges" in bajo:
        return ("Sin permiso para cambiar el Wi-Fi. Revisa la sección de permisos "
                "en la guía de autoarranque (regla de polkit).")
    if "no network with ssid" in bajo:
        return "La red ya no está al alcance. Vuelve a buscar redes."
    if "timeout" in bajo or "timed out" in bajo:
        return "La conexión tardó demasiado. Acércate al router e inténtalo de nuevo."
    if "no wi-fi device" in bajo or "no suitable device" in bajo:
        return "No se encontró el adaptador Wi-Fi de la Raspberry."
    return e.replace("Error: ", "") or "No se pudo completar la operación."


def _dividir_terse(linea: str):
    """Divide una línea de `nmcli -t` respetando los ':' escapados como '\\:'."""
    campos, actual, escape = [], [], False
    for c in linea:
        if escape:
            actual.append(c)
            escape = False
        elif c == "\\":
            escape = True
        elif c == ":":
            campos.append("".join(actual))
            actual = []
        else:
            actual.append(c)
    campos.append("".join(actual))
    return campos


# ---------- Consultas ----------
def wifi_encendido() -> bool:
    if DEMO:
        return True
    return _nmcli(["radio", "wifi"]).strip().lower() == "enabled"


def encender_wifi():
    if not DEMO:
        _nmcli(["radio", "wifi", "on"])


def red_actual() -> str:
    """SSID de la red conectada ahora, o "" si no hay. No lanza errores."""
    if DEMO:
        return "Casa_Tzuku"
    try:
        salida = _nmcli(["-t", "-f", "ACTIVE,SSID", "device", "wifi", "list", "--rescan", "no"])
    except WifiError:
        return ""
    for linea in salida.splitlines():
        campos = _dividir_terse(linea)
        if len(campos) >= 2 and campos[0] == "yes":
            return campos[1]
    return ""


def perfiles_guardados() -> dict:
    """{SSID: nombre del perfil} de las redes guardadas. El nombre del perfil puede no ser
    el SSID, p. ej. 'preconfigured' cuando el Wi-Fi se configuró desde Raspberry Pi Imager."""
    if DEMO:
        return {"Casa_Tzuku": "Casa_Tzuku"}
    perfiles = {}
    for linea in _nmcli(["-t", "-f", "NAME,TYPE", "connection", "show"]).splitlines():
        campos = _dividir_terse(linea)
        if len(campos) >= 2 and campos[1] == "802-11-wireless":
            try:
                ssid = _dividir_terse(_nmcli(["-g", "802-11-wireless.ssid", "connection", "show",
                                              "id", campos[0]]).strip())
            except WifiError:
                continue
            ssid = ":".join(ssid)  # -g también escapa los ':'
            if ssid:
                perfiles.setdefault(ssid, campos[0])
    return perfiles


def escanear() -> list:
    """Busca redes y las devuelve ordenadas: conectada primero, luego por señal."""
    if DEMO:
        import time
        time.sleep(1.2)
        return [
            RedWifi("Casa_Tzuku", 86, "WPA2", conectada=True, perfil="Casa_Tzuku"),
            RedWifi("INFINITUM_5G_A1B2", 72, "WPA2"),
            RedWifi("Laboratorio INAOE", 61, "WPA2 802.1X"),
            RedWifi("Vecino:Pedro", 44, "WPA1 WPA2"),
            RedWifi("Cafe libre", 30, ""),
            RedWifi("TP-Link_9F3C", 12, "WPA3"),
        ]
    if not wifi_encendido():
        raise WifiError("El Wi-Fi está apagado.")
    salida = _nmcli(["-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY",
                     "device", "wifi", "list", "--rescan", "yes"], timeout=TIMEOUT_ESCANEO_SEG)
    try:
        guardadas = perfiles_guardados()
    except WifiError:
        guardadas = {}
    redes = {}
    for linea in salida.splitlines():
        campos = _dividir_terse(linea)
        if len(campos) < 4 or not campos[1]:
            continue  # redes ocultas (sin nombre)
        en_uso, ssid, senal, seguridad = campos[0] == "*", campos[1], campos[2], campos[3]
        try:
            senal = int(senal)
        except ValueError:
            senal = 0
        previa = redes.get(ssid)  # la misma red puede salir varias veces (2.4/5 GHz, repetidores)
        if previa is None or senal > previa.senal:
            redes[ssid] = RedWifi(ssid, senal, seguridad, en_uso or bool(previa and previa.conectada),
                                  guardadas.get(ssid, ""))
        elif en_uso:
            previa.conectada = True
    return sorted(redes.values(), key=lambda r: (not r.conectada, -r.senal))


# ---------- Acciones ----------
def conectar(ssid: str, contrasena: str = None, perfil: str = ""):
    """Conecta a una red. Con `perfil` usa la contraseña guardada; sin contraseña: red abierta."""
    if DEMO:
        import time
        time.sleep(1.5)
        if contrasena is not None and len(contrasena) < 8:
            raise WifiError("Contraseña incorrecta. Revísala e inténtalo de nuevo.")
        return
    if perfil and not contrasena:
        _nmcli(["connection", "up", "id", perfil], timeout=TIMEOUT_CONEXION_SEG)
        return
    args = ["device", "wifi", "connect", ssid]
    if contrasena:
        args += ["password", contrasena]
    try:
        _nmcli(args, timeout=TIMEOUT_CONEXION_SEG)
    except WifiError:
        if not perfil:
            # nmcli puede dejar un perfil a medias con la contraseña mala: se borra
            try:
                _nmcli(["connection", "delete", "id", ssid])
            except WifiError:
                pass
        raise


def olvidar(ssid: str):
    """Borra el perfil guardado de esa red (la próxima vez pedirá contraseña)."""
    if DEMO:
        return
    perfil = perfiles_guardados().get(ssid)
    if perfil:
        _nmcli(["connection", "delete", "id", perfil])
