"""One tray icon per device, on top of pystray's Windows backend."""
import ctypes
import io
import logging
import sys
import threading
import time
import uuid
import winreg
from ctypes import wintypes

import pystray
from PIL import Image
from pystray import Menu, MenuItem
from pystray._util import win32

from . import icons, settings, settings_window

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.GetDpiForWindow.argtypes = [wintypes.HWND]
user32.CreateIconFromResourceEx.argtypes = [
    ctypes.c_char_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.CreateIconFromResourceEx.restype = wintypes.HICON
user32.DestroyIcon.argtypes = [wintypes.HICON]

SM_CXSMICON = 49
NIF_GUID = 0x20


def taskbar_is_light():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "SystemUsesLightTheme")[0] == 1
    except OSError:
        return False


def tray_icon_size():
    """Physical pixels of a tray icon at the taskbar's own scaling."""
    taskbar = user32.FindWindowW("Shell_TrayWnd", None)
    dpi = (user32.GetDpiForWindow(taskbar) if taskbar else 0) or 96
    return user32.GetSystemMetricsForDpi(SM_CXSMICON, dpi) or 16


def make_hicon(image):
    """HICON with exactly the image's pixels. The caller destroys it."""
    buf = io.BytesIO()
    image.save(buf, format="ICO", sizes=[image.size], bitmap_format="bmp")
    bits = buf.getvalue()[22:]          # skip the file header and its one entry
    handle = user32.CreateIconFromResourceEx(bits, len(bits), True, 0x00030000, *image.size, 0)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


class TrayIcon(pystray.Icon):
    """pystray icon with a stable id, and frames at the exact tray size.

    pystray loads icons at 32 px and lets Windows rescale them. It also gives every icon the
    id 0, by a wrong field name (hID). We use a GUID, which Windows ties to the program's path,
    so the path is part of it.
    """

    def __init__(self, key, menu):
        # before super(): these are used by the methods overridden below
        guid = uuid.uuid5(uuid.NAMESPACE_URL, f"MyBatteryTray|{sys.executable.lower()}|{key}")
        self.guid = win32.NOTIFYICONDATAW.GUID.from_buffer_copy(guid.bytes_le)
        self._lock = threading.RLock()
        self._frames = []
        self._added = False             # `visible` is set too late for show_frame()
        # pystray insists on an image before showing; set_frames() supplies the real ones
        super().__init__("MyBatteryTray", icon=Image.new("RGBA", (1, 1)), title="", menu=menu)

    def _message(self, code, flags, **kwargs):
        with self._lock:
            if code == win32.NIM_ADD:   # one left by a crash would block the new one
                self._message(win32.NIM_DELETE, 0)
            if flags & win32.NIF_ICON:  # the caller's may have been replaced and freed since
                kwargs["hIcon"] = self._icon_handle
            done = win32.Shell_NotifyIcon(code, win32.NOTIFYICONDATAW(
                cbSize=ctypes.sizeof(win32.NOTIFYICONDATAW), hWnd=self._hwnd,
                guidItem=self.guid, uFlags=flags | NIF_GUID, **kwargs))
            if code in (win32.NIM_ADD, win32.NIM_DELETE):
                self._added = bool(done) and code == win32.NIM_ADD
        if not done and code == win32.NIM_ADD:
            raise OSError("Windows did not add the icon")   # App.show() tries again

    def _assert_icon_handle(self):
        pass                            # set_frames() owns the handles

    def _release_icon(self):
        pass

    def set_frames(self, images):
        new = [make_hicon(image) for image in images]
        with self._lock:
            old, self._frames = self._frames, new
            self.show_frame(0)
            for handle in old:
                user32.DestroyIcon(handle)

    def show_frame(self, index):
        with self._lock:
            self._icon_handle = self._frames[index % len(self._frames)]
            if self._added:
                try:
                    self._message(win32.NIM_MODIFY, win32.NIF_ICON, hIcon=self._icon_handle)
                except OSError as e:    # the taskbar is restarting; pystray re-adds the icon
                    log.debug("icon update: %s", e)

    def set_tooltip(self, text):
        text = text[:127]
        if text != self.title:
            try:
                self.title = text
            except OSError as e:
                log.debug("tooltip update: %s", e)


def ask_name(current, done):
    """Show a small rename window; calls done(name) if a name was confirmed."""
    def window():
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
        root.title("Rename device")
        root.resizable(False, False)
        root.attributes("-topmost", True)
        value = tk.StringVar(root, current)

        def confirm(_event=None):
            name = value.get().strip()
            root.destroy()
            if name:
                done(name)

        frame = ttk.Frame(root, padding=12)
        frame.grid()
        entry = ttk.Entry(frame, textvariable=value, width=36)
        entry.grid(columnspan=2, pady=(0, 10))
        ttk.Button(frame, text="OK", command=confirm).grid(row=1, column=0)
        ttk.Button(frame, text="Cancel", command=root.destroy).grid(row=1, column=1)
        root.bind("<Return>", confirm)
        root.bind("<Escape>", lambda _event: root.destroy())
        settings_window.center(root)

        def focus():
            root.focus_force()
            entry.focus_set()
            entry.select_range(0, "end")
        root.after(50, focus)
        root.mainloop()

    settings_window.in_own_thread(window)


