"""Minimal ctypes binding for generic passwords in the macOS Keychain."""

from contextlib import ExitStack
import ctypes as C
from datetime import datetime, timezone


PTR = C.c_void_p
UTF8 = 0x08000100
NOT_FOUND = -25300
DUPLICATE = -25299


def bind(library, name, result, *args):
    function = getattr(library, name)
    function.restype = result
    function.argtypes = args
    return function


class KeychainAPI:
    def __init__(self):
        frameworks = "/System/Library/Frameworks/"
        cf = C.CDLL(frameworks + "CoreFoundation.framework/CoreFoundation")
        sec = C.CDLL(frameworks + "Security.framework/Security")
        self.constants = {
            name: PTR.in_dll(sec, "kSec" + name).value for name in (
                "Class", "ClassGenericPassword", "AttrService", "AttrAccount",
                "AttrModificationDate", "ValueData", "ReturnData", "ReturnAttributes",
                "MatchLimit", "MatchLimitAll",
            )
        }
        self.true = PTR.in_dll(cf, "kCFBooleanTrue").value
        self.key_callbacks = C.byref(C.c_byte.in_dll(cf, "kCFTypeDictionaryKeyCallBacks"))
        self.value_callbacks = C.byref(C.c_byte.in_dll(cf, "kCFTypeDictionaryValueCallBacks"))
        self.release = bind(cf, "CFRelease", None, PTR)
        self.string = bind(cf, "CFStringCreateWithCString", PTR, PTR, C.c_char_p, C.c_uint32)
        self.string_length = bind(cf, "CFStringGetLength", C.c_long, PTR)
        self.string_copy = bind(cf, "CFStringGetCString", C.c_bool, PTR, PTR, C.c_long, C.c_uint32)
        self.data = bind(cf, "CFDataCreate", PTR, PTR, C.c_char_p, C.c_long)
        self.data_pointer = bind(cf, "CFDataGetBytePtr", PTR, PTR)
        self.data_length = bind(cf, "CFDataGetLength", C.c_long, PTR)
        self.date = bind(cf, "CFDateGetAbsoluteTime", C.c_double, PTR)
        self.dictionary = bind(cf, "CFDictionaryCreate", PTR, PTR, C.POINTER(PTR),
                               C.POINTER(PTR), C.c_long, PTR, PTR)
        self.field = bind(cf, "CFDictionaryGetValue", PTR, PTR, PTR)
        self.count = bind(cf, "CFArrayGetCount", C.c_long, PTR)
        self.at = bind(cf, "CFArrayGetValueAtIndex", PTR, PTR, C.c_long)
        self.copy = bind(sec, "SecItemCopyMatching", C.c_int32, PTR, C.POINTER(PTR))
        self.add = bind(sec, "SecItemAdd", C.c_int32, PTR, PTR)
        self.update = bind(sec, "SecItemUpdate", C.c_int32, PTR, PTR)
        self.remove = bind(sec, "SecItemDelete", C.c_int32, PTR)
        self.default_keychain = bind(sec, "SecKeychainCopyDefault", C.c_int32, C.POINTER(PTR))

    def _own(self, stack, item):
        if not item:
            raise OSError("Keychain allocation failed")
        stack.callback(self.release, item)
        return item

    @staticmethod
    def _check(status):
        if status:
            raise OSError("Keychain request failed")

    def _table(self, stack, fields):
        count = len(fields)
        keys = (PTR * count)(*(self.constants[key] for key in fields))
        values = (PTR * count)(*fields.values())
        return self._own(stack, self.dictionary(
            None, keys, values, count, self.key_callbacks, self.value_callbacks,
        ))

    def _query(self, stack, name=None):
        fields = {
            "Class": self.constants["ClassGenericPassword"],
            "AttrService": self._own(stack, self.string(None, b"wyrit", UTF8)),
        }
        if name is not None:
            fields["AttrAccount"] = self._own(stack, self.string(None, name.encode(), UTF8))
        return fields

    def _find(self, stack, fields):
        result = PTR()
        status = self.copy(self._table(stack, fields), C.byref(result))
        if status == NOT_FOUND:
            return None
        self._check(status)
        return self._own(stack, result.value)

    def probe(self):
        result = PTR()
        self._check(self.default_keychain(C.byref(result)))
        self.release(result)

    def read(self, name):
        with ExitStack() as stack:
            fields = self._query(stack, name)
            result = self._find(stack, dict(fields, ReturnData=self.true, ReturnAttributes=self.true))
            if result is None:
                return None
            data = self.field(result, self.constants["ValueData"])
            if not data:
                raise OSError("Keychain item has no password data")
            size = self.data_length(data)
            value = C.string_at(self.data_pointer(data), size).decode() if size else ""
            date = self.field(result, self.constants["AttrModificationDate"])
            # CFAbsoluteTime is relative to 2001-01-01 UTC.
            updated = datetime.fromtimestamp(self.date(date) + 978307200, timezone.utc) if date else None
            return value, updated

    def names(self):
        with ExitStack() as stack:
            fields = self._query(stack)
            result = self._find(stack, dict(fields, ReturnAttributes=self.true,
                                            MatchLimit=self.constants["MatchLimitAll"]))
            if result is None:
                return ()
            names = []
            for index in range(self.count(result)):
                account = self.field(self.at(result, index), self.constants["AttrAccount"])
                if account:
                    size = self.string_length(account) * 4 + 1
                    buffer = C.create_string_buffer(size)
                    if self.string_copy(account, buffer, size, UTF8):
                        names.append(buffer.value.decode())
            return tuple(names)

    def write(self, name, value):
        with ExitStack() as stack:
            fields = self._query(stack, name)
            raw = value.encode()
            data = self._own(stack, self.data(None, raw, len(raw)))
            status = self.add(self._table(stack, dict(fields, ValueData=data)), None)
            if status == DUPLICATE:
                status = self.update(self._table(stack, fields),
                                     self._table(stack, {"ValueData": data}))
            self._check(status)

    def delete(self, name):
        with ExitStack() as stack:
            status = self.remove(self._table(stack, self._query(stack, name)))
            if status != NOT_FOUND:
                self._check(status)
