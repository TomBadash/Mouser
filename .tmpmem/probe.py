"""Drive the real main_qml.main() and print the footprint at each phase."""
import gc, os, sys, tempfile
home = tempfile.mkdtemp()
for k in ("HOME", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "USERPROFILE"): os.environ[k] = home
root = os.path.abspath(sys.argv[1]); variant = sys.argv[2]
sys.path.insert(0, root); os.chdir(root)
from core import memory_monitor as mm
f = {"darwin": mm._sample_macos, "win32": mm._sample_windows}.get(sys.platform, mm._sample_linux)
real = sys.__stdout__
def mark(n):
    s = f(); real.write(f"PHASE {variant:8} {n:22} {s.get('footprint', s['rss'])/1048576:7.1f} MB\n"); real.flush()
mark("python")
sys.argv = ["main_qml.py", "--start-hidden"]
import main_qml as m
mark("imports")
m._maybe_relaunch_with_mouser_process_name = lambda: None
m._check_accessibility = lambda *_: False
from PySide6.QtCore import QTimer, QEvent, QCoreApplication
from PySide6.QtGui import QGuiApplication
Base = m.QQmlApplicationEngine
keep = {}
class Eng(Base):
    def load(self, url):
        mark("before QML")
        super().load(url); keep["e"] = self
        mark("QML loaded, hidden")
        t = [0]
        def at(sec, fn): QTimer.singleShot(int(sec*1000), fn)
        w = self.rootObjects()[0]
        if variant == "release":
            w.setPersistentGraphics(False); w.setPersistentSceneGraph(False)
        def show(): w.showNormal(); w.raise_(); w.requestActivate()
        def pages():
            for i, p in enumerate((1, 0)): QTimer.singleShot(1500*i, lambda p=p: w.setProperty("currentPage", p))
        def after_hide():
            if variant == "release":
                w.releaseResources(); self.collectGarbage(); self.trimComponentCache()
            gc.collect()
        at(8, lambda: mark("hidden 8s")); at(8.2, show); at(14, lambda: mark("window open")); at(14.2, pages)
        at(19, lambda: mark("after pages")); at(19.2, w.hide); at(20, after_hide); at(27, lambda: mark("window closed"))
        if variant == "release":
            at(27.2, show); at(33, lambda: mark("reopened")); at(33.2, w.hide); at(34, after_hide); at(40, lambda: mark("closed again"))
        at(42, lambda: os._exit(0))
m.QQmlApplicationEngine = Eng
m.main()
