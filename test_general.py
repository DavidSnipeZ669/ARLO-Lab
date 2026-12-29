import unittest
from mc_player import *
from mc_release import candidate


class General(unittest.TestCase):
    def test_dynamics(self):
        net, c = champion()
        a = torch.zeros(2, H, D)
        a[1, 1, 0] = 1
        z = torch.zeros(2, 96)
        with torch.no_grad():
            u, v = net(
                z, a, torch.ones(2, H, K), torch.ones(2, H) * 100, torch.zeros(2, H, K)
            )
        self.assertTrue(torch.allclose(u[0, 0], u[1, 0]))
        self.assertGreater(float((u[0, -1] - u[1, -1]).abs().max()), 1e-7)
        self.assertEqual(v.shape, (2, H, 5))

    def test_masks(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "record"
            z = np.zeros(10, dtype=DT)
            z["ms"] = np.arange(10) * 100
            z["mask"][1] = 1
            z["mouse"][2, 0] = -7
            z.tofile(p)
            rows = read(
                dict(n=10, keys=[87], stat=signature(p), path=str(p), offset=0), 2
            )
            x, a, m, t, d, y = rows[0]
            self.assertTrue((m[:, VK.index(187)] == 0).all() and (d == -1).all())
            self.assertEqual(a[0, 0], 1)
            self.assertEqual(a[1, K], -7)

    def test_world(self):
        x = read_proof("v2trial")
        self.assertEqual(count(x, 7), 5)
        self.assertEqual(count(read_proof("v2preflight"), 7, 45), 3)
        for name, what in [("a9aea7bca0-3", "plant"), ("f840b7a7bd-2", "build")]:
            a, b = read_proof(name + "-before"), read_proof(name)
            self.assertEqual(verify(a, b, b, action(what)), "placed " + what)
            self.assertFalse(verify(a, a, a, action(what)))

    def test_experience(self):
        with np.load(BUF / "986ae06d0b-8.npz") as z:
            self.assertEqual(len(z["actions"]) + 1, len(z["rgb"]))
            self.assertTrue((np.diff(z["ms"]) > 0).all())
            self.assertGreater(z["actions"][:, VK.index(187)].sum(), 0)
            self.assertTrue(
                np.array_equal(
                    z["actions"][:, VK.index(187)], z["actions"][:, VK.index(1)]
                )
            )

    def test_rejection(self):
        with self.assertRaises(ValueError):
            candidate("candidate-1-1798544410156773500.pt")

    def test_death_and_island(self):
        self.assertTrue(fallen(read_proof("death-confirmed")))
        self.assertFalse(fallen(read_proof("revived")))
        self.assertEqual(direction(island(read_proof("lost1"))), (65,))
        self.assertIsNone(island(read_proof("v2trial")))

    def test_completion(self):
        self.assertTrue(tasks_done(read_proof("338e527c5f-quest4")))
        self.assertFalse(tasks_done(read_proof("0732cb2e0402-7-screen")))

    def test_run_boundary(self):
        from mc_rehearse import split_runs

        rows = [
            Path(f"{run}-{step}.npz")
            for run in ("test", "train")
            for step in range(280)
        ]
        train, hold = split_runs(rows)
        self.assertTrue(train and hold)
        self.assertFalse(
            {p.stem.split("-")[0] for p in train} & {p.stem.split("-")[0] for p in hold}
        )

    def test_no_focus_theft(self):
        from unittest.mock import patch

        with patch("mc_player.foreground", return_value=None), patch(
            "mc_player.gui.ShowWindow"
        ) as show:
            self.assertFalse(clear_capture_overlay(123))
            show.assert_not_called()

    def test_last_sapling(self):
        self.assertTrue(has_sapling(read_proof("auto-state")))
        self.assertIsNone(has_sapling(read_proof("5d519bc8a2-7")))
        self.assertFalse(has_sapling(read_proof("revived")))

    def test_interruption(self):
        from unittest.mock import patch, MagicMock

        p = object.__new__(Player)
        p.seq = 7
        p.run = "offline"
        p.interruptions = 0
        p.inflight = "plant"
        p.hist = []
        p.previous = np.ones(D)
        p.last = []
        p.path = Path("unused")
        p.mem = {"step": 7}
        p.guard = MagicMock()
        p.status = MagicMock()
        x = read_proof("revived")
        p.frame = MagicMock(
            side_effect=[RuntimeError("Enrolled viewport lost"), x, x, x]
        )
        with patch("mc_player.log"), patch("mc_player.time.sleep"):
            p.recover("Enrolled viewport lost")
        self.assertEqual(p.frame.call_count, 4)
        self.assertEqual(p.mem["cooldown"]["plant"], 9)
        self.assertEqual(p.seq, 7)
        self.assertIsNone(p.inflight)
    def test_controller_identity(self):
        from unittest.mock import patch,Mock
        from mc_autoplay import other
        def proc(name,*args):
            return Mock(pid=99999999,info=dict(name=name,cmdline=[name,*args]))
        for p,expected in [(proc("black.exe","mc_player.py"),False),(proc("python.exe","-m","black","mc_player.py"),False),(proc("python.exe","-B","-u","mc_player.py"),True),(proc("pythonw.exe","-B","pilot.py"),True),(proc("python.exe","-m","mc_player"),True)]:
            with patch("mc_autoplay.psutil.process_iter",return_value=[p]):self.assertEqual(other(),expected)
