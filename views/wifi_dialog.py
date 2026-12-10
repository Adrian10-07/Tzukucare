# views/wifi_dialog.py
"""[WIFI] Modal para ver las redes Wi-Fi cercanas y conectarse (pensado para la pantalla táctil 800x480).

Página 1: lista de redes (toca una para conectarte).
Página 2: contraseña con teclado en pantalla (la Pi no tiene teclado físico).
Toda la comunicación con nmcli está en models/wifi_service.py y corre en un hilo aparte
para que la interfaz no se congele mientras escanea o conecta.
"""
from PyQt5.QtWidgets import (QDialog, QLabel, QVBoxLayout, QHBoxLayout, QFrame, QPushButton,
                             QListWidget, QListWidgetItem, QStackedWidget, QWidget, QLineEdit,
                             QGridLayout, QApplication, QSizePolicy, QAbstractItemView, QScroller)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QSize, QPointF, QRectF, QTimer
from PyQt5.QtGui import QFont, QCursor, QPixmap, QPainter, QColor, QPen, QPainterPath
from models import wifi_service
from views import theme


# ---------- Iconos dibujados (no dependen de fuentes emoji) ----------
def wifi_pixmap(size: int, color: str, nivel: int = 4) -> QPixmap:
    """Icono Wi-Fi clásico (punto + 3 arcos). `nivel` 0-4 resalta arcos según la señal."""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    activo, apagado = QColor(color), QColor(color)
    apagado.setAlpha(60)
    cx, base = size / 2, size * 0.82
    p.setPen(Qt.NoPen)
    p.setBrush(activo if nivel >= 1 else apagado)
    p.drawEllipse(QPointF(cx, base), size * 0.08, size * 0.08)
    grosor = size * 0.105
    for i, radio in enumerate((0.30, 0.52, 0.74), start=2):
        pen = QPen(activo if nivel >= i else apagado, grosor, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        r = size * radio
        p.drawArc(QRectF(cx - r, base - r, 2 * r, 2 * r), 45 * 16, 90 * 16)
    p.end()
    return pix


def candado_pixmap(size: int, color: str) -> QPixmap:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(color), size * 0.12, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(size * 0.28, size * 0.10, size * 0.44, size * 0.50), 0, 180 * 16)
    p.drawLine(QPointF(size * 0.28, size * 0.35), QPointF(size * 0.28, size * 0.45))
    p.drawLine(QPointF(size * 0.72, size * 0.35), QPointF(size * 0.72, size * 0.45))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(size * 0.18, size * 0.44, size * 0.64, size * 0.46), size * 0.1, size * 0.1)
    p.end()
    return pix


def _nivel_senal(senal: int) -> int:
    return 4 if senal >= 75 else 3 if senal >= 50 else 2 if senal >= 25 else 1


# ---------- Hilo para nmcli ----------
class _Tarea(QThread):
    """Ejecuta una función de wifi_service fuera del hilo de la interfaz."""
    listo = pyqtSignal(object, str)  # (resultado, mensaje de error o "")

    def __init__(self, funcion, *args, parent=None):
        super().__init__(parent)
        self._funcion, self._args = funcion, args

    def run(self):
        try:
            self.listo.emit(self._funcion(*self._args), "")
        except wifi_service.WifiError as e:
            self.listo.emit(None, str(e))
        except Exception as e:  # nunca tumbar la interfaz por un fallo de red
            self.listo.emit(None, f"Error inesperado: {e}")


