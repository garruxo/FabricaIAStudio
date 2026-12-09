import tkinter as tk

import pytest

from desktop_clipboard import editor, install


def test_linux_clipboard_menu_and_keyboard():
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("Requiere un servidor X para Tk")
    try:
        install(root)
        frame, text = editor(root, height=5)
        frame.pack()
        root.update()
        text.focus_force()
        payload = "Guión — cámara, acción, pingüino.\n" * 250
        root.clipboard_clear()
        root.clipboard_append(payload)
        text.event_generate("<Button-3>", x=5, y=5, rootx=60, rooty=60)
        root.update()
        menu = next(child for child in text.winfo_children() if isinstance(child, tk.Menu))
        assert menu.winfo_ismapped()
        menu.invoke(2)
        menu.unpost()
        assert text.get("1.0", "end-1c") == payload
        text.event_generate("<Control-a>")
        text.event_generate("<Control-x>")
        assert text.get("1.0", "end-1c") == ""
        text.event_generate("<Control-v>")
        assert text.get("1.0", "end-1c") == payload
        text.configure(state="disabled")
        text.event_generate("<<Paste>>")
        assert text.get("1.0", "end-1c") == payload
    finally:
        root.destroy()
