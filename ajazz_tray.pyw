# -*- coding: utf-8 -*-
"""Tray battery monitor for the AJAZZ AJ139 V2 MC mouse.

Works over both the 2.4 GHz receiver (A8A5:2255) and the USB cable (A8A4:2255).
No third-party libraries: standard Python for Windows only.

Run:  pythonw ajazz_tray.pyw
Check without the tray:  python ajazz_tray.pyw --once
"""

import ctypes
import sys
import threading
import time
import winreg
from ctypes import wintypes

if sys.platform != "win32":
    raise SystemExit("This program runs on Windows only")

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
hid = ctypes.WinDLL("hid", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


# ============================================================================
#  HID: battery reading
# ============================================================================

class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


GUID_DEVINTERFACE_HID = GUID(
    0x4D1E55B2, 0xF16F, 0x11CF,
    (ctypes.c_ubyte * 8)(0x88, 0xCB, 0x00, 0x11, 0x11, 0x00, 0x00, 0x30),
)

DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x01
FILE_SHARE_WRITE = 0x02
OPEN_EXISTING = 3
FILE_FLAG_OVERLAPPED = 0x40000000
ERROR_IO_PENDING = 997
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
HIDP_STATUS_SUCCESS = 0x00110000

VENDOR_PAGE = 0xFF01
VENDOR_USAGE = 0x0010
REPORT_LEN = 65  # 64-byte report + leading Report ID 0

# (VID, PID) -> mode name
TARGETS = {
    (0xA8A5, 0x2255): "2.4 GHz",
    (0xA8A4, 0x2255): "USB",
}


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
    ]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.ULONG),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_void_p),
        ("InternalHigh", ctypes.c_void_p),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
setupapi.SetupDiGetClassDevsW.restype = wintypes.HANDLE
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(GUID), wintypes.DWORD,
    ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
]
setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    wintypes.HANDLE, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p,
    wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
]
setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [wintypes.HANDLE]
setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
hid.HidD_GetAttributes.restype = ctypes.c_ubyte
hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
hid.HidD_GetPreparsedData.restype = ctypes.c_ubyte
hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
hid.HidD_FreePreparsedData.restype = ctypes.c_ubyte
hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
hid.HidP_GetCaps.restype = wintypes.ULONG

kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
kernel32.CreateFileW.restype = wintypes.HANDLE
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
kernel32.CancelIoEx.restype = wintypes.BOOL
kernel32.GetOverlappedResult.argtypes = [
    wintypes.HANDLE, ctypes.POINTER(OVERLAPPED), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
]
kernel32.GetOverlappedResult.restype = wintypes.BOOL
kernel32.ReadFile.argtypes = [
    wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    ctypes.POINTER(OVERLAPPED),
]
kernel32.ReadFile.restype = wintypes.BOOL
kernel32.WriteFile.argtypes = kernel32.ReadFile.argtypes
kernel32.WriteFile.restype = wintypes.BOOL


class HidError(Exception):
    pass


