"""Spanish and English texts for the interface."""
import re

LANGUAGES = {"es": "Español", "en": "English"}

TEXT = {
    # key: (es, en)
    "battery": ("Batería", "Battery"), "dpi": ("DPI", "DPI"), "light": ("Luz", "Light"),
    "performance": ("Rendimiento", "Performance"), "buttons": ("Botones", "Buttons"),
    "apply": ("Aplicar", "Apply"), "reload": ("Leer el mouse de nuevo", "Read the mouse again"),
    "original": ("Configuración original", "Original settings"),
    "original_tip": ("Carga la configuración guardada antes del primer cambio. Aplica para enviarla al mouse.",
                     "Loads the settings saved before the first change. Apply to send them to the mouse."),
    "made_by": ("Hecho por Leonard Hernandez", "Made by Leonard Hernandez"),
    "usb": ("Cable USB", "USB cable"), "wireless": ("Receptor de 2,4 GHz", "2.4 GHz receiver"),
    "disconnected": ("Desconectado", "Disconnected"), "connecting": ("Leyendo el mouse…", "Reading the mouse…"),
    "grant": ("Dar acceso", "Grant access"), "retry": ("Leer de nuevo", "Read again"),
    "no_access": ("Tu usuario todavía no tiene acceso al mouse", "Your user cannot access the mouse yet"),
    "saved": ("Cambios guardados y verificados en el mouse", "Changes saved and verified on the mouse"),
    "unchanged": ("No hay cambios por aplicar", "There are no changes to apply"),
    "original_loaded": ("Configuración original cargada. Aplica para enviarla.",
                        "Original settings loaded. Apply to send them."),
    # Battery
    "charge": ("Carga", "Charge"), "condition": ("Condición", "Condition"), "state": ("Estado", "State"),
    "connection": ("Conexión", "Connection"), "last_report": ("Último dato del mouse", "Last report from the mouse"),
    "awake": ("Despierto", "Awake"), "asleep": ("Dormido", "Asleep"), "waiting": ("Esperando datos", "Waiting for data"),
    "charging": ("Conectado por cable", "Connected by cable"),
    "good": ("Buena", "Good"), "medium": ("Media", "Medium"), "low": ("Baja", "Low"), "critical": ("Crítica", "Critical"),
    "unknown": ("Sin datos", "No data"), "now": ("ahora", "now"), "ago": ("hace {} s", "{} s ago"),
    "battery_note": ("El mouse informa la carga en pasos de 10 % y solo por el receptor. No informa ciclos, voltaje ni desgaste.",
                     "The mouse reports its charge in steps of 10% and only through the receiver. "
                     "It does not report cycles, voltage or wear."),
    "find_level": ("Tu mouse tiene {} % de batería. {}", "Your mouse has {}% battery. {}"),
    "tip_good": ("Puedes seguir sin cargarlo.", "No need to charge it yet."),
    "tip_medium": ("Aguanta, pero ten el cable a mano.", "It will hold, but keep the cable close."),
    "tip_low": ("Conéctalo pronto.", "Plug it in soon."),
    "tip_critical": ("Conéctalo ahora.", "Plug it in now."),
    "find_cable": ("Está conectado por cable. Por cable el mouse no informa su nivel de carga.",
                   "It is connected by cable. The mouse does not report its charge level over the cable."),
    "find_waiting": ("Esperando el primer dato. Mueve el mouse si está dormido.",
                     "Waiting for the first report. Move the mouse if it is asleep."),
    "find_disconnected": ("No encuentro el mouse. Conecta el cable o el receptor.",
                          "The mouse was not found. Connect the cable or the receiver."),
    "saving": ("Ahorro de energía", "Power saving"),
    "sleep": ("Dormir después de (min)", "Sleep after (min)"),
    "deep_sleep": ("Sueño profundo después de (min)", "Deep sleep after (min)"),
    # DPI
    "find_dpi": ("Estás en el nivel {}, a {} DPI. El botón recorre {} niveles.",
                 "You are on stage {}, at {} DPI. The button cycles through {} stages."),
    "stages": ("Niveles", "Stages"), "stage": ("Nivel {}", "Stage {}"),
    "stages_note": ("El punto elige el nivel activo y el interruptor lo incluye en el recorrido del botón.",
                    "The dot picks the active stage and the switch includes it in the button's cycle."),
    "active_tip": ("Nivel activo", "Active stage"), "color_tip": ("Color del nivel", "Stage color"),
    "cycle_tip": ("Incluir en el recorrido", "Include in the cycle"),
    # Light
    "mode": ("Modo", "Mode"), "color": ("Color", "Color"), "brightness": ("Brillo", "Brightness"),
    "speed": ("Velocidad", "Speed"),
    "mode0": ("Apagada", "Off"), "mode1": ("Color fijo", "Static color"), "mode2": ("Respiración", "Breathing"),
    "mode3": ("Neón", "Neon"), "mode4": ("Respiración multicolor", "Color breathing"),
    "mode5": ("Color del nivel de DPI", "DPI stage color"),
    "mode6": ("Respiración con el color del nivel", "Breathing, DPI stage color"),
    "keep": ("Conservar el actual ({})", "Keep the current one ({})"),
    "find_light": ("Modo guardado en el mouse: {}, con brillo {} de 8.",
                   "Mode stored on the mouse: {}, at brightness {} of 8."),
    "light_note": ("En los modos por nivel, cada color se elige en la página DPI.",
                   "In the stage modes, each color is picked on the DPI page."),
    # Performance
    "sensor": ("Sensor", "Sensor"), "response": ("Respuesta", "Response"),
    "polling": ("Tasa de sondeo", "Polling rate"), "lod": ("Altura de despegue", "Lift-off distance"),
    "motion_sync": ("Sincronización de movimiento", "Motion sync"), "ripple": ("Control de ondulación", "Ripple control"),
    "angle_snap": ("Ajuste de ángulo", "Angle snapping"), "debounce": ("Antirrebote del clic (ms)", "Click debounce (ms)"),
    "find_performance": ("El mouse informa su posición {} veces por segundo, una cada {} ms.",
                         "The mouse reports its position {} times per second, once every {} ms."),
    # Buttons
    "find_factory": ("Los 5 botones tienen su función de fábrica.", "All 5 buttons have their factory function."),
    "find_custom": ("Botones con una función distinta a la de fábrica: {} de 5.",
                    "Buttons with a non-factory function: {} of 5."),
    "assignments": ("Funciones", "Assignments"), "shortcut": ("Atajo de teclado", "Keyboard shortcut"),
    "shortcut_note": ("Para un atajo, escribe las teclas unidas con +, como ctrl+shift+s.",
                      "For a shortcut, type the keys joined with +, such as ctrl+shift+s."),
    "b_left": ("Izquierdo", "Left"), "b_right": ("Derecho", "Right"), "b_middle": ("Rueda", "Wheel"),
    "b_forward": ("Lateral adelante", "Side forward"), "b_back": ("Lateral atrás", "Side back"),
    "a_off": ("Desactivado", "Disabled"), "a_left": ("Clic izquierdo", "Left click"),
    "a_right": ("Clic derecho", "Right click"), "a_middle": ("Clic central", "Middle click"),
    "a_back": ("Atrás", "Back"), "a_forward": ("Adelante", "Forward"), "a_double-click": ("Doble clic", "Double click"),
    "a_fire": ("Disparo", "Fire"), "a_scroll-up": ("Rueda arriba", "Scroll up"),
    "a_scroll-down": ("Rueda abajo", "Scroll down"), "a_dpi-cycle": ("Recorrer DPI", "Cycle DPI"),
    "a_dpi-up": ("Subir DPI", "DPI up"), "a_dpi-down": ("Bajar DPI", "DPI down"),
    "a_media-player": ("Reproductor", "Media player"), "a_previous-track": ("Pista anterior", "Previous track"),
    "a_next-track": ("Pista siguiente", "Next track"), "a_play-pause": ("Reproducir o pausar", "Play or pause"),
    "a_stop": ("Detener", "Stop"), "a_mute": ("Silenciar", "Mute"), "a_volume-up": ("Subir volumen", "Volume up"),
    "a_volume-down": ("Bajar volumen", "Volume down"), "a_calculator": ("Calculadora", "Calculator"),
}

