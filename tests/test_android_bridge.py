"""Local integration tests for the exact Python adapter shipped in the Android project."""
import json
import pathlib
import socket
import tempfile
import unittest
import urllib.request
import engine_bridge as bridge

class AndroidBridgeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.port = sock.getsockname()[1]
        sock.close()
        self.base = f"http://127.0.0.1:{self.port}"
    def tearDown(self):
        bridge.stop()
        self.temp.cleanup()
    def req(self, path, data=None):
        req = urllib.request.Request(self.base + path,
            data=None if data is None else json.dumps(data).encode(),
            headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)
    def test_full_lifecycle_six_players(self):
        code = bridge.start(self.temp.name, self.port)
        with self.assertRaises(RuntimeError):
            bridge.start(self.temp.name, self.port)
        tokens=[]
        for i in range(6):
            r=self.req("/join",{"name":f"P{i}", "code":code, "nonce":f"{i+1:032x}"})
            tokens.append(r["token"])
        def player(i):
            return self.req("/state?token="+tokens[i])
        def act(i,kind,**kw):
            return self.req("/action",dict(token=tokens[i],kind=kind,revision=player(i)["revision"],**kw))
        act(0,"start")
        state=player(0)
        private=state["players"][0]["cards"]
        pub=self.req("/table/state")
        self.assertEqual(len(pub["players"]),6)
        self.assertFalse(any(p.get("shownCards") for p in pub["players"]))
        self.assertNotIn(tokens[0],json.dumps(pub))
        act(state["turn"],"call")
        saved=player(0)
        bridge.stop()
        with self.assertRaises(OSError):
            self.req("/table/state")
        self.assertEqual(bridge.start(self.temp.name,self.port),code)
        self.assertEqual(player(0)["players"][0]["cards"],private)
        self.assertEqual(player(0)["hand"],saved["hand"])
        self.assertEqual(player(0)["pot"],saved["pot"])
        bridge.stop()
        bridge.stop()
        self.assertEqual(bridge.start(self.temp.name,self.port),code)
    def test_legacy_saved_settings(self):
        code = bridge.start(self.temp.name, self.port)
        token = self.req("/join", {"name": "Captain", "code": code, "nonce": "1" * 32})["token"]
        bridge.stop()
        file = pathlib.Path(self.temp.name) / f"train_poker_state_{self.port}.json"
        saved = json.loads(file.read_text())
        saved["settings"] = {"start": 500, "sb": 5, "bb": 10, "increase": 0, "timer": 0, "rebuy": False, "mode": "casual"}
        file.write_text(json.dumps(saved))
        self.assertEqual(bridge.start(self.temp.name, self.port), code)
        state = self.req("/state?token=" + token)
        self.assertEqual(state["settings"]["start"], 500)
        self.assertEqual(state["settings"]["mode"], "casual")
        for key, value in bridge.game.DEFAULTS.items():
            if key not in saved["settings"]:
                self.assertEqual(state["settings"][key], value)
        self.assertEqual(state["players"][0]["name"], "Captain")

    def test_occupied_port(self):
        s=socket.socket()
        s.bind(("0.0.0.0",self.port));s.listen()
        try:
            with self.assertRaises(OSError):
                bridge.start(self.temp.name,self.port)
        finally:
            s.close()
        self.assertTrue(bridge.start(self.temp.name,self.port))
    def test_bad_saved_state_not_erased(self):
        file=pathlib.Path(self.temp.name)/f"train_poker_state_{self.port}.json"
        file.write_text("broken")
        with self.assertRaises(ValueError): bridge.start(self.temp.name,self.port)
        self.assertEqual(file.read_text(),"broken")
        file.unlink()
        self.assertTrue(bridge.start(self.temp.name,self.port))

if __name__ == "__main__": unittest.main(verbosity=2)