class HidDevice:
    def __init__(self, path, in_len, out_len):
        self.in_len = in_len
        self.out_len = out_len
        h = kernel32.CreateFileW(
            path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE,
            None, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, None,
        )
        if not h or h == INVALID_HANDLE_VALUE:
            raise HidError("CreateFileW: %d" % ctypes.get_last_error())
        self.handle = h

    def close(self):
        if self.handle:
            kernel32.CloseHandle(self.handle)
            self.handle = None

    def _io(self, func, data, timeout_ms):
        ev = kernel32.CreateEventW(None, True, False, None)
        ov = OVERLAPPED()
        ov.hEvent = ev
        n = wintypes.DWORD(0)
        if func is kernel32.ReadFile:
            buf = ctypes.create_string_buffer(self.in_len)
        else:
            buf = ctypes.create_string_buffer(data, self.out_len)
        ok = func(self.handle, ctypes.cast(buf, ctypes.c_void_p), len(buf), ctypes.byref(n), ctypes.byref(ov))
        if not ok:
            err = ctypes.get_last_error()
            if err != ERROR_IO_PENDING:
                kernel32.CloseHandle(ev)
                raise HidError("I/O error %d" % err)
            wr = kernel32.WaitForSingleObject(ev, timeout_ms)
            if wr == WAIT_OBJECT_0:
                if not kernel32.GetOverlappedResult(self.handle, ctypes.byref(ov), ctypes.byref(n), False):
                    err = ctypes.get_last_error()
                    kernel32.CloseHandle(ev)
                    raise HidError("I/O completion error %d" % err)
            elif wr == WAIT_TIMEOUT:
                kernel32.CancelIoEx(self.handle, ctypes.byref(ov))
                kernel32.GetOverlappedResult(self.handle, ctypes.byref(ov), ctypes.byref(n), True)
                kernel32.CloseHandle(ev)
                return None
            else:
                kernel32.CloseHandle(ev)
                raise HidError("WaitForSingleObject: %d" % wr)
        result = buf.raw[:n.value] if func is kernel32.ReadFile else n.value
        kernel32.CloseHandle(ev)
        return result

    def read(self, timeout_ms):
        return self._io(kernel32.ReadFile, None, timeout_ms)

    def write(self, data, timeout_ms):
        return self._io(kernel32.WriteFile, data, timeout_ms) is not None

    def flush(self):
        for _ in range(32):
            try:
                if self.read(10) is None:
                    break
            except HidError:
                break


def _make_request(form):
    r = bytearray(REPORT_LEN)
    r[1], r[2], r[3] = 0x55, 0x30, 0xA5  # Report ID 0 + command header
    if form == 0:
        # CHK = low byte of the sum of bytes 4..63 (in the payload without Report ID)
        r[5] = 0x2E
        r[4] = sum(r[5:]) & 0xFF  # = 0x2E
    else:
        # Form sent by the vendor's web panel
        r[4], r[5], r[6], r[7] = 0x0B, 0x2E, 0x01, 0x01
    return bytes(r)


REQUEST_0 = _make_request(0)
REQUEST_1 = _make_request(1)


def _parse_battery(report):
    """Returns (percent, charging) or None."""
    if len(report) < 11 or report[0] != 0x00 or report[1] != 0xAA or report[2] != 0x30:
        return None
    level = report[9]
    charging = report[10] != 0
    if level > 100:
        return None
    if level == 0 and not charging:
        return None  # the receiver answers this way when the mouse is off/asleep/out of range
    return level, charging


def _ask(dev, request, timeout_s):
    deadline = time.monotonic() + timeout_s
    try:
        if not dev.write(request, 500):
            return None
        while time.monotonic() < deadline:
            ms = max(1, int((deadline - time.monotonic()) * 1000))
            r = dev.read(ms)
            if r is None:
                return None
            if len(r) >= 11 and r[0] == 0x00 and r[1] == 0xAA and r[2] == 0x30:
                return r
    except HidError:
        return None
    return None


def _read_battery(dev):
    dev.flush()
    reply = _ask(dev, REQUEST_0, 0.7)
    if reply is None:
        reply = _ask(dev, REQUEST_1, 0.8)
    return _parse_battery(reply) if reply else None


def _enumerate_ajazz_paths():
    paths = []
    hdev = setupapi.SetupDiGetClassDevsW(
        ctypes.byref(GUID_DEVINTERFACE_HID), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE
    )
    if not hdev or hdev == INVALID_HANDLE_VALUE:
        return paths
    try:
        i = 0
        while True:
            ifd = SP_DEVICE_INTERFACE_DATA()
            ifd.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            if not setupapi.SetupDiEnumDeviceInterfaces(
                hdev, None, ctypes.byref(GUID_DEVINTERFACE_HID), i, ctypes.byref(ifd)
            ):
                break
            i += 1
            req = wintypes.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(hdev, ctypes.byref(ifd), None, 0, ctypes.byref(req), None)
            if not req.value:
                continue
            buf = ctypes.create_string_buffer(req.value)
            ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD))[0] = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if not setupapi.SetupDiGetDeviceInterfaceDetailW(
                hdev, ctypes.byref(ifd), ctypes.cast(buf, ctypes.c_void_p), req.value, None, None
            ):
                continue
            path = ctypes.wstring_at(ctypes.addressof(buf) + 4)
            low = path.lower()
            if any(("vid_%04x&pid_%04x" % vp) in low for vp in TARGETS):
                paths.append(path)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdev)
    return paths


