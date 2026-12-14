from collections import deque


WM_DROPFILES = 0x0233
WM_NCDESTROY = 0x0082


def accept_file_drops(widget, on_drop):
    if widget.tk.call('tk', 'windowingsystem') != 'win32':
        return False

    from ctypes import WINFUNCTYPE, WinDLL, c_size_t, create_unicode_buffer
    from ctypes.wintypes import BOOL, HANDLE, HWND, LPARAM, LPWSTR, UINT, WPARAM

    shell = WinDLL('shell32')
    shell.DragAcceptFiles.argtypes = (HWND, BOOL)
    shell.DragAcceptFiles.restype = None
    shell.DragQueryFileW.argtypes = (HANDLE, UINT, LPWSTR, UINT)
    shell.DragQueryFileW.restype = UINT
    shell.DragFinish.argtypes = (HANDLE,)
    shell.DragFinish.restype = None

    subclass_proc = WINFUNCTYPE(LPARAM, HWND, UINT, WPARAM, LPARAM, c_size_t, c_size_t)
    controls = WinDLL('comctl32')
    controls.SetWindowSubclass.argtypes = (HWND, subclass_proc, c_size_t, c_size_t)
    controls.SetWindowSubclass.restype = BOOL
    controls.RemoveWindowSubclass.argtypes = (HWND, subclass_proc, c_size_t)
    controls.RemoveWindowSubclass.restype = BOOL
    controls.DefSubclassProc.argtypes = (HWND, UINT, WPARAM, LPARAM)
    controls.DefSubclassProc.restype = LPARAM
    pending = deque()

    @subclass_proc
    def window_proc(hwnd, message, wparam, lparam, subclass_id, _data):
        if message == WM_DROPFILES:
            paths = []
            try:
                for index in range(shell.DragQueryFileW(wparam, 0xFFFFFFFF, None, 0)):
                    size = shell.DragQueryFileW(wparam, index, None, 0) + 1
                    buffer = create_unicode_buffer(size)
                    if shell.DragQueryFileW(wparam, index, buffer, size):
                        paths.append(buffer.value)
            finally:
                shell.DragFinish(wparam)
            if paths:
                pending.append(paths)
            return 0
        if message == WM_NCDESTROY:
            controls.RemoveWindowSubclass(hwnd, window_proc, subclass_id)
        return controls.DefSubclassProc(hwnd, message, wparam, lparam)

    hwnd = widget.winfo_id()
    if not controls.SetWindowSubclass(hwnd, window_proc, 1, 0):
        return False
    widget._file_drop_proc = window_proc
    shell.DragAcceptFiles(hwnd, True)

    def dispatch():
        widget._file_drop_timer = widget.after(80, dispatch)
        while pending:
            on_drop(pending.popleft())

    widget._file_drop_timer = widget.after(80, dispatch)
    widget.bind('<Destroy>', lambda _event: widget.after_cancel(widget._file_drop_timer), add='+')
    return True