# x3ctl reports errors in English; these are the Spanish versions.
ERRORS = [
    (r"DPI stage (\d) is not enabled", r"El nivel activo ({0}) está fuera del recorrido. Inclúyelo o elige otro."),
    (r"at least one button must stay.*", "Al menos un botón debe conservar el clic izquierdo."),
    (r"unknown shortcut '(.*)' .*", "No reconozco el atajo «{0}». Prueba con ctrl+shift+s."),
    (r"debounce must be.*", "El antirrebote debe ser un número par de 2 a 50 ms."),
    (r"no Attack Shark X3 found", "No encuentro el mouse. Conecta el cable o el receptor."),
    (r"the mouse did not answer.*", "El mouse no respondió. Muévelo para despertarlo y lee de nuevo."),
    (r"report 0x(\w+) was sent but.*", "El mouse no guardó el cambio (bloque {0}). Aplica de nuevo."),
    (r"access was not granted", "No se dio el acceso."),
    (r"bad checksum.*|unrecognized.*|unsupported.*|invalid polling.*", "El mouse respondió con datos que no reconozco."),
    (r".*No such file or directory.*", "No existe una configuración original guardada."),
]


def text(language, key, *args):
    value = TEXT[key][language == "en"]
    return value.format(*args) if args else value


def error_text(language, message):
    if language == "es":
        for pattern, spanish in ERRORS:
            match = re.fullmatch(pattern, message)
            if match:
                return spanish.format(*match.groups())
    return message
