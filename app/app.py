#!/usr/bin/env python3
"""Kassetto server entry point (the code is in server/, overview in server/__init__.py).

  python app.py            the server
  python app.py health     exit 0 if it answers (the compose healthcheck: knows the configured port)
"""
import os
import sys


def health():
    import urllib.request
    from config import LISTEN, PORT
    host = "127.0.0.1" if LISTEN in ("0.0.0.0", "::", "") else LISTEN
    urllib.request.urlopen(f"http://{host}:{PORT}/healthz", timeout=5).read()


def data_writable():
    """Stop with what to do when the data folder can't be written (the usual first-install mistake: Docker created
    ./data as root because it didn't exist, or PUID / PGID aren't the folder's owner)."""
    from config import DATA
    try:
        os.makedirs(DATA, exist_ok=True)
        probe = os.path.join(DATA, ".write-test")
        open(probe, "w").close(); os.remove(probe)
    except OSError as e:
        try:
            st = os.stat(DATA); owner = f"{st.st_uid}:{st.st_gid}"
        except OSError:
            owner = "?"
        me = f"{os.getuid()}:{os.getgid()}"
        sys.exit(f"Kassetto can't write to its data folder {DATA} ({e.strerror}).\n"
                 f"The container runs as {me} (PUID:PGID in .env); the folder belongs to {owner}.\n"
                 f"Fix, on the host, in the folder with docker-compose.yml:  sudo chown {me} ./data\n"
                 f"(or set PUID / PGID in .env to the folder's owner), then: docker compose up -d")


if __name__ == "__main__":
    if sys.argv[1:] == ["health"]:
        health(); sys.exit(0)
    data_writable()
    import ytdlp_update  # noqa: F401,E402  (KASSETTO_YTDLP_UPDATE: must come before yt_dlp is imported)
    from server.main import main
    main()