def _candidates():
    out = []
    for path in _enumerate_ajazz_paths():
        h = kernel32.CreateFileW(
            path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
        )
        if not h or h == INVALID_HANDLE_VALUE:
            continue
        try:
            attrs = HIDD_ATTRIBUTES()
            attrs.Size = ctypes.sizeof(attrs)
            if not hid.HidD_GetAttributes(h, ctypes.byref(attrs)):
                continue
            ppd = ctypes.c_void_p()
            if not hid.HidD_GetPreparsedData(h, ctypes.byref(ppd)):
                continue
            try:
                caps = HIDP_CAPS()
                if hid.HidP_GetCaps(ppd, ctypes.byref(caps)) != HIDP_STATUS_SUCCESS:
                    continue
            finally:
                hid.HidD_FreePreparsedData(ppd)
            if (
                caps.UsagePage == VENDOR_PAGE
                and caps.Usage == VENDOR_USAGE
                and caps.InputReportByteLength >= REPORT_LEN
                and caps.OutputReportByteLength >= REPORT_LEN
            ):
                out.append((attrs.VendorID, attrs.ProductID, path, caps.InputReportByteLength, caps.OutputReportByteLength))
        finally:
            kernel32.CloseHandle(h)
    return out


def poll_mouse():
    """Returns a dict: online, percent, charging, mode."""
    readings = []
    for vid, pid, path, in_len, out_len in _candidates():
        try:
            dev = HidDevice(path, in_len, out_len)
        except HidError:
            continue
        try:
            reading = _read_battery(dev)
        finally:
            dev.close()
        if reading is not None:
            readings.append({"vid": vid, "pid": pid, "percent": reading[0],
                             "charging": reading[1], "mode": TARGETS[(vid, pid)]})
    # If both the cable and the receiver are connected, prefer the cable reading
    for item in readings:
        if item["vid"] == 0xA8A4:
            return {"online": True, "percent": item["percent"],
                    "charging": item["charging"], "mode": item["mode"]}
    for item in readings:
        return {"online": True, "percent": item["percent"],
                "charging": item["charging"], "mode": item["mode"]}
    return {"online": False, "percent": None, "charging": False, "mode": None}


# ============================================================================
#  Icon (GDI -> HICON)
# ============================================================================

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", wintypes.HBITMAP),
        ("hbmColor", wintypes.HBITMAP),
    ]


HGDIOBJ = wintypes.HANDLE
HDC = wintypes.HANDLE
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, HDC]
user32.ReleaseDC.restype = ctypes.c_int
user32.FillRect.argtypes = [HDC, ctypes.POINTER(RECT), wintypes.HBRUSH]
user32.FillRect.restype = ctypes.c_int
user32.DrawTextW.argtypes = [HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(RECT), wintypes.UINT]
user32.DrawTextW.restype = ctypes.c_int
user32.CreateIconIndirect.argtypes = [ctypes.POINTER(ICONINFO)]
user32.CreateIconIndirect.restype = wintypes.HICON
user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.DestroyIcon.restype = wintypes.BOOL