class App:
    """Keeps the tray in step with a list of devices.

    Only the thread in run() draws; menu callbacks and the poller change state and wake it.
    """

    def __init__(self, config, save=lambda config: None):
        self.config, self.save = config, save
        self.devices = {}
        self.check_now = lambda: None
        self.configurable = frozenset()     # keys of the mice with a Settings window
        self.configure = None               # Poller.configure
        self.open_windows = set()
        self.wake = threading.Event()
        self.quitting = False
        self.icons = {}
        self.drawn = {}                 # key -> what its frames were rendered from

    def update(self, devices):
        """Replace the devices; called by the poller's thread."""
        self.devices = {d.key: d for d in devices}
        self.wake.set()

    def name(self, device):
        return self.config["names"].get(device.key, device.name)

    # ---- menu actions, called on an icon's own thread
    def rename(self, key):
        def done(name):
            self.config["names"][key] = name
            self.save(self.config)
            self.wake.set()
        ask_name(self.name(self.devices[key]), done)

    def mouse_settings(self, key):
        if key not in self.open_windows:
            self.open_windows.add(key)
            settings_window.show(
                self.name(self.devices[key]),
                lambda changes, done: self.configure(key, changes, done),
                closed=lambda: self.open_windows.discard(key))

    def hide(self, key):
        if key not in self.config["hidden"]:
            self.config["hidden"].append(key)
            self.save(self.config)
        self.wake.set()

    def letter_color(self, key):
        return None if key in self.config["plain_letters"] else icons.LETTERS.get(key)

    def toggle_color(self, key):
        plain = self.config["plain_letters"]
        plain.remove(key) if key in plain else plain.append(key)
        self.save(self.config)
        self.wake.set()

    def toggle_autostart(self):
        try:
            settings.set_autostart(not settings.autostart_enabled())
        except OSError:
            log.exception("autostart not changed")

    def quit(self):
        self.quitting = True
        self.wake.set()

    def menu(self, key):
        items = []
        if key in self.devices:
            items = [MenuItem("Rename device...", lambda: self.rename(key)),
                     MenuItem("Hide device", lambda: self.hide(key)),
                     Menu.SEPARATOR]
        if key in icons.LETTERS:
            what = "Letters in mouse color" if self.devices[key].label else "Symbol in color"
            items.insert(1, MenuItem(what, lambda: self.toggle_color(key),
                                     checked=lambda _item: self.letter_color(key) is not None))
        items.insert(0, MenuItem("Update battery %", lambda: self.check_now()))
        if key in self.configurable:    # default: bold, and a left click on the icon does it too
            items.insert(0, MenuItem("Settings...", lambda: self.mouse_settings(key), default=True))
        return Menu(*items, MenuItem(
            "Start with Windows", lambda: self.toggle_autostart(),
            checked=lambda _item: settings.autostart_enabled(),
            enabled=settings.can_autostart()),
                    MenuItem("Quit", lambda: self.quit()))

    # ---- drawing
    def center_text(self, device):
        if self.config["center"] == "label":
            return device.label
        if self.config["center"] == "percent":
            return "?" if device.reading.percent is None else str(device.reading.percent)
        return ""

    def refresh(self):
        size, light = tray_icon_size(), taskbar_is_light()
        wanted = {k: d for k, d in self.devices.items() if k not in self.config["hidden"]}
        for key in [k for k in self.icons if k not in wanted and (k or wanted)]:
            self.icons.pop(key).stop()
            self.drawn.pop(key, None)
        for key, device in wanted.items():
            r = device.reading
            self.show(key, device.tooltip(self.name(device)), dict(
                percent=r.percent, charging=r.charging, connected=r.connected,
                text=self.center_text(device), kind=device.kind, size=size, light=light,
                low=self.config["low"], critical=self.config["critical"],
                color=self.letter_color(key)))
        if not wanted:                  # keep the menu, and so Quit, reachable
            self.show("", "Battery Tray - no devices", dict(
                percent=None, text="-", size=size, light=light))

    def show(self, key, tooltip, look):
        icon = self.icons.get(key)
        if icon is None:
            icon = self.icons[key] = TrayIcon(key or "none", self.menu(key))
        if self.drawn.get(key) != look:
            count = icons.BREATH_FRAMES if self.animated(look) else 1
            icon.set_frames([icons.render(opacity=icons.breath(i / count), **look)
                             for i in range(count)])
            self.drawn[key] = look
        icon.set_tooltip(tooltip)
        if not hasattr(icon, "started"):
            icon.started = time.monotonic()
            icon.run_detached()
        elif not icon.visible and time.monotonic() - icon.started > 5:
            try:                        # the taskbar was not ready, as can happen at sign-in
                icon.visible = True
            except OSError as e:
                log.debug("icon not added yet: %s", e)

    @staticmethod
    def animated(look):
        return bool(look.get("charging") and look.get("connected") and look["percent"] is not None)

    def run(self):
        step = icons.BREATH_SECONDS / icons.BREATH_FRAMES
        checked = 0.0
        try:
            while not self.quitting:
                now = time.monotonic()
                if self.wake.is_set() or now - checked > 2:     # also theme and scaling changes
                    self.wake.clear()
                    self.refresh()
                    checked = now
                breathing = [k for k, look in self.drawn.items() if self.animated(look)]
                for key in breathing:
                    self.icons[key].show_frame(int(now / step))
                self.wake.wait(step if breathing else 2)
        finally:
            for icon in self.icons.values():
                icon.stop()
