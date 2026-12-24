"""The window with one mouse's own settings. Nothing is sent to the mouse before Apply."""
import gc
import queue
import threading


def in_own_thread(build):
    """Run build(), which shows a tkinter window until it is closed.

    A thread of its own: opened from a menu callback, a window would run inside the tray icon's
    window procedure and never receive the keyboard.
    """
    def run():
        try:
            build()
        finally:
            gc.collect()    # tkinter objects must be freed by the thread that made them
    threading.Thread(target=run, daemon=True).start()


def center(root):
    root.update_idletasks()
    root.eval("tk::PlaceWindow . center")
    root.lift()
    root.focus_force()


def differences(settings, chosen):
    """What to send: the values in `chosen` that differ from the mouse's."""
    return {s.key: chosen[s.key] for s in settings
            if s.key in chosen and chosen[s.key] != s.value}


def show(name, configure, closed=lambda: None):
    """configure(changes, done) asks the mouse and calls done(list of Setting, or an error
    text) from another thread."""
    def build():
        try:
            _window(name, configure)
        finally:
            closed()
    in_own_thread(build)


def _window(name, configure):
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.title(f"{name} - settings")
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=16)
    frame.grid()
    fields = ttk.Frame(frame)
    fields.grid(sticky="ew")
    status = ttk.Label(frame, wraplength=root.winfo_fpixels("3.2i"))
    status.grid(sticky="w", pady=(12, 12))
    buttons = ttk.Frame(frame)
    buttons.grid(sticky="e")

    answers = queue.Queue()             # filled by the poller's thread
    settings, inputs = [], {}           # inputs: key -> (variable, text -> value)
    asked = {}

    def send(changes):
        asked.clear()
        asked.update(changes)
        apply.state(["disabled"])
        status["text"] = "Saving..." if changes else "Reading the mouse..."
        configure(changes, answers.put)

    def listen():
        try:
            answer = answers.get_nowait()
        except queue.Empty:
            pass
        else:
            apply.state(["!disabled"])
            if isinstance(answer, str):
                status["text"] = answer
                apply["text"] = "Apply" if settings else "Try again"
            else:
                fill(answer)
        root.after(100, listen)

    def fill(answer):
        first = not settings
        settings[:] = answer
        for s in settings:
            if s.key not in inputs:
                row = len(inputs)
                ttk.Label(fields, text=s.label).grid(row=row, column=0, sticky="w",
                                                     padx=(0, 24), pady=4)
                add_input(row, s)
            variable, _ = inputs[s.key]
            variable.set(s.value if isinstance(s.value, bool) else s.text(s.value))
        kept = [s for s in settings if s.key in asked and s.value != asked[s.key]]
        if kept:
            status["text"] = "The mouse did not accept: " + ", ".join(
                f"{s.label} (still {s.text(s.value)})" for s in kept)
        else:
            status["text"] = "Saved in the mouse." if asked else ""
        apply["text"] = "Apply"
        if first:
            center(root)

    def add_input(row, s):
        if isinstance(s.value, bool):
            variable = tk.BooleanVar(root)
            widget = ttk.Checkbutton(fields, variable=variable)
            inputs[s.key] = variable, bool
        else:
            variable = tk.StringVar(root)
            texts = {s.text(value): value for value in s.choices}
            typed = texts | {str(value): value for value in s.choices}      # without the unit
            inputs[s.key] = variable, lambda text: typed.get(text.strip())
            if s.typed:
                widget = ttk.Spinbox(fields, textvariable=variable, width=14,
                                     values=list(texts))
            else:
                widget = ttk.Combobox(fields, textvariable=variable, width=14,
                                      values=list(texts), state="readonly")
                widget.bind("<<ComboboxSelected>>", lambda _e: widget.selection_clear())
        # the wheel would change a value by accident
        widget.bind("<MouseWheel>", lambda _event: "break")
        widget.grid(row=row, column=1, sticky="w", pady=4)

    def confirm(_event=None):
        if apply.instate(["disabled"]):
            return
        chosen = {key: convert(variable.get()) for key, (variable, convert) in inputs.items()}
        for s in settings:
            if chosen[s.key] is None:
                status["text"] = f"{s.label}: {s.hint}"
                return
        changes = differences(settings, chosen)
        if changes or not settings:
            send(changes)
        else:
            status["text"] = "Nothing to change."

    apply = ttk.Button(buttons, text="Apply", command=confirm)
    apply.grid(row=0, column=0, padx=(0, 8))
    ttk.Button(buttons, text="Close", command=root.destroy).grid(row=0, column=1)
    root.bind("<Return>", confirm)
    root.bind("<Escape>", lambda _event: root.destroy())
    send({})
    listen()
    center(root)
    root.mainloop()
