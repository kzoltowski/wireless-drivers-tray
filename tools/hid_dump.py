"""List every HID collection Windows exposes. Read-only, standard library only.

    py -3.12 tools/hid_dump.py             all devices
    py -3.12 tools/hid_dump.py 3710 373b   only these vendor ids

Collections are opened with no read or write access, so this only asks Windows for
descriptors: no report is sent to a device, and vendor software is not disturbed.
Serial numbers are not printed. "in/out/feat" are report lengths in bytes, including
the report id.
"""
import ctypes as C
import re
import sys
from ctypes import wintypes as W

hid = C.WinDLL("hid")
setupapi = C.WinDLL("setupapi", use_last_error=True)
kernel32 = C.WinDLL("kernel32", use_last_error=True)

INVALID_HANDLE = C.c_void_p(-1).value
DIGCF_PRESENT_INTERFACE = 0x02 | 0x10
HIDP_STATUS_SUCCESS = 0x00110000


class GUID(C.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", C.c_ubyte * 8)]


class InterfaceData(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("guid", GUID), ("flags", W.DWORD), ("reserved", C.c_void_p)]


class Attributes(C.Structure):
    _fields_ = [("Size", W.ULONG), ("vid", W.USHORT), ("pid", W.USHORT), ("version", W.USHORT)]


class Caps(C.Structure):
    _fields_ = [("usage", W.USHORT), ("page", W.USHORT), ("in_len", W.USHORT),
                ("out_len", W.USHORT), ("feat_len", W.USHORT), ("rest", W.USHORT * 27)]


setupapi.SetupDiGetClassDevsW.restype = C.c_void_p
setupapi.SetupDiGetClassDevsW.argtypes = [C.POINTER(GUID), W.LPCWSTR, W.HWND, W.DWORD]
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    C.c_void_p, C.c_void_p, C.POINTER(GUID), W.DWORD, C.POINTER(InterfaceData)]
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    C.c_void_p, C.POINTER(InterfaceData), C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.c_void_p]
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [C.c_void_p]
kernel32.CreateFileW.restype = C.c_void_p
kernel32.CreateFileW.argtypes = [
    W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, C.c_void_p]
kernel32.CloseHandle.argtypes = [C.c_void_p]
hid.HidD_GetHidGuid.argtypes = [C.POINTER(GUID)]
hid.HidD_GetHidGuid.restype = None
hid.HidD_GetAttributes.argtypes = [C.c_void_p, C.POINTER(Attributes)]
hid.HidD_GetProductString.argtypes = [C.c_void_p, C.c_void_p, W.ULONG]
hid.HidD_GetPreparsedData.argtypes = [C.c_void_p, C.POINTER(C.c_void_p)]
hid.HidD_FreePreparsedData.argtypes = [C.c_void_p]
hid.HidP_GetCaps.argtypes = [C.c_void_p, C.POINTER(Caps)]
hid.HidP_GetCaps.restype = C.c_ulong
for _f in (hid.HidD_GetAttributes, hid.HidD_GetProductString, hid.HidD_GetPreparsedData):
    _f.restype = C.c_ubyte              # BOOLEAN is one byte


def paths():
    guid = GUID()
    hid.HidD_GetHidGuid(C.byref(guid))
    devs = setupapi.SetupDiGetClassDevsW(C.byref(guid), None, None, DIGCF_PRESENT_INTERFACE)
    if devs == INVALID_HANDLE:
        raise C.WinError(C.get_last_error())
    try:
        index = 0
        item = InterfaceData(cbSize=C.sizeof(InterfaceData))
        while setupapi.SetupDiEnumDeviceInterfaces(devs, None, C.byref(guid), index, C.byref(item)):
            index += 1
            need = W.DWORD()
            setupapi.SetupDiGetDeviceInterfaceDetailW(
                devs, C.byref(item), None, 0, C.byref(need), None)
            buf = C.create_string_buffer(need.value)
            # cbSize of SP_DEVICE_INTERFACE_DETAIL_DATA_W; the path starts at offset 4
            C.cast(buf, C.POINTER(W.DWORD))[0] = 8 if C.sizeof(C.c_void_p) == 8 else 6
            if setupapi.SetupDiGetDeviceInterfaceDetailW(
                    devs, C.byref(item), buf, need, None, None):
                yield C.wstring_at(C.addressof(buf) + 4)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(devs)


def describe(path):
    handle = kernel32.CreateFileW(path, 0, 3, None, 3, 0, None)
    if handle == INVALID_HANDLE:
        return None
    try:
        attrs = Attributes(Size=C.sizeof(Attributes))
        if not hid.HidD_GetAttributes(handle, C.byref(attrs)):
            return None
        name = C.create_unicode_buffer(127)
        if not hid.HidD_GetProductString(handle, name, C.sizeof(name)):
            name.value = ""
        caps, data = Caps(), C.c_void_p()
        if hid.HidD_GetPreparsedData(handle, C.byref(data)):
            try:
                if hid.HidP_GetCaps(data, C.byref(caps)) != HIDP_STATUS_SUCCESS:
                    caps = Caps()
            finally:
                hid.HidD_FreePreparsedData(data)
        return attrs, name.value.strip(), caps
    finally:
        kernel32.CloseHandle(handle)


def main():
    try:
        wanted = {int(a, 16) for a in sys.argv[1:]}
    except ValueError:
        sys.exit("Vendor ids must be hexadecimal, for example: 3710 373b")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    rows, failed = [], 0
    for path in paths():
        info = describe(path)
        if info is None:
            failed += 1
            continue
        attrs, name, caps = info
        if wanted and attrs.vid not in wanted:
            continue
        mi = re.search(r"&mi_([0-9a-f]{2})", path, re.I)
        # Windows' own instance id; tells two identical dongles apart
        instance = path.split("#")[2] if path.count("#") >= 2 else ""
        rows.append((attrs.vid, attrs.pid, int(mi[1], 16) if mi else -1, instance,
                     caps.page, caps.usage, caps.in_len, caps.out_len, caps.feat_len, name))
    print("VID:PID    if  usage      in/out/feat   instance              product")
    for vid, pid, mi, inst, page, usage, i, o, f, name in sorted(rows):
        print(f"{vid:04x}:{pid:04x}  {mi if mi >= 0 else '-':>2}  {page:04x}:{usage:04x}  "
              f"{f'{i}/{o}/{f}':<12}  {inst:<20}  {name}")
    print(f"\n{len(rows)} collections" + (f", {failed} could not be opened" if failed else ""))


if __name__ == "__main__":
    main()
