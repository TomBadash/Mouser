"""Exercise the native device against real IOKit; removal needs a virtual device."""
import os, subprocess, sys, time
sys.path.insert(0, os.getcwd())
import core.hid_gesture as h
assert h._MAC_NATIVE_OK, "native backend unavailable"
D = h._MacNativeHidDevice
here = os.path.dirname(os.path.abspath(__file__))
def spawn():
    p = subprocess.Popen([sys.executable, os.path.join(here, "vdev.py")], stdout=subprocess.PIPE, text=True)
    return p, p.stdout.readline().strip()
p, state = spawn()
print("virtual device:", state)
if state != "created":
    print("REMOVAL NOT EXERCISED"); sys.exit(0)
time.sleep(1)
for i in range(20):
    d = D(0xB034, transport="Bluetooth Low Energy"); d.open(); assert d.read(64, 20) == b""; d.close()
print("20 open/read/close cycles ok")
d = D(0xB034, transport="Bluetooth Low Energy"); d.open()
p.kill(); p.wait(); t = time.monotonic(); err = None
while time.monotonic() - t < 5:
    try: d.read(64, 1000)
    except OSError as e: err = e; break
print(f"after removal: {err!r} in {time.monotonic()-t:.3f}s")
d.close()
p, state = spawn(); time.sleep(1)
d = D(0xB034, transport="Bluetooth Low Energy"); d.open(); print("reopen read:", d.read(64, 50)); d.close(); p.kill()
