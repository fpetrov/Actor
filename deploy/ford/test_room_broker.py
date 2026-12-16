from concurrent.futures import ThreadPoolExecutor
import json
import tempfile
import unittest
from unittest.mock import patch
import room_broker

from room_broker import Broker, Failure, GRACE


class FakeWorker:
    def __init__(self, *args, **kwargs):
        self.alive = True

    def poll(self):
        return None if self.alive else 0

    def terminate(self):
        self.alive = False

    def kill(self):
        self.alive = False

    def wait(self, timeout):
        return 0


class RoomBrokerTest(unittest.TestCase):
    def setUp(self):
        self.clock = 100
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.b = Broker("/server", "localhost", "http://127.0.0.1", 7790, 2,
                        self.tmp.name, FakeWorker, lambda: self.clock)
        self.addCleanup(self.b.close)

    def call(self, method, path, args=None, auth="", remote="127.0.0.1"):
        return self.b.route(method, path, args or {}, remote, auth)

    def test_only_local_play_requests_a_silent_authority(self):
        for host, loopback, quiet, expect in [
            ("127.0.0.1", "1", "1", True), ("127.0.0.1", "1", "0", False),
            ("127.0.0.1", "0", "1", False), ("remote", "1", "1", False),
        ]:
            args = []
            def launch(argv, **kwargs):
                args.extend(argv)
                return FakeWorker()
            broker = Broker("/server", host, "http://127.0.0.1", 7790, 2,
                            self.tmp.name, launch, lambda: self.clock)
            self.addCleanup(broker.close)
            with patch.dict("os.environ", FORD_QUIET=quiet, FORD_LOOPBACK_ONLY=loopback):
                broker.route("POST", "/rooms", dict(protocol=room_broker.VERSION, name="Лес",
                             playerName="Лада", capacity=4), "127.0.0.1", "")
            self.assertEqual("-disableaudio" in args, expect)

    def create(self, name="Лес", capacity=2):
        return self.call("POST", "/rooms", {"protocol": room_broker.VERSION, "name": name, "playerName": "Лада", "capacity": capacity})

    def worker(self, code, method, data):
        return self.call("POST", f"/internal/{code}/{method}", data, "Bearer "+self.b.rooms[code].secret)

    def fail(self, status, fn):
        with self.assertRaises(Failure) as error:
            fn()
        self.assertEqual(status, error.exception.code)

    def test_capacity_discovery_and_isolation(self):
        grants = [self.create(name) for name in ["Река", "Брод"]]
        self.assertNotEqual(grants[0]["port"], grants[1]["port"])
        self.assertNotEqual(grants[0]["code"], grants[1]["code"])
        self.assertEqual([r["players"] for r in self.call("GET", "/rooms")["rooms"]], [1, 1])
        self.fail(503, lambda: self.create("Тропа"))
        code = grants[0]["code"]
        self.fail(403, lambda: self.worker(code, "redeem", {"ticket": grants[1]["ticket"]}))
        second = self.call("POST", "/rooms/"+code+"/join", {"protocol": room_broker.VERSION, "playerName": "Савва"})
        self.assertEqual(second["peer"], 2)
        self.fail(409, lambda: self.call("POST", "/rooms/"+code+"/join", {"protocol": room_broker.VERSION, "playerName": "Илья"}))
        self.assertNotIn("resumeToken", str(self.call("GET", "/rooms")))

    def test_invite_room_reserves_four_agents_and_requires_all_six_online(self):
        admissions = []

        def launch(_, **kwargs):
            admission = kwargs["env"].get("FORD_AGENT_ADMISSION")
            if admission:
                admissions.append(json.loads(admission))
            return FakeWorker()

        self.b.launch = launch
        self.b.agent_python = "/vigil/bin/python"
        self.b.max_agents = 4
        config = dict(protocol=room_broker.VERSION, name="Дозор", playerName="Степан",
                      capacity=6, agents=4, inviteOnly=True, waitForFull=True)
        host = self.call("POST", "/rooms", config)
        code = host["code"]
        path = "/rooms/" + code
        self.assertEqual(self.call("GET", "/rooms")["rooms"], [])
        lobby = self.call("GET", path)
        self.assertEqual((lobby["players"], lobby["agents"], lobby["pendingAgents"]), (5, 4, 4))
        self.assertTrue(lobby["waitForFull"])
        self.fail(503, lambda: self.call("POST", "/rooms", config))
        self.assertEqual(len(self.b.rooms), 1)
        players = [self.worker(code, "redeem", {"ticket": grant["ticket"]}) for grant in [host, *admissions]]
        guest = self.call("POST", path + "/join", dict(protocol=room_broker.VERSION, playerName="Марта", guestOnly=True))
        self.assertEqual(guest["peer"], 6)
        self.fail(409, lambda: self.worker(code, "start", dict(owner=1, seats=players)))
        players.append(self.worker(code, "redeem", {"ticket": guest["ticket"]}))
        self.worker(code, "start", dict(owner=1, seats=players))
        self.assertTrue(self.call("GET", path)["started"])
        self.worker(code, "beat", dict(started=False, owner=1, seats=players))
        lobby = self.call("GET", path)
        self.assertEqual(lobby["agents"], 4)
        self.assertFalse(lobby["waitForFull"])
        self.worker(code, "start", dict(owner=1, seats=players))

    def test_failed_initial_agent_launch_cleans_up_the_room(self):
        workers = []

        def launch(*_, **kwargs):
            if len(workers) == 2:
                raise OSError("agent cannot start")
            workers.append(FakeWorker())
            return workers[-1]

        self.b.launch = launch
        self.b.agent_python = "/vigil/bin/python"
        self.b.max_agents = 4
        config = dict(protocol=room_broker.VERSION, name="Дозор", playerName="Степан", capacity=6, agents=4)
        self.fail(503, lambda: self.call("POST", "/rooms", config))
        self.assertFalse(self.b.rooms)
        self.assertEqual(len(workers), 2)
        self.assertFalse(any(worker.alive for worker in workers))

    def test_agent_seats_are_owner_managed_and_survive_rounds(self):
        launches = []

        def launch(argv, **kwargs):
            launches.append((argv, kwargs, FakeWorker()))
            return launches[-1][2]

        self.b.launch = launch
        self.b.agent_python = "/vigil/bin/python"
        self.b.max_agents = 1
        self.b.agent_terra = True
        self.b.agent_qwen = "http://127.0.0.1:8791"
        host = self.create(capacity=3)
        path = "/rooms/" + host["code"]
        guest = self.call("POST", path + "/join", dict(protocol=room_broker.VERSION, playerName="Марта"))

        def member(grant):
            return self.worker(host["code"], "redeem", dict(ticket=grant["ticket"]))

        h, g = member(host), member(guest)
        def beat(started, *seats):
            return self.worker(host["code"], "beat", dict(started=started, seats=seats, owner=h["peer"]))

        def change(grant, action="add-agent"):
            return self.call("POST", path + "/" + action,
                             dict(protocol=room_broker.VERSION, resumeToken=grant["resumeToken"]))

        beat(False, h, g)
        self.fail(403, lambda: change(guest))
        with patch.dict("os.environ", FORD_WORKER_KEY="protected", FORD_DTLS_KEY="protected"):
            room = change(host)
        self.assertEqual((room["players"], room["agents"], room["pendingAgents"]), (3, 1, 1))
        self.assertEqual(room["agentPeers"], [3])
        self.assertNotIn("resumeToken", str(room))
        cmd, config, agent = launches[-1]
        self.assertEqual(cmd[1:3], ["-m", "actor_vigil.room_agent"])
        self.assertNotIn("FORD_DTLS_KEY", config["env"])
        self.assertNotIn("FORD_WORKER_KEY", config["env"])
        self.assertEqual(config["env"]["VIGIL_TERRA_BALLOT"], "1")
        self.assertEqual(config["env"]["VIGIL_COUNCIL_CHAT"], "1")
        self.assertEqual(config["env"]["VIGIL_TERRA_PLANNING"], "1")
        self.assertEqual(config["env"]["VIGIL_QWEN_URL"], "http://127.0.0.1:8791")
        self.fail(503, lambda: change(host))
        def start(*seats):
            return self.worker(host["code"], "start", dict(owner=h["peer"], seats=seats))

        self.fail(409, lambda: start(h, g))
        grant = json.loads(config["env"]["FORD_AGENT_ADMISSION"])
        bot = member(grant)
        self.assertTrue(bot["agent"])
        self.fail(409, lambda: start(h, g))
        start(h, g, bot)
        self.fail(409, lambda: change(host, "remove-agent"))
        beat(True, h, g, bot)
        beat(False, h, g, bot)
        self.assertEqual(self.call("GET", path)["pendingAgents"], 0)
        self.assertTrue(agent.alive)
        self.assertEqual(change(host, "remove-agent")["agents"], 0)
        self.assertFalse(agent.alive)
        self.assertEqual(beat(False, h, g)["expired"], [dict(peer=3, generation=1)])

    def test_phone_can_join_but_cannot_inherit_hosting(self):
        room = self.create(capacity=3)
        code = room["code"]
        phone = self.call("POST", f"/rooms/{code}/join",
                          dict(protocol=room_broker.VERSION, playerName="Телефон", guestOnly=True))
        joined = self.worker(code, "redeem", {"ticket": phone["ticket"]})
        self.assertTrue(joined["guestOnly"])
        self.worker(code, "beat", dict(owner=phone["peer"], seats=[joined]))
        self.fail(403, lambda: self.call(
            "POST", f"/rooms/{code}/add-agent",
            dict(protocol=room_broker.VERSION, resumeToken=phone["resumeToken"])))
        self.fail(403, lambda: self.worker(code, "start", dict(owner=phone["peer"], seats=[joined])))

    def test_agent_failure_releases_place_and_empty_room_stops_agents(self):
        launches = []

        def launch(*args, **kwargs):
            launches.append(FakeWorker())
            return launches[-1]

        self.b.launch = launch
        self.b.agent_python = "/vigil/bin/python"
        host = self.create()
        code = host["code"]
        path = "/rooms/" + code
        body = dict(protocol=room_broker.VERSION, resumeToken=host["resumeToken"])
        h = self.worker(code, "redeem", dict(ticket=host["ticket"]))
        self.worker(code, "beat", dict(owner=h["peer"], seats=[h]))
        self.call("POST", path + "/add-agent", body)
        launches[-1].terminate()
        self.b.sweep()
        room = self.call("GET", path)
        self.assertEqual(room["agents"], 0)
        self.assertTrue(room["agentError"])
        self.worker(code, "beat", dict(owner=h["peer"], seats=[h], ack=[dict(peer=2, generation=0)]))
        self.call("POST", path + "/add-agent", body)
        agent = launches[-1]
        self.call("POST", path + "/leave", body)
        self.b.sweep()
        self.clock += 5
        self.b.sweep()
        self.fail(404, lambda: self.call("GET", path))
        self.assertFalse(agent.alive)

    def test_ticket_redeemed_once_and_resume_fenced(self):
        a = self.create()
        code = a["code"]
        p = self.worker(code, "redeem", {"ticket": a["ticket"]})
        self.fail(403, lambda: self.worker(code, "redeem", {"ticket": a["ticket"]}))
        self.worker(code, "beat", {"started": True, "seats": [p]})
        self.assertTrue(self.call("GET", "/rooms/"+code)["started"])
        self.fail(409, lambda: self.call("POST", "/rooms/"+code+"/join", {"protocol": room_broker.VERSION, "playerName": "Новый"}))
        resume = self.call("POST", "/rooms/"+code+"/resume", {"protocol": room_broker.VERSION, "resumeToken": a["resumeToken"]})
        self.assertNotEqual(a["ticket"], resume["ticket"])
        again = self.worker(code, "redeem", {"ticket": resume["ticket"]})
        self.assertEqual(p["peer"], again["peer"])
        self.assertGreater(again["generation"], p["generation"])
        self.worker(code, "beat", {"started": True, "seats": []})
        self.clock += GRACE + 1
        self.worker(code, "beat", {"started": True, "seats": []})
        self.b.sweep()
        self.fail(403, lambda: self.call("POST", "/rooms/"+code+"/resume", {"protocol": room_broker.VERSION, "resumeToken": a["resumeToken"]}))
        self.assertIn({"peer": 1, "generation": 2}, self.worker(code, "beat", {"started": True})["expired"])

    def test_explicit_leave_acks_before_seat_reuse(self):
        a = self.create()
        code = a["code"]
        p = self.worker(code, "redeem", {"ticket": a["ticket"]})
        self.call("POST", "/rooms/"+code+"/leave", {"protocol": room_broker.VERSION, "resumeToken": a["resumeToken"]})
        gone = self.worker(code, "beat", {"started": False})["expired"]
        self.assertEqual(gone, [{"peer": p["peer"], "generation": p["generation"]}])
        b = self.call("POST", "/rooms/"+code+"/join", {"protocol": room_broker.VERSION, "playerName": "Илья"})
        self.assertEqual(b["peer"], 2)
        self.assertEqual([], self.worker(code, "beat", {"ack": gone})["expired"])
        c = self.call("POST", "/rooms/"+code+"/join", {"protocol": room_broker.VERSION, "playerName": "Лука"})
        self.assertEqual(c["peer"], 1)

    def test_limits_and_worker_auth(self):
        for count in [1, 9, True, "3"]:
            self.fail(400, lambda: self.create(capacity=count))
        a = self.create()
        code = a["code"]
        self.fail(403, lambda: self.call("POST", "/internal/"+code+"/beat", {}))
        self.fail(403, lambda: self.call("POST", "/internal/"+code+"/beat", {}, "Bearer "+self.b.rooms[code].secret, "192.0.2.20"))
        self.fail(409, lambda: self.call("POST", "/rooms/"+code+"/join", {"protocol": 1,"playerName":"Илья"}))
        self.fail(400, lambda: self.call("POST", "/rooms/"+code+"/join", {"protocol": room_broker.VERSION,"playerName":"\n"}))

    def test_simultaneous_claims_never_overbook_or_duplicate_seats(self):
        code = self.create(capacity=8)["code"]

        def join(index):
            try:
                return self.call("POST", "/rooms/"+code+"/join", {"protocol": room_broker.VERSION, "playerName": "Житель "+str(index)})["peer"]
            except Failure as error:
                self.assertEqual(409, error.code)
                return None

        with ThreadPoolExecutor(max_workers=12) as pool:
            claims = list(pool.map(join, range(20)))
        self.assertEqual(sorted(v for v in claims if v is not None), list(range(2, 9)))
        self.assertEqual(self.call("GET", "/rooms/"+code)["players"], 8)

    def test_reap_crashed_or_stalled_workers(self):
        a,b = self.create("А"),self.create("Б")
        self.b.rooms[a["code"]].process.kill()
        self.clock+=70
        self.b.sweep()
        self.assertEqual([],self.call("GET","/rooms")["rooms"])
        self.b.sweep()
        c=self.create()
        self.assertEqual(c["port"],7790)


if __name__ == "__main__":
    unittest.main()
