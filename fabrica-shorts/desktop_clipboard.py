"""Native Tk editing events for the desktop and its dialogs."""
import tkinter as tk


def install(root):
    def editable(widget):
        return str(widget.cget("state")) == "normal" and not (
            "show" in widget.keys() and widget.cget("show"))

    def select_all(widget):
        if isinstance(widget, tk.Text):
            widget.tag_add("sel", "1.0", "end-1c")
        else:
            widget.selection_range(0, "end")
        return "break"

    def popup(event):
        widget = event.widget
        if not editable(widget):
            return
        widget.focus_set()
        previous = widget.children.get("genesismenu")
        if previous is not None:
            previous.destroy()
        menu = tk.Menu(widget, name="genesismenu", tearoff=False)
        for label, action in (("Cortar", "Cut"), ("Copiar", "Copy"), ("Pegar", "Paste")):
            menu.add_command(label=label, command=lambda action=action: widget.event_generate(f"<<{action}>>"))
        menu.add_separator()
        menu.add_command(label="Seleccionar todo", command=lambda: select_all(widget))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    for tag in ("Text", "Entry", "TEntry", "TCombobox", "Spinbox", "TSpinbox"):
        root.bind_class(tag, "<Button-3>", popup, add="+")
        root.bind_class(tag, "<Control-a>", lambda event: select_all(event.widget))
        for key, action in (("x", "Cut"), ("c", "Copy"), ("v", "Paste")):
            def shortcut(event, action=action):
                if action == "Copy" or editable(event.widget):
                    event.widget.event_generate(f"<<{action}>>")
                return "break"
            root.bind_class(tag, f"<Control-{key}>", shortcut)


def editor(parent, **options):
    frame = tk.Frame(parent)
    text = tk.Text(frame, wrap="word", **options)
    scrollbar = tk.Scrollbar(frame, command=text.yview)
    text.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)
    return frame, text
