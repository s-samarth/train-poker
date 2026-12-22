"""Lifecycle and state adapter for the embedded poker engine."""
import copy
import json
import pathlib
import secrets
import threading
import time
import train_poker as game

_life = threading.Lock()
_server = _stop = _worker = _ticker = None

class ServiceServer(game.LANServer):
    # Wait for accepted requests to finish before allowing a new engine instance.
    daemon_threads = False
    block_on_close = True

def lan_hosts():
    """The phone's hotspot/Wi-Fi addresses, best first; empty when not running inside the app."""
    try:
        from java import jclass
        found = str(jclass("com.trainpoker.host.LanAddresses").joined())
    except Exception:  # No Java (tests) or no network: the lobby then says to turn the hotspot on.
        return []
    return [host for host in found.split(",") if host]

def start(state_dir, port=8765):
    global _server, _stop, _worker, _ticker
    port = int(port)
    if not 1024 <= port <= 65535:
        raise ValueError("Invalid server port")
    with _life:
        if _server is not None:
            raise RuntimeError("Server already running")
        state = pathlib.Path(str(state_dir))
        state.mkdir(parents=True, exist_ok=True)
        server = ServiceServer(("0.0.0.0", port), game.Handler)
        stop = threading.Event()
        game.LAN_HOSTS = lan_hosts
        try:
            with game.LOCK:
                game.TABLE = game.Table()
                game.SEEN.clear()
                game.STATEFILE = state / ("train_poker_state.json" if port == 8765 else f"train_poker_state_{port}.json")
                if game.STATEFILE.exists():
                    game.TABLE.__dict__.update(json.loads(game.STATEFILE.read_text()))
                t = game.TABLE
                for p in t.players:
                    p.setdefault("recovery", secrets.token_hex(5).upper())
                    p.setdefault("sitting", False)
                    p.setdefault("missed", False)
                    p.setdefault("leaving", False)
                    p.setdefault("admin_delta", 0)
                    p.setdefault("ack", 0)
                    p.setdefault("bought", t.settings["start"] if t.handnum == 0 else None)
                    game.SEEN[p["token"]] = time.time() - game.ONLINE_WINDOW
                # Existing app data may have been saved by a previous engine.
                # Keep players, balances, and old settings; fill only missing options.
                t.settings = {**game.DEFAULTS, **t.settings}
                t.paused_at = 0
                t.reset_vote = None
                if t.turn is not None:
                    t.turn_since = time.time()
                    if t.settings["timer"]:
                        t.deadline = time.time() + t.settings["timer"]
                game.save()
        except BaseException:
            server.server_close()
            raise

        def tick():
            while not stop.wait(0.5):
                with game.LOCK:
                    if game.TABLE.turn is not None:
                        old = copy.deepcopy(game.TABLE.__dict__)
                        try:
                            game.TABLE.tick()
                            if game.TABLE.dirty != old["dirty"]:
                                game.save()
                        except Exception as exc:
                            game.TABLE.__dict__.clear()
                            game.TABLE.__dict__.update(old)
                            print("Timer/save error:", repr(exc), flush=True)

        worker = threading.Thread(target=server.serve_forever, name="poker-http", daemon=True)
        ticker = threading.Thread(target=tick, name="poker-timer", daemon=True)
        worker.start()
        ticker.start()
        _server, _stop, _worker, _ticker = server, stop, worker, ticker
        return game.TABLE.code

def stop():
    global _server, _stop, _worker, _ticker
    with _life:
        if _server is None:
            return
        _stop.set()
        _server.shutdown()
        _server.server_close()
        _worker.join()
        _ticker.join()
        _server = _stop = _worker = _ticker = None
