"""Runs the desktop web app inside the Android app; the engine is a second Android process."""
import os
import secrets
import socket
import threading


class _Stdin:
    def __init__(self, conn):
        self.conn = conn

    def write(self, text):
        self.conn.sendall(text.encode("utf-8"))

    def flush(self):
        pass


class EngineProcess:
    """Looks enough like subprocess.Popen for XMageBridge."""

    def __init__(self, args):
        from java import jclass
        self.host = jclass("io.github.unaveragetech.horde.EngineHost")
        secret = secrets.token_hex(16)
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen(4)
            server.settimeout(40)
            self.slot = self.host.start(server.getsockname()[1], secret, args)
            while True:
                conn, _ = server.accept()
                conn.settimeout(10)
                reader = conn.makefile("r", encoding="utf-8", newline="\n")
                hello = reader.readline().split()
                if len(hello) == 2 and hello[0] == secret:
                    break
                conn.close()
        conn.settimeout(None)
        self.conn, self.pid, self.dead = conn, int(hello[1]), False
        self.stdin, self.stdout, self.stderr = _Stdin(conn), self._lines(reader), iter(())

    def _lines(self, reader):
        try:
            yield from reader
        except (OSError, ValueError):
            return

    def poll(self):
        return 0 if self.dead else None

    def kill(self):
        if not self.dead:
            self.dead = True
            self.host.stop(self.slot, self.pid)
            self.conn.close()


def _download_image(url):
    from java import jclass
    data = jclass("io.github.unaveragetech.horde.Net").get(url, "HordeMTGViewer/1.0", "image/*")
    return None if data is None else bytes(data)


def _fetch_json(url):
    from java import jclass
    data = jclass("io.github.unaveragetech.horde.Net").get(url, "HordeMTGViewer/1.0", "application/json")
    return None if data is None else bytes(data)


def start(bridge_dir: str, token: str, port: int) -> int:
    """Start the web server on a background thread; returns the port it listens on."""
    os.environ["HORDE_BRIDGE"] = bridge_dir
    from mtgengine import decks, xmbridge, xmweb
    decks.http_get = _fetch_json
    xmbridge.XMageBridge.spawner = EngineProcess
    xmweb.download_image = _download_image
    try:
        server, _ = xmweb.start_server(port, token=token)
    except OSError:
        server, _ = xmweb.start_server(0, token=token)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]
