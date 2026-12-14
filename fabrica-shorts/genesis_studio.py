import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('WebKit2', '4.1')
from gi.repository import Gtk, Gdk, WebKit2

URL = "http://localhost:8080/studio"
# Tamaño para el que está diseñado el panel. Si la ventana es más pequeña, el contenido
# se escala para que quepa entero, sin barras de desplazamiento.
DESIGN_W, DESIGN_H = 1500, 900
MIN_ZOOM = 0.6


class GenesisStudio(Gtk.Window):
    def __init__(self):
        super().__init__(title="GÉNESIS MASTER STUDIO")
        self.set_resizable(True)
        self.set_default_size(1280, 720)
        self.web = WebKit2.WebView()
        self.web.load_uri(URL)
        self.add(self.web)
        self.connect("size-allocate", self.fit_to_window)
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", Gtk.main_quit)
        self.maximize()          # ocupa toda la pantalla al abrirse

    def fit_to_window(self, _widget, allocation):
        zoom = max(MIN_ZOOM, min(1.0, allocation.width / DESIGN_W, allocation.height / DESIGN_H))
        if abs(self.web.get_zoom_level() - zoom) > 0.01:
            self.web.set_zoom_level(zoom)

    def on_key(self, _widget, event):
        # F5: recarga el panel sin caché (tras una actualización).
        if event.keyval == Gdk.KEY_F5:
            self.web.reload_bypass_cache()
            return True
        # F11: alterna pantalla completa real (sin barra de título).
        if event.keyval == Gdk.KEY_F11:
            state = self.get_window().get_state()
            if state & Gdk.WindowState.FULLSCREEN:
                self.unfullscreen()
            else:
                self.fullscreen()
            return True
        return False


win = GenesisStudio()
win.show_all()
Gtk.main()