gdi32.CreateCompatibleDC.argtypes = [HDC]
gdi32.CreateCompatibleDC.restype = HDC
gdi32.DeleteDC.argtypes = [HDC]
gdi32.DeleteDC.restype = wintypes.BOOL
gdi32.SelectObject.argtypes = [HDC, HGDIOBJ]
gdi32.SelectObject.restype = HGDIOBJ
gdi32.DeleteObject.argtypes = [HGDIOBJ]
gdi32.DeleteObject.restype = wintypes.BOOL
gdi32.GetStockObject.argtypes = [ctypes.c_int]
gdi32.GetStockObject.restype = HGDIOBJ
gdi32.CreateSolidBrush.argtypes = [wintypes.DWORD]
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.CreateDIBSection.argtypes = [
    HDC, ctypes.POINTER(BITMAPINFO), wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE, wintypes.DWORD,
]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.CreateBitmap.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
gdi32.CreateBitmap.restype = wintypes.HBITMAP
gdi32.SetBkMode.argtypes = [HDC, ctypes.c_int]
gdi32.SetBkMode.restype = ctypes.c_int
gdi32.SetTextColor.argtypes = [HDC, wintypes.DWORD]
gdi32.SetTextColor.restype = wintypes.DWORD
gdi32.RoundRect.argtypes = [HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
gdi32.RoundRect.restype = wintypes.BOOL
gdi32.CreateFontW.argtypes = [
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
    wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR,
]
gdi32.CreateFontW.restype = wintypes.HFONT

RGB_WHITE = 0x00FFFFFF
TRANSPARENT = 1
ANTIALIASED_QUALITY = 4
DT_CENTER, DT_VCENTER, DT_SINGLELINE, DT_NOCLIP = 0x1, 0x4, 0x20, 0x100
SM_CXSMICON = 49
FONT_FACE = "Bahnschrift SemiBold Condensed"


class SIZE(ctypes.Structure):
    _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]


gdi32.GetTextExtentPoint32W.argtypes = [HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(SIZE)]
gdi32.GetTextExtentPoint32W.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int


def _icon_size():
    """Tray icon size in physical pixels (16 at 100%, 24 at 150%, etc.)."""
    size = user32.GetSystemMetrics(SM_CXSMICON)
    return size if size >= 16 else 16


