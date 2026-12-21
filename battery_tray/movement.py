"""Tells which mouse is moving, so a mouse can be read as soon as it wakes up.

Uses Windows' raw input, which names the device behind each mouse message. Nothing is opened or
sent. A fast mouse causes thousands of messages a second, so we stop listening after the first
one and listen again after PAUSE seconds.
"""
import ctypes
import logging
import threading
from ctypes import wintypes

log = logging.getLogger(__name__)

PAUSE = 2.0
WM_INPUT, WM_TIMER = 0x00FF, 0x0113
RIDEV_REMOVE, RIDEV_INPUTSINK = 0x00000001, 0x00000100
RID_HEADER, RIDI_DEVICENAME = 0x10000005, 0x20000007
HWND_MESSAGE = -3


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usage_page", wintypes.USHORT), ("usage", wintypes.USHORT),
                ("flags", wintypes.DWORD), ("target", wintypes.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("size", wintypes.DWORD),
                ("device", wintypes.HANDLE), ("wparam", wintypes.WPARAM)]


user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
    wintypes.HINSTANCE, wintypes.LPVOID]
user32.RegisterRawInputDevices.argtypes = [
    ctypes.POINTER(RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
user32.GetRawInputData.argtypes = [
    wintypes.HANDLE, wintypes.UINT, wintypes.LPVOID, ctypes.POINTER(wintypes.UINT), wintypes.UINT]
user32.GetRawInputDeviceInfoW.argtypes = [
    wintypes.HANDLE, wintypes.UINT, wintypes.LPVOID, ctypes.POINTER(wintypes.UINT)]
user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, wintypes.LPVOID]
user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]


def _listen(hwnd, on):
    device = RAWINPUTDEVICE(1, 2, RIDEV_INPUTSINK if on else RIDEV_REMOVE, hwnd if on else None)
    if not user32.RegisterRawInputDevices(ctypes.byref(device), 1, ctypes.sizeof(device)):
        raise ctypes.WinError(ctypes.get_last_error())


def _device_name(message):
    header, size = RAWINPUTHEADER(), wintypes.UINT(ctypes.sizeof(RAWINPUTHEADER))
    user32.GetRawInputData(message.lParam, RID_HEADER, ctypes.byref(header), ctypes.byref(size),
                           ctypes.sizeof(header))
    name, length = ctypes.create_unicode_buffer(512), wintypes.UINT(512)
    if header.device:                   # 0 = input made by software
        user32.GetRawInputDeviceInfoW(header.device, RIDI_DEVICENAME, name, ctypes.byref(length))
    return name.value.lower()


def _run(on_move):
    try:
        hwnd = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, HWND_MESSAGE, None, None,
                                      None)
        _listen(hwnd, True)
        listening, message = True, wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_INPUT and listening:
                name = _device_name(message)
                _listen(hwnd, False)
                listening = False
                user32.SetTimer(hwnd, 1, int(PAUSE * 1000), None)
                if name:
                    on_move(name)
            elif message.message == WM_TIMER:
                user32.KillTimer(hwnd, 1)
                _listen(hwnd, True)
                listening = True
            user32.DispatchMessageW(ctypes.byref(message))
    except Exception:                   # the regular polling still works without this
        log.exception("movement detection stopped")


def watch(on_move):
    """Call on_move(device path) from a thread of its own, at most every PAUSE seconds."""
    threading.Thread(target=_run, args=(on_move,), name="movement", daemon=True).start()
