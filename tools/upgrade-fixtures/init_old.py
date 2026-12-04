"""Run inside a released image (/app): that version's own database setup at startup, on /data."""
import importlib, sys

sys.path.insert(0, "/app")
for m in ("recommend", "library", "devices", "spotify"):
    try:
        mod = importlib.import_module(m)
    except ModuleNotFoundError:
        continue
    if hasattr(mod, "init"):
        mod.init()
        print("init", m)
