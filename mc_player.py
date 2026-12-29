"""ARLO v2: interactive singleplayer, learned proposals with visual affordance filters."""

import time, os, json, sys, uuid, msvcrt, ctypes, collections, math, subprocess, re, argparse
import numpy as np, cv2, mss, win32api as api, win32gui as gui, win32process
from mc_dynamics import *
from mc_counts import count, changed
from mc_screen import foreground, grab
from mc_autoplay import Ledger, pressed, other, STOP, check, paused
from mc_contracts import icon
from mc_loop import (
    hud,
    inventory,
    pinned,
    dialog,
    ocr,
    death,
    read_proof,
    match,
    small,
    locate,
    task_centers,
    tasks_done,
    log_slot,
    grassy_path,
    wood_center,
)
from mc_vision import save_view
from mc_promote import A
from mc_chapters import TITLES, selected

WORLD = "ARLO Trial 2912 A"
BUF = R / "experience"
BUF.mkdir(exist_ok=True)
STATUS = R / "status.json"


def data(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def log(row):
    with (R / "results.jsonl").open("a", encoding="utf8") as f:
        f.write(json.dumps(dict(at=time.time(), **row)) + "\n")


def champion():
    c = data(R / "champion.json", {})
    p = R / c["file"]
    if p.resolve().parent != R.resolve() or digest(p) != c["sha"]:
        raise ValueError("champion digest")
    return load(p)[0], c


def key(v, down):
    if v in [1, 2]:
        api.mouse_event(({1: 2, 2: 8} if down else {1: 4, 2: 16})[v], 0, 0)
    else:
        api.keybd_event(v, api.MapVirtualKey(v, 0), 8 if down else 10, 0)


def action(name, keys=(), mouse=(0, 0), ms=120, utility=0.0, point=None):
    return dict(
        name=name, keys=list(keys), mouse=mouse, ms=ms, utility=utility, point=point
    )


def code(a):
    u = np.zeros(D, "f")
    for v in a["keys"]:
        u[VK.index(v)] = 1
    u[K : K + 2] = a["mouse"]
    return u


def slots(x):
    return [round(float(icon(x, 2, j).std())) for j in range(9)]


def nearby_region(x, p):
    i, j = p
    return x[j - 12 : j + 12, i - 14 : i + 14]


def crop(x):
    return x[180:1100:8, 460:1940:8]


def delta(x, y):
    return float(np.abs(crop(x).astype("f") - crop(y)).mean())


def ground(x):
    a = x[570:790:4, 1160:1400:4].astype("i2")
    return (a[:, :, 1] > a[:, :, 2] + 20).mean() > 0.72


def signal(x):
    t = x[2:29, 1060:1500]
    return ((t.min(2) > 184) * 255).astype("u1")


def detect_drop(x):
    # Compact isolated objects surrounded by a continuous grass surface.
    a = x[570:1150:2, 670:1890:2].astype("i2")
    g = ((a[:, :, 1] > a[:, :, 2] + 20) & (a[:, :, 1] > a[:, :, 0])).astype("u1")
    _, _, boxes, _ = cv2.connectedComponentsWithStats(1 - g)
    pts = []
    for i, j, w, h, n in boxes[1:]:
        if (
            12 < w < 90
            and 12 < h < 90
            and 0.35 < w / h < 2.5
            and i > 10
            and j > 10
            and j + h < 280
            and i + w < 600
            and n > 0.54 * w * h
            and np.median(a[j : j + h, i : i + w, 0] - a[j : j + h, i : i + w, 2]) > 6
        ):
            if g[j - 8 : j + h + 8, i - 8 : i + w + 8].mean() > 0.34:
                pts.append((670 + 2 * i + w, 570 + 2 * j + h))
    return min(pts, key=lambda p: abs(p[0] - 1280)) if pts else None


from functools import lru_cache


@lru_cache(maxsize=4)
def reference(name):
    return read_proof(name)


def has_sapling(x):
    return locate(
        x,
        reference("5372ad01037a-7-after")[1350:1368, 1267:1290],
        (1098, 1342, 1462, 1387),
        0.84,
    )


def verify(x, y, z, a):
    # Delayed second frame, never consult predicted logits or inferred counts.
    if not hud(y) or not hud(z):
        return ""
    gain = changed(x, y, z)
    if gain:
        return gain
    old = slots(x)
    new = slots(y)
    late = slots(z)
    if any(o < 21 and n > 31 and m > 31 for o, n, m in zip(old, new, late)):
        return "new occupied slot"
    if a["name"] in ("plant", "build"):
        j = hud(x)[1]
        before = count(x, j)
        after = count(z, j)
        if (
            before
            and (
                (before == 2 and not after and late[j] > 30 and new[j] > 30)
                or after == before - 1
            )
            and count(y, j) == after
        ):
            if delta(x, y) > 1 and delta(x, z) > 1:
                return "placed " + a["name"]
    if (
        a["name"] == "gather"
        and all(match(signal(x), signal(v)) < 0.72 for v in (y, z))
        and delta(x, y) > 1
    ):
        return "target changed"
    return ""


def goals(text):
    return [
        g
        for g, p in [
            ("harvest", "log|wood|mine|harvest|gather"),
            ("plant", "plant|sapling|grow"),
            ("craft", "craft|compress"),
            ("build", "place|build|platform"),
            ("explore", "explore|look|search"),
        ]
        if re.search(p, text.lower())
    ]


from mc_rescue import island, direction

_write = atomic_json


def atomic_json(path, payload):
    for n in range(8):
        try:
            return _write(path, payload)
        except PermissionError:
            if n == 7:
                raise
            time.sleep(0.018)


def fallen(x):
    r = reference("rescue2")

    def shape(a):
        return (a.min(2) > 218).astype("u1")

    return all(
        match(shape(x[y:b, l:h]), shape(r[y:b, l:h])) > 0.9
        for y, b, l, h in [
            (105, 158, 1175, 1385),
            (496, 527, 1204, 1356),
            (542, 571, 1190, 1370),
        ]
    )


def safe_footing(x):
    # A patch of grass at the crosshair alone is insufficient near the void.
    a = x[720:1280:7, 935:1625:7].astype("i2")
    r, g, b = a.transpose(2, 0, 1)
    valid = (g > b + 20) & (g > r)
    return all(v.mean() > 0.7 for v in np.array_split(valid, 3, axis=1))


def clear_capture_overlay(h):
    # Never activate a window or route input through an obstruction.
    if foreground("Singleplayer") != h or not data(R / "settings.json", {}).get(
        "minimize_outplayed", True
    ):
        return False
    try:
        pos = gui.ClientToScreen(h, (1280, 693))
        w = gui.GetAncestor(gui.WindowFromPoint(pos), 2)
        if not w or w == h or gui.GetWindowText(w) != "Outplayed":
            return False
        if (
            psutil.Process(win32process.GetWindowThreadProcessId(w)[1]).name().lower()
            != "overwolf.exe"
        ):
            return False
        if (
            gui.GetForegroundWindow() != h
            or gui.GetAncestor(gui.WindowFromPoint(pos), 2) != w
        ):
            return False
        gui.ShowWindow(w, 7)  # SW_SHOWMINNOACTIVE
        return True
    except (psutil.Error, gui.error):
        return False


class Player:
    def __init__(self, h, camera, trial):
        self.paired = ""
        self.instruction = ""
        self.h = h
        self.camera = camera
        self.trial = trial
        self.net, self.c = champion()
        self.ledger = Ledger(A / "ledger", WORLD, self.c)
        self.path = R / "memory.json"
        past = data(A / "quest-0903bcc14852.json", {})
        self.mem = data(
            self.path,
            dict(
                history=past.get("finished", []),
                prior_failures=past.get("failures", {}),
                values={},
                wins=0,
                events=0,
                stalls=0,
                goals=[],
                step=0,
            ),
        )
        self.run = uuid.uuid4().hex[:10]
        self.start = time.time()
        self.cache = {}
        self.seq = 0
        self.hist = collections.deque(maxlen=6)
        self.last = collections.deque(maxlen=6)
        self.timings = []
        self.capture_times = collections.deque(maxlen=512)
        self.decision_times = collections.deque(maxlen=128)
        self.idle = 0
        self.nextcheck = 0
        self.nextstatus = 0
        self.goal = "Observe"
        self.gains = 0
        self.stuck = 0
        self.metrics = {}
        self.previous = np.zeros(D, "f")
        self.nexttrain = 0
        self.watchdog = 0
        self.sweep = 0
        self.lastdrop = None
        self.noise = 0
        self.nextroom = 0
        self.interruptions = 0
        self.inflight = None
        self.changed_view = False

    def guard(self):
        check(foreground("Singleplayer") == self.h, pressed(119) or STOP.exists())
        if time.monotonic() > self.nextcheck:
            if other() or self.ledger.life() >= 10:
                raise RuntimeError("Controller conflict or death cap")
            self.nextcheck = time.monotonic() + 1

    def frame(self):
        self.guard()
        f = grab(self.camera, self.h, self.seq, 1, packed=True)
        if not f or f.pixels.shape != (1387, 2560, 3):
            raise RuntimeError("Enrolled viewport lost")
        self.capture_times.append(time.monotonic())
        return f.pixels

    def status(self, mode, **info):
        if time.monotonic() > self.nextstatus:
            self.metrics = dict(
                cpu=psutil.cpu_percent(),
                ram_mb=round(psutil.Process().memory_info().rss / 2**20),
                available_mb=round(psutil.virtual_memory().available / 2**20),
                vram_mb=gpu(),
            )
            self.nextstatus = time.monotonic() + 4
        now = time.monotonic()
        def rate(q):
            span=min(10., now-q[0]) if q else 0
            return round(sum(now-t < span for t in q)/span,2) if span >= 1 else 0
        atomic_json(
            STATUS,
            dict(
                pid=os.getpid(),
                bot="ARLO latent player",
                mode=mode,
                run=self.run,
                at=time.time(),
                model=self.c["file"],
                goal=self.goal,
                verified=self.mem["wins"],
                quests=len(self.mem.get("quests", [])),
                steps=self.seq,
                age=round(time.time() - self.start),
                stalls=self.stuck,
                interruptions=self.interruptions,
                deaths=self.ledger.life(),
                capture_fps=rate(self.capture_times),
                decisions_s=rate(self.decision_times),
                latency_ms=(
                    round(float(np.median(self.timings[-80:])), 2)
                    if self.timings
                    else 0
                ),
                **self.metrics,
                **info
            ),
        )

    def label(self, x):
        mask = signal(x)
        if mask.sum() < 40 * 255:
            return ""
        k = hash(mask.tobytes())
        if k not in self.cache:
            if len(self.cache) > 120:
                self.cache.clear()
            self.cache[k] = (
                ocr(cv2.cvtColor(255 - mask, cv2.COLOR_GRAY2RGB)).lower().strip()
            )
        return self.cache[k]

    @torch.inference_mode()
    def choose(self, x, opts):
        t = time.perf_counter()
        self.hist.append((small(x), self.previous))
        frames, prev = map(np.stack, zip(*self.hist))
        imgs = torch.from_numpy(frames).permute(0, 3, 1, 2).float() / 255
        pa = torch.from_numpy(prev)
        pa[:, K:] = (pa[:, K:] / torch.tensor([35.0, 35.0, 120.0])).tanh()
        logits, mouse = self.net.actor(imgs[None], pa[None])
        p = logits[0, -1].sigmoid()
        # Actor proposes a continuous view change as well as scoring skill combinations.
        if (
            len(opts) > 1
            and hud(x)
            and self.goal not in ("Recover inventory", "Recover sight of terrain")
        ):
            v = (mouse[0, -1, :2].clip(-0.95, 0.95).atanh() * 35).round().int().tolist()
            if max(map(abs, v)) >= 6:
                opts.append(action("actor-look", mouse=tuple(v), utility=0.1))
        n = len(opts)
        acts = torch.zeros(n, H, D)
        dur = torch.zeros(n, H, K)
        for i, o in enumerate(opts):
            a = torch.from_numpy(code(o))
            a[K:] = (a[K:] / torch.tensor([35, 35, 120])).tanh()
            acts[i, 0, K:] = a[K:]
            for j in range(H):
                frac = max(0, min(1, (o["ms"] - j * 120) / 120))
                if frac:
                    acts[i, j, :K] = a[:K]
                    dur[i, j] = a[:K] * frac
        z = self.net.encoder(imgs[-1:]).expand(n, -1)
        latent, q = self.net(
            z, acts, torch.ones_like(dur), torch.full((n, H), 120.0), dur
        )
        future = q.sigmoid().mean(1)
        scores = []
        for i, o in enumerate(opts):
            keys = acts[i, 0, :K] * self.net.known
            imitation = float(
                ((p - self.net.prior) * keys).sum() / keys.sum().clamp_min(1)
            ) - 0.24 * float((acts[i, 0, K:] - mouse[0, -1]).abs().mean())
            forecast = float(
                0.34 * future[i, 0]
                - 0.78 * future[i, 1]
                + 0.14 * future[i, 2]
                + 0.03 * (latent[i, -1] - z[i]).abs().mean().clamp_max(1)
            )
            name = o["name"]
            memory = self.mem["values"].get(self.goal + "|" + name, 0)
            penalty = 0.24 * sum(
                tuple(o["mouse"]) == v and v != (0, 0) for v in self.last
            )
            if self.last and np.dot(o["mouse"], self.last[-1]) < 0:
                penalty += 0.36
            scores.append(o["utility"] + imitation + forecast + memory - penalty)
        i = int(np.argmax(scores))
        a = opts[i]
        self.timings.append((time.perf_counter() - t) * 1000)
        a.update(
            policy_change=i != int(np.argmax([o["utility"] for o in opts])),
            score=round(scores[i], 4),
            alternatives=n,
        )
        return a

    def emit(self, a, x):
        self.guard()
        if any(pressed(v) for v in (16, 17, 18, 91, 92, 87, 65, 83, 68, 1, 2, 187)):
            raise RuntimeError("Owner input")
        if a["point"]:
            pos = gui.ClientToScreen(self.h, a["point"])
            if gui.WindowFromPoint(pos) != self.h:
                raise RuntimeError("Covered control")
            api.SetCursorPos(pos)
            time.sleep(0.08)
            self.guard()
            if api.GetCursorPos() != pos:
                raise RuntimeError("Pointer moved")
        view = self.frame()
        if hud(x) and (
            hud(view) != hud(x)
            or (1 in a["keys"] or 2 in a["keys"])
            and match(signal(x), signal(view)) < 0.85
        ):
            raise RuntimeError("Dispatch observation changed")
        if a["point"] and gui.WindowFromPoint(pos) != self.h:
            raise RuntimeError("Control covered")
        if (
            a["name"] in ("close", "resume")
            and a["point"]
            and match(nearby_region(x, a["point"]), nearby_region(view, a["point"]))
            < 0.52
        ):
            raise RuntimeError("Control changed")
        if a["name"] == "respawn" and not fallen(view):
            raise RuntimeError("Respawn changed")
        if not hud(x) and hud(view):
            raise RuntimeError("Unexpected menu dismissal")
        f = [small(view)]
        ts = [time.monotonic_ns()]
        labels = []
        dur = []
        held = []

        def sample(v, ratio):
            y = self.frame()
            ts.append(time.monotonic_ns())
            f.append(small(y))
            labels.append(v.copy())
            dur.append(v[:K] * ratio)
            return y

        u = code(a)
        dx, dy = a["mouse"]
        start = time.monotonic_ns()
        # Mouse movement completes in five pulses. Preserve all held actions.
        camera_only = bool(dx or dy) and not a["keys"] and not a["point"] and hud(view)
        end = start + (a["ms"] if not camera_only else 0) * 1000000
        try:
            for k in a["keys"]:
                self.guard()
                held.append(k)
                key(k, True)
            for j in range(5 if dx or dy else 0):
                self.guard()
                api.mouse_event(
                    1, *[round(v * (j + 1) / 5) - round(v * j / 5) for v in (dx, dy)]
                )
                time.sleep(0.009)
            while time.monotonic_ns() < end:
                self.guard()
                if (
                    time.monotonic_ns() - ts[-1] > 94000000
                    and end - time.monotonic_ns() > 50000000
                ):
                    y = sample(u, 1)
                    u[K:] = 0
                    if hud(x) and not hud(y):
                        break
                    if 1 in held and match(signal(x), signal(y)) < 0.7:
                        break
                time.sleep(0.012)
        finally:
            for k in reversed(held):
                key(k, False)
        up = time.monotonic_ns()
        def wait_sample():
            # Retain all five timed transitions and the learner's 40 ms minimum.
            if camera_only:
                while (left := 0.046 - (time.monotonic_ns() - ts[-1])/1e9) > 0:
                    self.guard()
                    time.sleep(min(left,0.012))
            else:
                time.sleep(0.077)
        if camera_only:
            wait_sample()
        else:
            time.sleep(max(0.01, 0.085 - (up - ts[-1]) / 1e9))
        y = sample(
            u, min(1, (up - max(start, ts[-1])) / max(1, time.monotonic_ns() - ts[-1]))
        )
        for j in range(4):
            wait_sample()
            z = sample(np.zeros(D, "f"), 0)
        self.previous = code(a)
        self.last.append(tuple(a["mouse"]))
        return (
            y,
            z,
            dict(
                rgb=np.stack(f),
                ms=np.array(ts) // 1000000,
                actions=np.stack(labels),
                duration=np.stack(dur),
                edges=[start, up],
                point=a["point"] or (-1, -1),
            ),
        )

    def options(self, x):
        cfg = data(R / "settings.json", {})
        wanted = goals(str(self.instruction or cfg.get("instruction", "")))
        prefs = wanted + self.mem["goals"]
        if inventory(x):
            self.goal = "Check inventory"
            if (
                "craft" in prefs
                and not self.mem.get("craft_attempt")
                and self.mem.get("can_compress")
                and self.mem.get("cooldown", {}).get("compress", 0) <= self.mem["step"]
            ):
                self.mem["craft_attempt"] = True
                # Inspect held stack in the inventory before offering compression.
                j = self.mem.get("slot", 0)
                p = (1134 + 36 * j, 828)
                api.SetCursorPos(gui.ClientToScreen(self.h, p))
                time.sleep(0.22)
                v = self.frame()
                if inventory(v) and re.search(
                    r"pebble|nugget|ingot",
                    ocr(v[760:915, p[0] + 18 : p[0] + 350]).lower(),
                ):
                    self.goal = "Compress held materials"
                    return [action("compress", [75], point=p)]
            return [action("inventory", [9])]
        if pinned(x):
            self.goal = "Read quest guidance"
            # Completed but unclaimed nodes wear a red circular exclamation badge.
            pending = self.mem.setdefault("reviewed", {})
            roi = x[70:1240, 365:2280]
            red = (
                (roi[:, :, 0] > 235) & (roi[:, :, 1] < 116) & (roi[:, :, 2] < 116)
            ).astype("u1")
            for l, t, w, h, area in cv2.connectedComponentsWithStats(red)[2][1:]:
                if not (15 <= w <= 22 and 15 <= h <= 22 and 130 <= area <= 270):
                    continue
                badge = roi[t : t + h, l : l + w]
                if (badge.min(2) > 220).sum() < 12:
                    continue
                point = (int(365 + l + w // 2 - 17), int(70 + t + h // 2 + 17))
                if str(point) in pending:
                    continue
                pending[str(point)] = time.time()
                self.mem["pending"] = str(point)
                save_view(self.run + "-review" + str(self.seq), x)
                return [action("inspect outcome", [1], point=point)]
            if self.mem.get("read_at", -100) < self.mem["step"] - 70:
                from mc_loop import frontier

                nodes = frontier(x)
                self.mem["read_at"] = self.mem["step"]
                seen = self.mem.setdefault("nodes", {})
                places = sorted(nodes, key=lambda p: seen.get(str(p[:2]), 0))
                if places:
                    i, j, _ = places[0]
                    seen[str((i, j))] = time.time()
                    return [action("inspect", [1], point=(i, j))]
            return [action("return", [190])]
        if not hud(x):
            c = dialog(x)
            if c:
                u, v = c
                info = ocr(x[v - 16 : 1398 - v, 2560 - u - 14 : u + 18])
                if self.mem.pop("pending", None):
                    proof = self.run + "-quest" + str(self.seq)
                    save_view(proof, x)
                    if tasks_done(x) and tasks_done(self.frame()):
                        self.mem.setdefault("quests", []).append(
                            dict(title=" ".join(info.split()[:5]), proof=proof)
                        )
                        log(dict(verified_quest=proof))
                self.mem["goals"] = list(
                    dict.fromkeys(goals(info) + self.mem["goals"])
                )[:5]
                log(
                    dict(
                        guidance=" ".join(info.split())[:350],
                        goals=self.mem["goals"],
                        checked=tasks_done(x),
                    )
                )
                return [action("close", [1], point=c)]
            if (fallen(x) and fallen(self.frame())) or (
                death(x) and death(self.frame())
            ):
                self.ledger.life(dead=True)
                self.mem["deaths"] = self.ledger.life()
                log(dict(outcome="death", reward=-10, run=self.run))
                for field in (
                    "recovered",
                    "exitwater",
                    "search",
                    "sidestep",
                    "aimgrave",
                    "red",
                    "neargrave",
                    "alignleaf",
                    "finetune",
                    "keyused",
                    "tombbase",
                ):
                    self.mem.pop(field, None)
                self.mem.update(rescue=False, down=False, steer=0)
                for name in ("advance", "retrieve", "air steer"):
                    self.mem["values"]["Explore island|" + name] = -1.6
                for name in ("advance", "retrieve", "air steer"):
                    self.mem.setdefault("cooldown", {})[name] = self.mem["step"] + 100
                atomic_json(self.path, self.mem)
                self.status("death detected")
                if (
                    self.ledger.life() >= 10
                    or not fallen(x)
                    or self.mem.get("respawn_at") == self.ledger.life()
                ):
                    raise RuntimeError("Retired or unconfirmed respawn")
                self.mem["respawn_at"] = self.ledger.life()
                self.goal = "Recover after death"
                return [action("respawn", [1], point=(1280, 511))]
            if paused(x):
                return [action("resume", [1], point=(1280, 370))]
            return []
        self.ledger.life(alive=True)
        self.mem["slot"] = j = hud(x)[1]
        if (
            not self.mem.get("guidance")
            or self.seq
            and self.seq % 85 == 0
            or self.mem.pop("review", False)
            or self.seq == 0
            and not self.mem.get("reviewed")
        ):

            self.mem["guidance"] = True
            return [action("quest guidance", [190])]
        if self.mem.get("respawn_at") and not self.mem.get("recovered"):
            if sum(v > 28 for v in slots(x)) >= 3:
                self.mem["recovered"] = True
                self.mem["goals"] = ["harvest", "plant"] + self.mem["goals"]
            else:
                self.goal = "Recover inventory"
                target = self.label(x)
                if (
                    self.mem.get("keyused")
                    and not self.mem.get("tombbase")
                    and not target
                ):
                    self.mem["tombbase"] = True
                    return [action("inspect base", mouse=(0, 43))]
                if "sapling" in target and not self.mem.get("sidestep"):
                    self.mem.update(sidestep=True, aimgrave=0, alignleaf=6)
                    return [action("avoid occlusion", [160, 65, 87], ms=1020)]
                if re.search(r"grave|tomb|corpse", target):
                    return [action("recover inventory", [2], utility=1)]
                a = x[910:1130, 1100:1460].astype("i2")
                if (
                    "grass" in target
                    and ground(x)
                    and (a[:, :, 2] > a[:, :, 0] + 30).mean() > 0.65
                    and not self.mem.get("exitwater")
                ):
                    self.mem["exitwater"] = True
                    return [action("exit water", [32, 87], ms=505)]
                raw = x[180:1060:3, 240:2250:3].astype("i2")
                r, g, b = raw.transpose(2, 0, 1)
                cross = ((r > g * 2) & (r > b * 2) & (r > 52)).astype("u1")
                boxes = cv2.connectedComponentsWithStats(cross)[2][1:]
                for l, t, width, height, area in boxes:
                    if (
                        area > 95
                        and 0.38 < width / height < 1.5
                        and area < width * height * 0.85
                        and self.mem.get("red", 0) < 6
                    ):
                        dx, dy = 3 * (l + width / 2) - 1040, 3 * (t + height / 2) - 513
                        self.mem["red"] = self.mem.get("red", 0) + 1
                        if abs(dx) < 48 and abs(dy) < 48:
                            return [action("unlock tomb", [160, 2], ms=240)]
                        return [
                            action(
                                "aim at cross",
                                mouse=(
                                    round(
                                        0.58 * math.degrees(math.atan2(dx, 490)) / 0.15
                                    ),
                                    round(
                                        0.54 * math.degrees(math.atan2(dy, 490)) / 0.15
                                    ),
                                ),
                            )
                        ]
                leaves = (g > 1.43 * r) & (g > b + 30) & (g > 85)
                if (
                    leaves.sum() > 160
                    and abs(np.where(leaves)[1].mean() * 3 - 1040) < 95
                ):
                    if grassy_path(x) and not target and not self.mem.get("neargrave"):
                        self.mem["neargrave"] = True
                        return [action("close distance", [160, 87], ms=985)]
                    w = raw[140:215, 315:380]
                    iy, ix = np.where((w.min(2) > 135) & (w.max(2) - w.min(2) < 25))
                    if (
                        len(ix) > 100
                        and self.mem.get("neargrave")
                        and self.mem.get("finetune", 0) >= 4
                        and not self.mem.get("keyused")
                    ):
                        self.mem["keyused"] = True
                        return [action("use recovery key", [2])]
                    if len(ix) > 100 and self.mem.get("finetune", 0) < 4:
                        self.mem["finetune"] = self.mem.get("finetune", 0) + 1
                        return [
                            action(
                                "inspect pale surface",
                                mouse=(
                                    round((ix.mean() * 3 - 95) * 0.52),
                                    round((iy.mean() * 3 - 93) * 0.51),
                                ),
                            )
                        ]
                if leaves.sum() > 160 and self.mem.get("alignleaf", 0) < 5:
                    yy, xx = np.where(leaves)
                    du, dv = xx.mean() * 3 - 1040, yy.min() * 3 - 513
                    self.mem["alignleaf"] = self.mem.get("alignleaf", 0) + 1
                    return [
                        action(
                            "inspect near seedling",
                            mouse=(
                                round(0.65 * math.degrees(math.atan2(du, 490)) / 0.15),
                                round(0.52 * math.degrees(math.atan2(dv, 490)) / 0.15),
                            ),
                        )
                    ]
                stone = ((raw.min(2) > 115) & (raw.max(2) - raw.min(2) < 22)).astype(
                    "u1"
                )
                n, ids, stats, cs = cv2.connectedComponentsWithStats(stone)
                found = [
                    (area, i)
                    for i, (l, t, w, h, area) in enumerate(stats)
                    if i and w > 20 and area > 230
                ]
                if found and self.mem.get("aimgrave", 0) < 8:
                    i = max(found)[1]
                    du, dv = cs[i] * 3 - [1040, 513]
                    self.mem["aimgrave"] = self.mem.get("aimgrave", 0) + 1
                    return [
                        action(
                            "center landmark",
                            mouse=(
                                round(0.83 * math.degrees(math.atan2(du, 490)) / 0.15),
                                round(0.7 * math.degrees(math.atan2(dv, 490)) / 0.15),
                            ),
                        )
                    ]
                if self.mem.get("search", 0) < 11:
                    self.mem["search"] = self.mem.get("search", 0) + 1
                    return [
                        action(
                            "inspect surroundings",
                            mouse=(v, 115 if self.mem["search"] == 1 else 0),
                        )
                        for v in (192, 228)
                    ]
        if self.mem.get("rescue"):
            self.goal = "Recover island"
            if not self.mem.get("down"):
                self.mem["down"] = True
                return [action("look below", mouse=(0, 620))]
            v = island(x)
            if v:
                k = direction(v)
                if k:
                    self.mem["steer"] = self.mem.get("steer", 0) + 1
                    if self.mem["steer"] > 12:
                        return []
                    return [
                        action(
                            "air steer",
                            k,
                            ms=850 if max(abs(v[0]), abs(v[1])) > 0.52 else 285,
                        )
                    ]
                return []
            if not ground(x):
                return []
            self.mem["rescue"] = False
            self.mem["down"] = False
            self.mem["steer"] = 0
        target = self.label(x)
        if self.mem.get("order") != wanted:
            self.mem.update(order=wanted, build_done=False, craft_attempt=False)
        # No progress for a while: revisit the visible task frontier; retain past attempts.
        since = self.mem["step"] - self.mem.get("last_gain", 0)
        if since and since % 32 == 0:
            self.mem["goals"] = self.mem["goals"][1:]
            self.mem["craft_attempt"] = False
            if self.mem["step"] - self.mem.get("read_at", -90) > 22:
                self.mem["read_at"] = -100
                return [action("quest guidance", [190])]

        opts = []
        terrain = x[90:1180:9, 140:2050:9].astype("i2")
        grass = (terrain[:, :, 1] > terrain[:, :, 2] + 18) & (
            terrain[:, :, 1] > terrain[:, :, 0]
        )
        if not target and grass.mean() < 0.018 and not ground(x):
            self.goal = "Recover sight of terrain"
            self.sweep += 1
            # Search in azimuth at alternating pitch bands; never walk when ground is lost.
            elevation = (
                (-285 if self.sweep % 7 == 1 else 0)
                if self.sweep <= 7
                else (360 if self.sweep % 7 == 1 else 0)
            )
            if self.sweep > 6:
                self.mem.update(rescue=True, down=False)
                atomic_json(self.path, self.mem)
                return []
            return [
                action("sweep", mouse=(yaw, elevation), utility=0.85)
                for yaw in (325, 395, 460)
            ]
        self.sweep = 0
        if not target and grass.mean() > 0.025 and not ground(x):
            rows, cols = np.where(grass)
            dx = round(float(cols.mean() * 9 + 140 - 1280) * 0.29)
            dy = round(float(rows.mean() * 9 + 90 - 693) * 0.32)
            if abs(dx) + abs(dy) > 25:
                opts.append(action("face terrain", mouse=(dx, dy), utility=1.75))
        drop = detect_drop(x)
        if "craft" in wanted or "craft" in self.mem["goals"]:
            from mc_loop import pebble

            pp = pebble(x)
            self.mem["can_compress"] = False
            if (
                pp
                and (count(x, round((pp[0] - 1120) / 40)) or 0) >= 4
                and not self.mem.get("craft_attempt")
            ):

                slot = round((pp[0] - 1120) / 40)
                self.mem["can_compress"] = True
                if slot != j:
                    return [action("select material", [49 + slot])]
        if (
            ground(x)
            and safe_footing(x)
            and self.lastdrop
            and drop
            and math.dist(drop, self.lastdrop) < 95
            and grassy_path(x)
        ):
            self.goal = "Retrieve visible drop"
            if abs(drop[0] - 1280) < 140:
                opts.append(
                    action(
                        "retrieve",
                        [160, 87],
                        ms=min(450, max(100, int(cfg.get("pickup_step_ms", 270)))),
                        utility=1.35,
                    )
                )
            else:
                opts.append(
                    action(
                        "align drop",
                        mouse=(int(np.sign(drop[0] - 1280) * 65), 0),
                        utility=1.1,
                    )
                )
        self.lastdrop = drop
        if not opts:
            self.goal = "Explore island"
        prefs = wanted + self.mem["goals"]
        if (
            re.search(r"\blog\b|leaves|grass block|dirt", target)
            and not "block of" in target
        ):
            if "log" in target or "leaves" in target:
                self.goal = "Gather " + ("wood" if "log" in target else "foliage")
                hold = 3450 if "log" in target else 510
                keys = [187, 1] if cfg.get("ultimine", True) else [1]
                opts.append(
                    action(
                        "gather",
                        keys,
                        ms=hold,
                        utility=(1.7 if "log" in target else 0.46)
                        + 0.25 * ("harvest" in prefs),
                    )
                )
            elif ground(x):
                plant = has_sapling(x)
                if plant and "plant" not in self.last_names:
                    self.goal = "Plant sapling"
                    slot = round((plant[0] - 1120) / 40)
                    opts.append(
                        action("plant", [2], utility=1.5)
                        if j == slot
                        else action("select seedling", [49 + slot], utility=1.45)
                    )
                if (
                    "build" in wanted
                    and "build" not in self.last_names
                    and not self.mem.get("build_done")
                ):
                    cob = locate(
                        x,
                        reference("0732cb2e0402-14-screen")[1351:1368, 1348:1371],
                        (1096, 1344, 1464, 1386),
                        0.92,
                    )
                    if cob:
                        self.goal = "Place building block"
                        slot = round((cob[0] - 1120) / 40)
                        opts.append(
                            action("build", [2], utility=2.0)
                            if j == slot
                            else action("select block", [49 + slot], utility=2.0)
                        )

        if "sapling" in target and self.last_names.count("tend") < 3:
            self.goal = "Tend seedling"
            opts.append(action("tend", [160], ms=210, utility=0.7))
        if (
            "craft" in prefs
            and not self.mem.get("craft_attempt")
            and self.mem.get("can_compress")
        ):
            opts.append(action("inventory", [9], utility=2.3))
        if (
            ground(x)
            and grassy_path(x)
            and not self.mem.get("edge")
            and safe_footing(x)
            and "advance" not in self.last_names
        ):
            opts.append(action("advance", [160, 87], ms=270, utility=0.24))
        wood = wood_center(x)
        if wood and "log" not in target:
            opts.append(
                action(
                    "aim",
                    mouse=tuple(
                        int(
                            np.clip(
                                0.43 * np.degrees(np.arctan2(v, 490)) / 0.15, -125, 125
                            )
                        )
                        for v in wood
                    ),
                    utility=0.54,
                )
            )
        if self.last_names.count("aim") >= 2:
            opts = [o for o in opts if o["name"] != "aim"]
        if (
            ground(x)
            and grassy_path(x)
            and "craft" in prefs
            and "grass" in target
            and not self.mem.get("can_compress")
        ):
            available = [idx for idx, b in enumerate(slots(x)) if b < 21]
            if available:
                self.goal = "Gather materials"
                opts.append(
                    action("use on ground", [160, 2], ms=920, utility=0.85)
                    if j in available
                    else action("empty hand", [49 + available[-1]], utility=0.85)
                )
        if "grass" not in target and not target and not ground(x):
            opts.append(action("find ground", mouse=(0, 135), utility=0.93))
        if not target and ground(x):
            opts.append(action("align ground", mouse=(0, 52), utility=0.52))
        if self.last_names.count("actor-look") >= 2:
            opts.append(action("scan", mouse=(140, 38), utility=0.65))
        if (
            "build" in wanted
            and not self.mem.get("build_done")
            and self.mem.get("values", {}).get("Place building block|build", 0) < 0
            and "back off" not in self.last_names
        ):
            opts.append(action("back off", mouse=(45, -138), utility=2.6))
        for v in [(112, 0), (-95, 0), (0, 90), (64, 48), (0, -80)]:
            opts.append(
                action(
                    "look",
                    mouse=v,
                    utility=(0.26 if v[1] > 0 and not grassy_path(x) else 0.08),
                )
            )
        return opts

    def recover(self, why):
        # emit() has unwound its finally block. No inputs are held while waiting.
        self.interruptions += 1
        log(
            dict(
                run=self.run,
                event="suspended",
                reason=why,
                interrupted=self.inflight,
                seq=self.seq,
            )
        )
        self.hist.clear()
        self.previous.fill(0)
        self.last.clear()
        self.lastdrop = None
        self.mem = data(self.path, self.mem)
        if self.inflight:
            self.mem.setdefault("cooldown", {})[self.inflight] = self.mem["step"] + 2
        self.inflight = None
        clear = 0
        last = None
        retry_at = time.monotonic() + 1.5
        while clear < 3:
            self.guard()
            try:
                view = self.frame()
            except RuntimeError as exc:
                if str(exc) != "Enrolled viewport lost":
                    raise
                clear = 0
                if time.monotonic() >= retry_at:
                    self.guard()
                    if clear_capture_overlay(self.h):
                        log(dict(run=self.run, event="minimized blocking Outplayed"))
                    retry_at = time.monotonic() + 30
                self.status("waiting for unobstructed viewport")
                time.sleep(0.35)
                continue
            state = (hud(view), bool(pinned(view)), bool(inventory(view)))
            clear = clear + 1 if state == last else 1
            last = state
            time.sleep(0.14)
        self.guard()
        log(dict(run=self.run, event="resumed", seq=self.seq))
        self.status("replanning")

    def runloop(self, limit):
        self.last_names = collections.deque(maxlen=6)
        while limit <= 0 or self.seq < limit:
            try:
                self.decisions(limit)
                return
            except RuntimeError as exc:
                if str(exc) not in (
                    "Enrolled viewport lost",
                    "Covered control",
                    "Control covered",
                ):
                    raise
                self.recover(str(exc))

    def decisions(self, limit):
        while limit <= 0 or self.seq < limit:
            self.guard()
            if time.monotonic() > self.nextroom:
                if (
                    not disk()
                    or not 0 < gpu() <= 9817
                    or psutil.virtual_memory().available < 4096 * 2**20
                    or psutil.cpu_percent(0.1) > 92
                ):
                    self.status("resource pause")
                    time.sleep(1)
                    continue
                self.nextroom = time.monotonic() + 8
            if not self.paired and time.monotonic() > self.nexttrain:
                self.nexttrain = time.monotonic() + 100
                if not (R / "TRAIN_STOP").exists():
                    with (R / "rehearse.log").open("ab") as out:
                        subprocess.Popen(
                            [sys.executable, "-B", "mc_rehearse.py", "--once"],
                            cwd=ROOT,
                            creationflags=0x08000000,
                            stdout=out,
                            stderr=out,
                        )
            if not self.paired and time.monotonic() > self.watchdog:
                self.watchdog = time.monotonic() + 15
                pending = data(R / "champion.json", {})
                if pending.get("sha") != self.c["sha"]:
                    try:
                        new, c = champion()
                        self.net, self.c = new, c
                        self.hist.clear()
                    except Exception:
                        log(dict(event="invalid promotion ignored"))
            start_step = time.monotonic()
            x = self.frame()
            opts = self.options(x)
            if not opts:
                self.status("waiting for recognized view")
                time.sleep(0.1 if self.mem.get("rescue") else 1)
                continue
            blocked = self.mem.setdefault("cooldown", {})
            unblocked = [
                o for o in opts if self.mem["step"] >= blocked.get(o["name"], 0)
            ]
            if not unblocked and hud(x) and not self.mem.get("rescue"):
                unblocked = [action("change viewpoint", mouse=(85, 24))]
            a = self.choose(x, unblocked or opts)
            self.inflight = a["name"]
            self.last_names.append(a["name"])
            self.status("playing", action=a["name"])
            try:
                y, z, clip = self.emit(a, x)
                if not a["keys"] and any(a["mouse"]):
                    a["ms"] = int(round((clip["edges"][1]-clip["edges"][0])/1e6))
            except RuntimeError as exc:
                self.guard()
                if str(exc) not in (
                    "Control changed",
                    "Dispatch observation changed",
                    "Unexpected menu dismissal",
                ):
                    raise
                self.hist.clear()
                self.stuck += 1
                self.status("rechecking screen")
                time.sleep(0.3)
                continue
            self.seq += 1
            self.decision_times.append(time.monotonic())
            self.mem["step"] += 1
            if a["name"] in ("plant", "build", "gather", "retrieve", "compress"):
                time.sleep(0.15)
                y = z
                z = self.frame()

            outcome = verify(x, y, z, a) if hud(x) else ""
            if (
                a["name"] == "tend"
                and hud(z)
                and "sapling" in self.label(x)
                and re.search(r"log|leaves", self.label(z))
            ):
                outcome = "seedling grew"
            stalled = (
                (
                    delta(x, z) < 1.4
                    or self.last_names.count(a["name"]) >= 4
                    and self.gains == 0
                )
                and not outcome
                and a["name"] not in ("select seedling", "select block")
            )
            if a["name"] == "tend" and not outcome:
                stalled = self.last_names.count("tend") >= 3
            if stalled:
                attempts = self.mem.setdefault("attempts", {})
                attempts[a["name"]] = attempts.get(a["name"], 0) + 1
                blocked[a["name"]] = self.mem["step"] + min(18, 2 + attempts[a["name"]])
            self.stuck += int(stalled)
            self.mem["stalls"] += int(stalled)
            self.idle = self.idle + 1 if stalled else 0
            if self.idle >= 3:
                self.last.clear()
                self.mem["goals"] = self.mem["goals"][1:]
                self.idle = 0
            reward = (
                1.0
                if outcome.startswith(("new occupied slot", "slot ", "placed "))
                else 0.2 if outcome else -0.2 if stalled else 0.0
            )
            if a["name"] == "plant" and not outcome and hud(y) and hud(z):
                if (
                    has_sapling(x)
                    and not has_sapling(y)
                    and not has_sapling(z)
                    and "sapling" in self.label(y)
                    and "sapling" in self.label(z)
                ):
                    outcome = "placed plant"
                    reward = 1.0
            if a["name"] == "inventory" and hud(x) and inventory(y):
                self.mem["inventory_before"] = [count(x, k) for k in range(9)]
                if self.mem.get("can_compress"):
                    save_view(self.run + "-materials-" + str(self.seq), x)
            if a["name"] == "compress" and inventory(z):
                self.mem["pending_craft"] = self.mem.pop("inventory_before", None)
            if (
                a["name"] == "inventory"
                and inventory(x)
                and hud(y)
                and hud(z)
                and self.mem.get("pending_craft")
            ):
                previous = self.mem.pop("pending_craft")
                change = [
                    (k, count(z, k) - v)
                    for k, v in enumerate(previous)
                    if v and count(y, k) == count(z, k) and count(z, k)
                ]
                if any(d > 0 for k, d in change):
                    self.goal = "Verify compression"
                    outcome = "inventory stack increased"
                    reward = 1.0
                    self.mem["can_compress"] = False
                    self.mem["goals"] = [v for v in self.mem["goals"] if v != "craft"]
                    self.mem["review"] = True
                else:
                    self.mem.setdefault("attempts", {})
                    self.mem["attempts"]["compress"] = (
                        self.mem["attempts"].get("compress", 0) + 1
                    )
                    blocked["compress"] = self.mem["step"] + 32
            if outcome.startswith("placed "):
                item = "sapling" if a["name"] == "plant" else "cobblestone"
                if item not in self.label(z):
                    outcome = ""
                    reward = 0.0
            k = self.goal + "|" + a["name"]
            values = self.mem["values"]
            values[k] = max(
                -1.8, min(0.65, 0.86 * values.get(k, 0) + reward - 0.25 * stalled)
            )
            self.gains = int(bool(outcome))
            if outcome.startswith("slot "):
                self.mem["review"] = True
            if outcome == "placed build":
                self.mem["build_done"] = True
            if outcome:
                if reward >= 1:
                    self.mem["history"].append(
                        dict(
                            proof=self.run + "-" + str(self.seq),
                            goal=self.goal,
                            outcome=outcome,
                        )
                    )
                save_view(self.run + "-" + str(self.seq) + "-before", x)
                self.mem["events"] += 1
                if reward >= 1:
                    self.mem["wins"] += 1
                    self.mem["last_gain"] = self.mem["step"]
                save_view(self.run + "-" + str(self.seq), z)
            path = BUF / (self.run + "-" + str(self.seq) + ".npz")
            with path.with_suffix(".tmp").open("wb") as f:
                np.savez_compressed(
                    f,
                    **clip,
                    mask=np.ones_like(clip["duration"]),
                    reward=reward,
                    outcome=outcome,
                    keys=VK,
                    version=self.c["sha"],
                    run=self.run
                )
            os.replace(path.with_suffix(".tmp"), path)
            log(
                dict(
                    step_ms=round(1000 * (time.monotonic() - start_step)),
                    trial=self.paired,
                    context=self.label(x) if self.paired else "",
                    run=self.run,
                    seq=self.seq,
                    goal=self.goal,
                    action=a,
                    feedback=outcome,
                    reward=reward,
                    stall=stalled,
                    latency=self.timings[-1],
                    version=self.c["sha"],
                )
            )
            atomic_json(self.path, self.mem)
            self.inflight = None
            if self.seq % 16 == 0:
                self.status("playing", action=a["name"])
                print(
                    self.seq,
                    self.goal,
                    a["name"],
                    self.mem["events"],
                    self.metrics,
                    flush=True,
                )
                files = sorted(BUF.glob("*.npz"), key=lambda p: p.stat().st_mtime)
                for old in files[:-12000]:
                    old.unlink(missing_ok=True)


def main():
    arg = argparse.ArgumentParser()
    arg.add_argument("--steps", type=int, default=0)
    arg.add_argument("--trial-window", type=int)
    arg.add_argument("--instruction")
    arg.add_argument("--pair", default="")
    arg.add_argument("--candidate")
    arg.add_argument("--rescue", action="store_true")
    opt = arg.parse_args()
    ctypes.windll.user32.SetProcessDPIAware()
    with (A / "controller.lock").open("a+b") as f, mss.mss() as cam:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        print("Focus ARLO Trial 2912 A and press F7. F8 stops. Ctrl+C also exits.")
        while True:
            check(True, STOP.exists() or pressed(119), other())
            h = foreground("Singleplayer")
            if h and (pressed(118) or h == opt.trial_window):
                break
            time.sleep(0.2)
        player = Player(h, cam, opt.steps)
        player.instruction = opt.instruction
        if opt.rescue:
            player.mem.update(rescue=True, down=False, steer=0)
        player.paired = opt.pair
        if opt.candidate:
            if not player.paired or opt.steps <= 0:
                raise ValueError("Use paired, finite trials")
            from mc_release import candidate

            player.net, player.c = candidate(opt.candidate)
        try:
            player.runloop(opt.steps)
        except RuntimeError as exc:
            print("Stopped:", exc, flush=True)
            if not (STOP.exists() or pressed(119) or foreground("Singleplayer") != h):
                raise
        finally:
            player.status("stopped")
            log(
                dict(
                    run=player.run,
                    steps=player.seq,
                    stalls=player.stuck,
                    elapsed=time.time() - player.start,
                    metrics=player.metrics,
                )
            )


if __name__ == "__main__":
    main()
