"""Kleine Plattform-Helfer für die Python-Skripte (Linux und Windows)."""
import os
import time

WINDOWS = os.name == "nt"

if WINDOWS:
    import msvcrt

    def lock(f):
        """Exklusive Sperre, wartet. Wird beim Schließen der Datei frei."""
        while True:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                time.sleep(0.05)

    def unlock(f):
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def lock(f):
        fcntl.flock(f, fcntl.LOCK_EX)

    def unlock(f):
        fcntl.flock(f, fcntl.LOCK_UN)


def pid_alive(pid):
    """Läuft der Prozess? (Unter Windows darf man dafür NICHT os.kill(pid, 0) nehmen: das schickt Strg-C.)"""
    pid = int(pid)
    if not WINDOWS:
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except OSError:
            return False
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)           # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = ctypes.c_ulong()
        return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
    finally:
        k.CloseHandle(h)