def _taskbar_is_light():
    """Whether the taskbar is light (dark digits on light, light digits on dark)."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return bool(value)
    except OSError:
        return True


def _icon_appearance(state, light):
    """Digit color and text adapted to the taskbar theme."""
    if not state["online"]:
        return ((95, 105, 120) if light else (154, 164, 178)), "--"
    percent = state["percent"]
    if state["charging"]:
        color = (20, 95, 215) if light else (110, 170, 255)
    elif percent <= 20:
        color = (195, 35, 35) if light else (255, 110, 100)
    elif percent <= 50:
        color = (160, 100, 5) if light else (245, 185, 70)
    else:
        color = (31, 41, 55) if light else (240, 244, 250)
    return color, str(percent)


def _make_font(memdc, text, size):
    """Picks a font size so the text fits inside the icon."""
    if len(text) >= 3:
        base = 0.75
    elif len(text) == 2:
        base = 0.875
    else:
        base = 0.9375
    height = -max(6, int(round(size * base)))
    limit = size - 2
    while True:
        font = gdi32.CreateFontW(
            height, 0, 0, 0, 700, 0, 0, 0, 1, 0, 0, ANTIALIASED_QUALITY, 0, FONT_FACE
        )
        old = gdi32.SelectObject(memdc, font)
        ext = SIZE()
        gdi32.GetTextExtentPoint32W(memdc, text, len(text), ctypes.byref(ext))
        gdi32.SelectObject(memdc, old)
        if ext.cx <= limit or height >= -6:
            return font
        gdi32.DeleteObject(font)
        height += 1


def render_icon_bgra(state, size=None):
    """Draws digits on a transparent background and returns BGRA pixels (top-down).

    The text is first drawn white on black; each pixel's brightness becomes its
    alpha, and its color becomes the chosen digit color. This gives smooth
    antialiased digits without colored fringes.
    """
    color, text = _icon_appearance(state, _taskbar_is_light())
    if size is None:
        size = _icon_size()

    hdc = user32.GetDC(None)
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = size
    bmi.bmiHeader.biHeight = -size  # top-down
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = 0  # BI_RGB
    bits = ctypes.c_void_p()
    hbm = gdi32.CreateDIBSection(memdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    old_bmp = gdi32.SelectObject(memdc, hbm)
    ctypes.memset(bits, 0, size * size * 4)  # black background

    gdi32.SetBkMode(memdc, TRANSPARENT)
    gdi32.SetTextColor(memdc, RGB_WHITE)
    font = _make_font(memdc, text, size)
    old_font = gdi32.SelectObject(memdc, font)
    trect = RECT(0, 0, size, size)
    user32.DrawTextW(
        memdc, text, -1, ctypes.byref(trect), DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOCLIP
    )

    raw = bytearray(ctypes.string_at(bits, size * size * 4))
    r_c, g_c, b_c = color
    for i in range(0, len(raw), 4):
        cov = raw[i + 2]  # brightness of white text on black = pixel coverage
        raw[i] = b_c * cov // 255
        raw[i + 1] = g_c * cov // 255
        raw[i + 2] = r_c * cov // 255
        raw[i + 3] = cov

    gdi32.SelectObject(memdc, old_font)
    gdi32.SelectObject(memdc, old_bmp)
    gdi32.DeleteObject(font)
    gdi32.DeleteObject(hbm)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(None, hdc)
    return bytes(raw)


def make_icon_handle(state):
    size = _icon_size()
    pixels = render_icon_bgra(state, size)

    hdc = user32.GetDC(None)
    memdc = gdi32.CreateCompatibleDC(hdc)
    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = size
    bmi.bmiHeader.biHeight = -size
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bits = ctypes.c_void_p()
    hbm = gdi32.CreateDIBSection(memdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    ctypes.memmove(bits, pixels, len(pixels))

    # AND mask: 1 = transparent pixel
    stride = ((size + 31) // 32) * 4
    mask = bytearray(stride * size)
    for y in range(size):
        for x in range(size):
            if pixels[(y * size + x) * 4 + 3] == 0:
                mask[y * stride + x // 8] |= 1 << (7 - (x % 8))
    hbm_mask = gdi32.CreateBitmap(size, size, 1, 1, bytes(mask))

    info = ICONINFO(True, 0, 0, hbm_mask, hbm)
    hicon = user32.CreateIconIndirect(ctypes.byref(info))
    gdi32.DeleteObject(hbm_mask)
    gdi32.DeleteObject(hbm)
    gdi32.DeleteDC(memdc)
    user32.ReleaseDC(None, hdc)
    return hicon


# ============================================================================
#  Tray
# ============================================================================

WM_DESTROY = 0x0002
WM_NULL = 0x0000
WM_APP = 0x8000
WM_TRAY = WM_APP + 1
WM_UPDATE = WM_APP + 2
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 0x1, 0x2, 0x4
MF_STRING, MF_SEPARATOR = 0x0, 0x800
TPM_RIGHTBUTTON, TPM_NONOTIFY, TPM_RETURNCMD = 0x2, 0x80, 0x100
ID_REFRESH, ID_EXIT = 1, 2

POLL_ONLINE_S = 15
POLL_OFFLINE_S = 5


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wintypes.HICON),
    ]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL

user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterClassW.restype = wintypes.ATOM
user32.CreateWindowExW.argtypes = [
    wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
]
user32.CreateWindowExW.restype = wintypes.HWND
user32.DestroyWindow.argtypes = [wintypes.HWND]
user32.DestroyWindow.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL
user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.PostQuitMessage.restype = None
user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
user32.RegisterWindowMessageW.restype = wintypes.UINT
user32.CreatePopupMenu.argtypes = []
user32.CreatePopupMenu.restype = wintypes.HMENU
user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
user32.AppendMenuW.restype = wintypes.BOOL
user32.DestroyMenu.argtypes = [wintypes.HMENU]
user32.DestroyMenu.restype = wintypes.BOOL
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.GetCursorPos.restype = wintypes.BOOL
user32.TrackPopupMenu.argtypes = [
    wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HWND, ctypes.c_void_p,
]
user32.TrackPopupMenu.restype = wintypes.BOOL

shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
shell32.Shell_NotifyIconW.restype = wintypes.BOOL


def tooltip_for(state):
    if not state["online"]:
        return "AJAZZ AJ139 V2 MC: no link (mouse asleep or turned off?)"
    text = "AJAZZ AJ139 V2 MC: %d%% (%s)" % (state["percent"], state["mode"])
    if state["charging"]:
        text += ", charging"
    return text


class TrayApp:
    CLASS_NAME = "AjazzBatteryTrayWindow"

    def __init__(self):
        self.hwnd = None
        self.hicon = None
        self.added = False
        self.state = {"online": False, "percent": None, "charging": False, "mode": None}
        self.lock = threading.Lock()
        self.pending = None
        self.wake = threading.Event()
        self.stop = threading.Event()
        self._wndproc = WNDPROC(self._on_message)  # keep a reference so GC does not collect it
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")

    # --- icon handling ---
    def _apply_state(self, state):
        self.state = state
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.szTip = tooltip_for(state)
        new_icon = make_icon_handle(state)
        nid.hIcon = new_icon
        if self.added:
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
        else:
            if shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)):
                self.added = True
        if self.hicon:
            user32.DestroyIcon(self.hicon)
        self.hicon = new_icon

    def _remove_icon(self):
        if self.added:
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self.hwnd
            nid.uID = 1
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            self.added = False

    # --- menu ---
    def _show_menu(self):
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(menu, MF_STRING, ID_REFRESH, "Refresh")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_STRING, ID_EXIT, "Exit")
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)
        cmd = user32.TrackPopupMenu(
            menu, TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd, None
        )
        user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        user32.DestroyMenu(menu)
        if cmd == ID_REFRESH:
            self.wake.set()
        elif cmd == ID_EXIT:
            user32.DestroyWindow(self.hwnd)

    # --- window ---
    def _on_message(self, hwnd, msg, wparam, lparam):
        if msg == WM_TRAY:
            if lparam in (WM_RBUTTONUP, WM_CONTEXTMENU):
                self._show_menu()
            elif lparam == WM_LBUTTONUP:
                self.wake.set()
            return 0
        if msg == WM_UPDATE:
            with self.lock:
                state = self.pending
            if state is not None:
                self._apply_state(state)
            return 0
        if self._taskbar_created and msg == self._taskbar_created:
            # Explorer restarted: re-add the icon
            self.added = False
            self.pending = self.state
            self._apply_state(self.state)
            return 0
        if msg == WM_DESTROY:
            self.stop.set()
            self.wake.set()
            self._remove_icon()
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _create_window(self):
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = self.CLASS_NAME
        user32.RegisterClassW(ctypes.byref(wc))
        self.hwnd = user32.CreateWindowExW(
            0, self.CLASS_NAME, "AJAZZ Battery", 0, 0, 0, 0, 0, None, None, hinst, None
        )
        if not self.hwnd:
            raise OSError("Failed to create window: %d" % ctypes.get_last_error())

    def _worker(self):
        while not self.stop.is_set():
            try:
                state = poll_mouse()
            except Exception:
                state = {"online": False, "percent": None, "charging": False, "mode": None}
            with self.lock:
                self.pending = state
            user32.PostMessageW(self.hwnd, WM_UPDATE, 0, 0)
            interval = POLL_ONLINE_S if state["online"] else POLL_OFFLINE_S
            self.wake.wait(interval)
            self.wake.clear()

    def run(self):
        self._create_window()
        self._apply_state(self.state)  # show the gray "--" icon immediately
        threading.Thread(target=self._worker, daemon=True).start()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        self.stop.set()
        self.wake.set()
        if self.hicon:
            user32.DestroyIcon(self.hicon)
            self.hicon = None


def _enable_dpi_awareness():
    """Draw the icon at the real tray size so Windows does not stretch it."""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
        return
    except AttributeError:
        pass
    try:
        shcore = ctypes.WinDLL("shcore")
        shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


def main():
    if "--once" in sys.argv:
        state = poll_mouse()
        print(tooltip_for(state))
        return
    _enable_dpi_awareness()
    TrayApp().run()


if __name__ == "__main__":
    main()