# ---------- Teclado en pantalla ----------
class TecladoPantalla(QWidget):
    """Teclado táctil sencillo que escribe en un QLineEdit."""
    FILAS_LETRAS = ["1234567890", "qwertyuiop", "asdfghjklñ", "zxcvbnm"]
    FILAS_SIMBOLOS = ["~`^<>¡¿°|€", "!@#$%&*()-", "_=+[]{};:'", "\".,?/\\"]

    def __init__(self, destino: QLineEdit, compacto: bool, parent=None):
        super().__init__(parent)
        self._destino = destino
        self._mayus = False
        self._simbolos = False
        self._alto = 40 if compacto else 46
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(5)
        for col in range(20):
            self._grid.setColumnStretch(col, 1)
        self._construir()

    def _boton(self, texto, nombre="key"):
        b = QPushButton(texto)
        b.setObjectName(nombre)
        b.setFocusPolicy(Qt.NoFocus)  # el foco se queda en el campo de contraseña
        b.setFixedHeight(self._alto)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        b.setFont(theme.font(12, QFont.Bold))
        b.setAutoRepeat(nombre == "key_borrar")
        return b

    def _construir(self):
        while self._grid.count():
            w = self._grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        filas = self.FILAS_SIMBOLOS if self._simbolos else self.FILAS_LETRAS
        # Rejilla de 20 columnas: cada tecla ocupa 2; la última fila va desplazada media tecla
        for r, fila in enumerate(filas):
            offset = 0 if r < 3 else 1
            for i, c in enumerate(fila):
                letra = c.upper() if self._mayus and not self._simbolos else c
                b = self._boton(letra)
                b.clicked.connect(lambda _=False, t=letra: self._escribir(t))
                self._grid.addWidget(b, r, offset + i * 2, 1, 2)
            if r == 3:
                borrar = self._boton("⌫", "key_borrar")
                borrar.clicked.connect(self._destino.backspace)
                inicio = offset + len(fila) * 2
                self._grid.addWidget(borrar, r, inicio, 1, 20 - inicio)
        r = len(filas)
        mayus = self._boton("ABC" if not self._mayus else "abc", "key_mod")
        mayus.setEnabled(not self._simbolos)
        mayus.clicked.connect(self._alternar_mayus)
        sim = self._boton("#+=" if not self._simbolos else "abc", "key_mod")
        sim.clicked.connect(self._alternar_simbolos)
        espacio = self._boton("espacio", "key_mod")
        espacio.clicked.connect(lambda: self._escribir(" "))
        self._grid.addWidget(mayus, r, 0, 1, 4)
        self._grid.addWidget(sim, r, 4, 1, 4)
        self._grid.addWidget(espacio, r, 8, 1, 12)

    def _escribir(self, texto):
        self._destino.insert(texto)
        if self._mayus and not self._simbolos:  # como en el celular: una sola mayúscula
            self._mayus = False
            self._construir()

    def _alternar_mayus(self):
        self._mayus = not self._mayus
        self._construir()

    def _alternar_simbolos(self):
        self._simbolos = not self._simbolos
        self._construir()


# ---------- Fila de la lista ----------
class _FilaRed(QWidget):
    def __init__(self, red: wifi_service.RedWifi, compacto: bool, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 4, 12, 4)
        lay.setSpacing(12)
        color = theme.TURQUESA_OSC if red.conectada else theme.TEXTO
        icono = QLabel()
        icono.setPixmap(wifi_pixmap(26 if compacto else 30, color, _nivel_senal(red.senal)))
        textos = QVBoxLayout()
        textos.setSpacing(0)
        nombre = QLabel(red.ssid)
        nombre.setFont(theme.font(12 if compacto else 13, QFont.Bold))
        if red.conectada:
            nombre.setStyleSheet(f"color: {theme.TURQUESA_OSC};")
        detalles = []
        if red.conectada:
            detalles.append("Conectada")
        elif red.guardada:
            detalles.append("Guardada")
        detalles.append("Abierta" if red.abierta else f"Segura ({red.seguridad})")
        detalles.append(f"Señal {red.senal}%")
        sub = QLabel(" · ".join(detalles))
        sub.setObjectName("muted")
        sub.setFont(theme.font(9))
        textos.addWidget(nombre)
        textos.addWidget(sub)
        lay.addWidget(icono)
        lay.addLayout(textos, 1)
        if not red.abierta:
            candado = QLabel()
            candado.setPixmap(candado_pixmap(18, theme.TEXTO_SUAVE))
            lay.addWidget(candado)
        for w in self.findChildren(QLabel):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)


