"""Minimal ctypes binding for Windows generic credentials."""

import ctypes as C
from ctypes import wintypes as W
from datetime import datetime, timedelta, timezone


GENERIC = 1
PERSIST_LOCAL_MACHINE = 2
NOT_FOUND = 1168
PREFIX = "wyrit/"


class _Credential(C.Structure):
    _fields_ = [
        ("flags", W.DWORD), ("type", W.DWORD), ("target", W.LPWSTR),
        ("comment", W.LPWSTR), ("written", W.FILETIME), ("size", W.DWORD),
        ("blob", C.POINTER(C.c_ubyte)), ("persist", W.DWORD),
        ("attribute_count", W.DWORD), ("attributes", C.c_void_p),
        ("alias", W.LPWSTR), ("username", W.LPWSTR),
    ]


ITEM = C.POINTER(_Credential)
ITEMS = C.POINTER(ITEM)


class WincredAPI:
    def __init__(self):
        api = C.WinDLL("Advapi32", use_last_error=True)
        self._read = api.CredReadW
        self._read.argtypes = W.LPCWSTR, W.DWORD, W.DWORD, C.POINTER(ITEM)
        self._write = api.CredWriteW
        self._write.argtypes = ITEM, W.DWORD
        self._delete = api.CredDeleteW
        self._delete.argtypes = W.LPCWSTR, W.DWORD, W.DWORD
        self._enumerate = api.CredEnumerateW
        self._enumerate.argtypes = W.LPCWSTR, W.DWORD, C.POINTER(W.DWORD), C.POINTER(ITEMS)
        self._free = api.CredFree
        self._free.argtypes = (C.c_void_p,)
        self._free.restype = None

    @staticmethod
    def _check_missing():
        if C.get_last_error() != NOT_FOUND:
            raise OSError("Windows Credential Manager request failed")

    def probe(self):
        self.names()

    def read(self, name):
        item = ITEM()
        if not self._read(PREFIX + name, GENERIC, 0, C.byref(item)):
            self._check_missing()
            return None
        try:
            credential = item.contents
            value = C.string_at(credential.blob, credential.size).decode() if credential.size else ""
            clock = credential.written
            ticks = (clock.dwHighDateTime << 32) | clock.dwLowDateTime
            updated = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=ticks // 10)
            return value, updated
        finally:
            self._free(item)

    def names(self):
        count, items = W.DWORD(), ITEMS()
        if not self._enumerate(PREFIX + "*", 0, C.byref(count), C.byref(items)):
            self._check_missing()
            return ()
        try:
            return tuple(item.target[len(PREFIX):] for item in (
                items[index].contents for index in range(count.value)
            ) if item.type == GENERIC and item.target.lower().startswith(PREFIX))
        finally:
            self._free(items)

    def write(self, name, value):
        raw = value.encode()
        blob = (C.c_ubyte * len(raw)).from_buffer_copy(raw)
        item = _Credential(type=GENERIC, target=PREFIX + name, size=len(raw),
                           blob=blob, persist=PERSIST_LOCAL_MACHINE)
        if not self._write(C.byref(item), 0):
            raise OSError("Windows Credential Manager write failed")

    def delete(self, name):
        if not self._delete(PREFIX + name, GENERIC, 0):
            self._check_missing()
