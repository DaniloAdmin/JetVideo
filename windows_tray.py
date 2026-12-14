"""Win32 notification icon. Call from the Tk UI thread only."""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import sys

from i18n import tr

LRESULT = c.c_ssize_t
CALLBACK = 0x8001
ACTIVATE = 0x8002
TITLE = 'JetVideo.Tray.' + hashlib.sha256(sys.executable.casefold().encode()).hexdigest()[:24]


class IconData(c.Structure):
    _fields_ = [('size', w.DWORD), ('window', w.HWND), ('id', w.UINT), ('flags', w.UINT),
                ('message', w.UINT), ('icon', w.HICON), ('tip', w.WCHAR * 128),
                ('state', w.DWORD), ('mask', w.DWORD), ('info', w.WCHAR * 256),
                ('version', w.UINT), ('title', w.WCHAR * 64), ('infoFlags', w.DWORD),
                ('guid', w.BYTE * 16), ('balloon', w.HICON)]


def _fn(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.argtypes, fn.restype = args, result
    return fn


def show_existing():
    user = c.windll.user32
    hwnd = _fn(user, 'FindWindowW', w.HWND, w.LPCWSTR, w.LPCWSTR)('Static', TITLE)
    return bool(hwnd and _fn(user, 'PostMessageW', w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)(
        hwnd, ACTIVATE, 0, 0))


class Tray:
    def __init__(self, icon, events):
        self.events = events
        self.user = u = c.windll.user32
        self.notify = _fn(c.windll.shell32, 'Shell_NotifyIconW', w.BOOL, w.DWORD, c.POINTER(IconData))
        self.change_proc = _fn(u, 'SetWindowLongPtrW', LRESULT, w.HWND, c.c_int, LRESULT)
        self.forward = _fn(u, 'CallWindowProcW', LRESULT, LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
        self.restart = _fn(u, 'RegisterWindowMessageW', w.UINT, w.LPCWSTR)('TaskbarCreated')
        self.callback = c.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)(self._dispatch)
        self.data = IconData()
        self.data.size = c.sizeof(IconData)
        self.data.id, self.data.flags, self.data.message = 1, 7, CALLBACK
        self.data.tip = 'JetVideo'
        self.data.window = _fn(u, 'CreateWindowExW', w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR,
                               w.DWORD, c.c_int, c.c_int, c.c_int, c.c_int, w.HWND, w.HMENU,
                               w.HINSTANCE, w.LPVOID)(0x80, 'Static', TITLE, 0x80000000, 0, 0, 0, 0,
                                                       None, None, None, None)
        if not self.data.window:
            raise c.WinError()
        self.previous = self.change_proc(self.data.window, -4, c.cast(self.callback, c.c_void_p).value)
        self.data.icon = _fn(u, 'LoadImageW', w.HANDLE, w.HINSTANCE, w.LPCWSTR, w.UINT, c.c_int,
                             c.c_int, w.UINT)(None, str(icon), 1, 32, 32, 0x10)
        if not self.previous or not self.data.icon or not self.notify(0, c.byref(self.data)):
            self.close()
            raise OSError(tr('Не удалось добавить значок в трей. Окно останется открытым.'))

    def _dispatch(self, hwnd, msg, wp, lp):
        if msg == CALLBACK:
            if lp == 0x0202:  # WM_LBUTTONUP
                self.events.put(('tray', 'open'))
            elif lp == 0x0205:
                self.events.put(('tray', 'menu'))
            return 0
        if msg == ACTIVATE:
            self.events.put(('tray', 'open'))
            return 0
        if msg == self.restart:
            if not self.notify(0, c.byref(self.data)):
                self.events.put(('tray', 'lost'))
            return 0
        return self.forward(self.previous, hwnd, msg, wp, lp)

    def update(self, count):
        self.data.tip = f'JetVideo · WATCH: {count or "OFF"}'
        self.notify(1, c.byref(self.data))

    def menu(self):
        u = self.user
        point = w.POINT()
        u.GetCursorPos(c.byref(point))
        menu = _fn(u, 'CreatePopupMenu', w.HMENU)()
        try:
            add = _fn(u, 'AppendMenuW', w.BOOL, w.HMENU, w.UINT, c.c_size_t, w.LPCWSTR)
            add(menu, 0, 1, tr('Открыть JetVideo'))
            add(menu, 0, 2, tr('Журнал действий'))
            add(menu, 0x800, 0, None)
            add(menu, 0, 3, tr('Выйти из JetVideo'))
            _fn(u, 'SetForegroundWindow', w.BOOL, w.HWND)(self.data.window)
            choice = _fn(u, 'TrackPopupMenu', w.UINT, w.HMENU, w.UINT, c.c_int, c.c_int, c.c_int,
                         w.HWND, w.LPVOID)(menu, 0x102, point.x, point.y, 0, self.data.window, None)
            return {1: 'open', 2: 'logs', 3: 'exit'}.get(choice)
        finally:
            _fn(u, 'DestroyMenu', w.BOOL, w.HMENU)(menu)

    def close(self):
        if self.data.window:
            self.notify(2, c.byref(self.data))
            if self.previous:
                self.change_proc(self.data.window, -4, self.previous)
            _fn(self.user, 'DestroyWindow', w.BOOL, w.HWND)(self.data.window)
            self.data.window = None
        if self.data.icon:
            _fn(self.user, 'DestroyIcon', w.BOOL, w.HICON)(self.data.icon)
            self.data.icon = None
