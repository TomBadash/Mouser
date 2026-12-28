"""Hold a virtual Logitech-VID HID device until killed."""
import ctypes, sys, time, objc
from Foundation import NSData, NSDictionary
io = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
f = io.IOHIDUserDeviceCreateWithProperties
f.restype = ctypes.c_void_p
f.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
desc = bytes([0x06,0x43,0xFF,0x0A,0x02,0x02,0xA1,0x01,0x85,0x11,0x75,0x08,0x95,0x13,
              0x15,0x00,0x26,0xFF,0x00,0x09,0x02,0x81,0x00,0x09,0x02,0x91,0x00,0xC0])
props = NSDictionary.dictionaryWithDictionary_({
    "VendorID": 0x046D, "ProductID": 0xB034, "Product": "PR322 virtual",
    "Transport": "Bluetooth Low Energy",
    "ReportDescriptor": NSData.dataWithBytes_length_(desc, len(desc))})
d = f(None, objc.pyobjc_id(props), 0)
print("created" if d else "refused", flush=True)
if not d: sys.exit(1)
time.sleep(60)