# ---------- Modal ----------
class WifiDialog(QDialog):
    """Modal Wi-Fi. Emite `red_cambiada(ssid)` al conectarse a una red."""
    red_cambiada = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Redes Wi-Fi")
        self.setModal(True)
        self._tareas = []
        self._redes = []
        self._red_elegida = None
        self._disponible = self._area_disponible()
        self._compacto = self._disponible.height() < 600  # pantalla oficial 7" (800x480)
        self.setMinimumWidth(min(640, self._disponible.width() - 20))
        self._init_ui()
        self._ajustar_a_pantalla()
        QTimer.singleShot(0, self.buscar_redes)

    # ---------- Construcción ----------
    def _init_ui(self):
        self.setStyleSheet(theme.dialog_qss() + self._qss(self._compacto))
        layout = QVBoxLayout(self)
        if self._compacto:
            layout.setContentsMargins(14, 8, 14, 10)
            layout.setSpacing(6)
        else:
            layout.setContentsMargins(22, 18, 22, 18)
            layout.setSpacing(10)

        self._paginas = QStackedWidget()
        self._paginas.addWidget(self._pagina_lista())
        self._paginas.addWidget(self._pagina_contrasena())
        layout.addWidget(self._paginas, 1)

    def _titulo(self, texto):
        lbl = QLabel(texto)
        lbl.setObjectName("dialog_title")
        lbl.setFont(theme.font(14 if self._compacto else 17, QFont.Bold))
        return lbl

    def _pagina_lista(self) -> QWidget:
        pagina = QWidget()
        lay = QVBoxLayout(pagina)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6 if self._compacto else 10)

        cabecera = QHBoxLayout()
        icono = QLabel()
        icono.setPixmap(wifi_pixmap(24, theme.TURQUESA_OSC))
        cabecera.addWidget(icono)
        cabecera.addWidget(self._titulo("Redes Wi-Fi"))
        cabecera.addStretch()
        self.btn_buscar = QPushButton("Buscar de nuevo")
        self.btn_buscar.setObjectName("btn_outline")
        self.btn_buscar.setCursor(QCursor(Qt.PointingHandCursor))
        self.btn_buscar.setFont(theme.font(10, QFont.Bold))
        self.btn_buscar.clicked.connect(self.buscar_redes)
        cabecera.addWidget(self.btn_buscar)

        self.lbl_estado = QLabel("")
        self.lbl_estado.setObjectName("muted")
        self.lbl_estado.setFont(theme.font(10))
        self.lbl_estado.setWordWrap(True)

        self.lista = QListWidget()
        self.lista.setObjectName("wifi_list")
        self.lista.setSelectionMode(QAbstractItemView.NoSelection)
        self.lista.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.lista.setFocusPolicy(Qt.NoFocus)
        QScroller.grabGesture(self.lista.viewport(), QScroller.LeftMouseButtonGesture)  # deslizar con el dedo
        self.lista.itemClicked.connect(self._on_red_tocada)

        botones = QHBoxLayout()
        self.btn_encender = QPushButton("Encender Wi-Fi")
        self.btn_encender.setObjectName("btn_primary")
        self.btn_encender.setFont(theme.font(11, QFont.Bold))
        self.btn_encender.clicked.connect(self._encender_wifi)
        self.btn_encender.hide()
        cerrar = QPushButton("Cerrar")
        cerrar.setObjectName("btn_secondary")
        cerrar.setCursor(QCursor(Qt.PointingHandCursor))
        cerrar.setFont(theme.font(11, QFont.Bold))
        cerrar.clicked.connect(self.reject)
        botones.addWidget(self.btn_encender)
        botones.addStretch()
        botones.addWidget(cerrar)

        lay.addLayout(cabecera)
        lay.addWidget(self.lbl_estado)
        lay.addWidget(self.lista, 1)
        lay.addLayout(botones)
        return pagina

    def _pagina_contrasena(self) -> QWidget:
        pagina = QWidget()
        lay = QVBoxLayout(pagina)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6 if self._compacto else 10)

        self.lbl_red = self._titulo("")
        self.lbl_red.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        fila = QHBoxLayout()
        fila.setSpacing(8)
        self.txt_contrasena = QLineEdit()
        self.txt_contrasena.setObjectName("password")
        self.txt_contrasena.setPlaceholderText("Contraseña de la red")
        self.txt_contrasena.setEchoMode(QLineEdit.Password)
        self.txt_contrasena.setFont(theme.font(13, QFont.Bold))
        self.txt_contrasena.returnPressed.connect(self._conectar_con_contrasena)
        self.txt_contrasena.textChanged.connect(self._validar_contrasena)
        self.btn_ver = QPushButton("Mostrar")
        self.btn_ver.setObjectName("btn_outline")
        self.btn_ver.setCheckable(True)
        self.btn_ver.setFocusPolicy(Qt.NoFocus)
        self.btn_ver.setFont(theme.font(10, QFont.Bold))
        self.btn_ver.toggled.connect(self._mostrar_contrasena)
        fila.addWidget(self.txt_contrasena, 1)
        fila.addWidget(self.btn_ver)

        self.lbl_error = QLabel("")
        self.lbl_error.setObjectName("status_warn")
        self.lbl_error.setFont(theme.font(10, QFont.Bold))
        self.lbl_error.setWordWrap(True)

        teclado = TecladoPantalla(self.txt_contrasena, self._compacto)

        botones = QHBoxLayout()
        volver = QPushButton("Volver")
        volver.setObjectName("btn_secondary")
        volver.setFocusPolicy(Qt.NoFocus)
        volver.setFont(theme.font(11, QFont.Bold))
        volver.clicked.connect(self._volver_a_lista)
        self.btn_conectar = QPushButton("Conectar")
        self.btn_conectar.setObjectName("btn_primary")
        self.btn_conectar.setFocusPolicy(Qt.NoFocus)
        self.btn_conectar.setFont(theme.font(11, QFont.Bold))
        self.btn_conectar.clicked.connect(self._conectar_con_contrasena)
        botones.addWidget(self.lbl_error, 1)
        botones.addWidget(volver)
        botones.addWidget(self.btn_conectar)

        lay.addWidget(self.lbl_red)
        lay.addLayout(fila)
        lay.addWidget(teclado)
        lay.addStretch()
        lay.addLayout(botones)
        return pagina

    # ---------- Escaneo ----------
    def buscar_redes(self):
        if not wifi_service.disponible():
            self._estado("No se encontró nmcli. El Wi-Fi solo se puede configurar en la Raspberry Pi.", error=True)
            self.btn_buscar.setEnabled(False)
            return
        self.btn_buscar.setEnabled(False)
        self.btn_encender.hide()
        self._estado("Buscando redes cercanas…")
        self._ejecutar(self._on_redes, wifi_service.escanear)

    def _on_redes(self, redes, error):
        self.btn_buscar.setEnabled(True)
        if error:
            self._estado(error, error=True)
            if "apagado" in error:
                self.btn_encender.show()
            return
        self._redes = redes
        self.lista.clear()
        for red in redes:
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, 50 if self._compacto else 58))
            item.setData(Qt.UserRole, red)
            self.lista.addItem(item)
            self.lista.setItemWidget(item, _FilaRed(red, self._compacto))
        actual = next((r.ssid for r in redes if r.conectada), "")
        if not redes:
            self._estado("No se encontraron redes. Toca «Buscar de nuevo».")
        elif actual:
            self._estado(f"Conectada a «{actual}». Toca otra red para cambiar.")
        else:
            self._estado("Sin conexión. Toca una red para conectarte.")

    def _encender_wifi(self):
        self.btn_encender.setEnabled(False)
        self._estado("Encendiendo Wi-Fi…")

        def listo(_, error):
            self.btn_encender.setEnabled(True)
            if error:
                self._estado(error, error=True)
            else:
                QTimer.singleShot(2500, self.buscar_redes)  # da tiempo a que el adaptador arranque
        self._ejecutar(listo, wifi_service.encender_wifi)

    # ---------- Conexión ----------
    def _on_red_tocada(self, item):
        if self._ocupado():
            return
        red = item.data(Qt.UserRole)
        if red.conectada:
            self._estado(f"Ya estás conectada a «{red.ssid}».")
            return
        if red.empresarial:
            self._estado("Las redes empresariales (802.1X, usuario y contraseña) no se pueden "
                         "configurar desde aquí.", error=True)
            return
        self._red_elegida = red
        if red.abierta or red.guardada:
            self._conectar(red, None)
        else:
            self.lbl_red.setText(f"Conectar a «{red.ssid}»")
            self.txt_contrasena.clear()
            self.lbl_error.setText("")
            self.btn_ver.setChecked(False)
            self._validar_contrasena("")
            self._paginas.setCurrentIndex(1)
            self.txt_contrasena.setFocus()

    def _validar_contrasena(self, texto):
        self.btn_conectar.setEnabled(len(texto) >= 8)  # WPA exige mínimo 8 caracteres
        if self.lbl_error.text() and not self._ocupado():
            self.lbl_error.setText("")

    def _mostrar_contrasena(self, ver):
        self.txt_contrasena.setEchoMode(QLineEdit.Normal if ver else QLineEdit.Password)
        self.btn_ver.setText("Ocultar" if ver else "Mostrar")

    def _conectar_con_contrasena(self):
        if self._red_elegida and len(self.txt_contrasena.text()) >= 8 and not self._ocupado():
            self._conectar(self._red_elegida, self.txt_contrasena.text())

    def _conectar(self, red, contrasena):
        mensaje = f"Conectando a «{red.ssid}»…"
        if self._paginas.currentIndex() == 1:
            self.lbl_error.setObjectName("muted")
            self.lbl_error.setText(mensaje)
            self.lbl_error.setStyle(self.lbl_error.style())
            self.btn_conectar.setEnabled(False)
        else:
            self._estado(mensaje)
        self.lista.setEnabled(False)
        self.btn_buscar.setEnabled(False)

        def listo(_, error):
            self.lista.setEnabled(True)
            self.btn_buscar.setEnabled(True)
            if error:
                if self._paginas.currentIndex() == 1:
                    self.lbl_error.setObjectName("status_warn")
                    self.lbl_error.setText(error)
                    self.lbl_error.setStyle(self.lbl_error.style())
                    self.btn_conectar.setEnabled(True)
                elif red.guardada and "Contraseña" in error:
                    # La contraseña guardada ya no sirve (la cambiaron en el router): pedirla
                    red.perfil = ""
                    self._on_red_tocada_red(red)
                else:
                    self._estado(error, error=True)
                return
            self.red_cambiada.emit(red.ssid)
            self._volver_a_lista()
            self._estado(f"Conectada a «{red.ssid}».")
            QTimer.singleShot(1500, self.buscar_redes)
        self._ejecutar(listo, wifi_service.conectar, red.ssid, contrasena, red.perfil)

    def _on_red_tocada_red(self, red):
        for i in range(self.lista.count()):
            if self.lista.item(i).data(Qt.UserRole) is red:
                self._on_red_tocada(self.lista.item(i))
                return

    def _volver_a_lista(self):
        self.txt_contrasena.clear()
        self._paginas.setCurrentIndex(0)

    # ---------- Utilidades ----------
    def _estado(self, texto, error=False):
        self.lbl_estado.setObjectName("status_warn" if error else "muted")
        self.lbl_estado.setText(texto)
        self.lbl_estado.setStyle(self.lbl_estado.style())  # reaplica la hoja de estilo

    def _ocupado(self) -> bool:
        return any(t.isRunning() for t in self._tareas)

    def _ejecutar(self, al_terminar, funcion, *args):
        tarea = _Tarea(funcion, *args, parent=self)
        tarea.listo.connect(al_terminar)
        tarea.finished.connect(lambda: self._tareas.remove(tarea) if tarea in self._tareas else None)
        self._tareas.append(tarea)
        tarea.start()

    def done(self, r):
        for t in list(self._tareas):  # espera a nmcli para no destruir un hilo en marcha
            t.listo.disconnect()
            t.wait(3000)
        super().done(r)

    def _area_disponible(self):
        pantalla = None
        padre = self.parentWidget()
        if padre is not None and hasattr(padre, "screen"):
            pantalla = padre.screen()
        if pantalla is None:
            pantalla = QApplication.primaryScreen()
        return pantalla.availableGeometry()

    def _ajustar_a_pantalla(self):
        """Ocupa casi toda la pantalla pequeña (lista larga + teclado) y se centra."""
        disp = self._disponible
        alto_max = disp.height() - 40   # barra de título de la ventana
        ancho_max = disp.width() - 20
        self.setMaximumSize(ancho_max, alto_max)
        ancho = min(720, ancho_max)
        alto = alto_max if self._compacto else min(560, alto_max)
        self.resize(ancho, alto)
        x = disp.x() + (disp.width() - ancho) // 2
        y = disp.y() + max(0, (disp.height() - alto - 30) // 2)
        self.move(x, y)

    @staticmethod
    def _qss(compacto: bool) -> str:
        alto_tecla = 40 if compacto else 46
        return f"""
            QListWidget#wifi_list {{
                background: #FFFFFF;
                border: 1px solid {theme.BORDE};
                border-radius: 14px;
                padding: 4px;
                outline: none;
            }}
            QListWidget#wifi_list::item {{
                border-bottom: 1px solid {theme.CELESTE_CLARO};
                border-radius: 0px;
            }}
            QListWidget#wifi_list::item:hover {{ background: {theme.CELESTE_CLARO}; }}
            QListWidget#wifi_list:disabled {{ background: {theme.FONDO_ABAJO}; }}
            QLineEdit#password {{
                background: #FFFFFF;
                border: 2px solid {theme.CELESTE};
                border-radius: 12px;
                padding: 6px 12px;
                min-height: 28px;
                color: {theme.TEXTO};
            }}
            QLineEdit#password:focus {{ border-color: {theme.TURQUESA}; }}
            QPushButton#key, QPushButton#key_mod, QPushButton#key_borrar {{
                background: #FFFFFF;
                color: {theme.TEXTO};
                border: 1px solid {theme.BORDE};
                border-radius: 8px;
                padding: 0px;
                min-height: {alto_tecla}px;
                max-height: {alto_tecla}px;
            }}
            QPushButton#key_mod, QPushButton#key_borrar {{ background: {theme.CELESTE_CLARO}; }}
            QPushButton#key:pressed, QPushButton#key_mod:pressed, QPushButton#key_borrar:pressed {{
                background: {theme.TURQUESA}; color: #FFFFFF;
            }}
            QPushButton#key_mod:disabled {{ color: {theme.CELESTE}; }}
            QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
            QScrollBar::handle:vertical {{ background: {theme.CELESTE}; border-radius: 4px; min-height: 30px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
        """
