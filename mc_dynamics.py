"""CPU-only open-loop dynamics. All future observations are training targets only."""

from mc_actor import (
    ACT_KEYS as VK,
    K,
    D,
    Actor,
    DT,
    signature,
    atomic_json,
    atomic_torch,
    torch,
    nn,
    F,
    np,
    ROOT,
    pixels,
    psutil,
)
from mc_world import restore, evidence, KEYS, digest, disk
from pathlib import Path
import json, time, random, msvcrt, sys, os
from autoplay.measure import grab as gpu

R = ROOT / "player2"
H = 4


def room():
    try:
        return (
            disk()
            and psutil.virtual_memory().available > 8 * 2**30
            and psutil.cpu_percent(0.3) < 75
            and 0 < gpu() <= 9817
        )
    except Exception:
        return False


def read(r, seed):
    path = Path(r["path"])
    if signature(path) != r["stat"] or r["n"] < H + 2:
        return []
    n = min(98, r["n"])
    start = random.Random(seed).randrange(r["n"] - n + 1)
    with path.open("rb") as f:
        f.seek(r["offset"] + DT.itemsize * start)
        z = np.fromfile(f, DT, n)
    if len(z) != n:
        return []
    dt = np.diff(z["ms"].astype("i8"))
    v = r["keys"]
    bits = z["mask"][1:]
    present = np.array([k in v for k in VK], "f")
    a = np.column_stack(
        [
            *((bits >> v.index(k)) & 1 if k in v else np.zeros_like(bits) for k in VK),
            z["mouse"][1:],
        ]
    ).astype("f")
    x = pixels(z["rgb"])
    y = evidence(x, a)
    # Key down durations cannot be recovered from NXR tap-or-held bits.
    rows = []
    for j in range(0, n - H - 1, H):
        if np.all((dt[j : j + H + 1] >= 40) & (dt[j : j + H + 1] <= 230)):
            rows.append(
                (
                    x[j : j + H + 1],
                    a[j : j + H],
                    np.tile(present, (H, 1)),
                    dt[j : j + H],
                    np.full((H, K), -1, "f"),
                    y[j : j + H],
                )
            )
    return rows


def batch(rows):
    x, a, m, t, d, y = [
        torch.as_tensor(np.stack(v), dtype=torch.float32) for v in zip(*rows)
    ]
    a[..., K:] = (a[..., K:] / torch.tensor([35, 35, 120])).tanh()
    return x.permute(0, 1, 4, 2, 3) / 255, a, m, t, d, y


class Dynamics(nn.Module):
    def __init__(self):
        super().__init__()
        old, _ = restore(ROOT / "mc_shadow.pt")
        self.encoder = old.cnn.requires_grad_(False)
        self.gru = old.gru
        self.head = old.head
        self.extra = nn.Linear(3 * K + 4, len(KEYS) + 3, bias=False)
        nn.init.zeros_(self.extra.weight)
        self.predict = nn.Sequential(nn.Linear(192, 128), nn.SiLU(), nn.Linear(128, 96))
        nn.init.zeros_(self.predict[-1].weight)
        nn.init.zeros_(self.predict[-1].bias)
        self.actor = Actor(old.cnn)
        seed = torch.load(R / "seed.pt", weights_only=True)
        assert tuple(seed["keys"]) == VK
        self.actor.load_state_dict(seed["weights"])
        self.register_buffer(
            "prior", (seed["state"]["ones"] + 1) / (seed["state"]["known"] + 2)
        )
        self.register_buffer("known", seed["state"]["known"] > 0)

    def forward(self, z, a, m, t, d):
        h = None
        zs = []
        ys = []
        act = torch.cat([a[..., : len(KEYS)], a[..., K:]], -1) + self.extra(
            torch.cat(
                [
                    a[..., len(KEYS) : K],
                    m,
                    d.clamp_min(0),
                    (d >= 0).float(),
                    t[..., None] / 150,
                ],
                -1,
            )
        )
        for u in act.unbind(1):
            out, h = self.gru(torch.cat([z, u], 1)[:, None], h)
            z = z + self.predict(out[:, 0])
            zs.append(z)
            ys.append(self.head(torch.cat([out[:, 0], u], 1)))
        return torch.stack(zs, 1), torch.stack(ys, 1)


def encode(net, x):
    return net.encoder(x.flatten(0, 1)).reshape(len(x), -1, 96)


def fit(net, opt, rows, imitate=True):
    x, a, m, t, d, y = batch(rows)
    z = encode(net, x)
    pred, events = net(z[:, 0], a, m, t, d)
    mask = torch.ones_like(y)
    mask[:, :, 1] = m[:, :, :4].amin(2)
    loss = (
        F.smooth_l1_loss(pred, z[:, 1:])
        + ((events.sigmoid() - y).square() * mask).mean()
    )
    if imitate:
        prev = torch.zeros_like(a)
        prev[:, 1:] = a[:, :-1]
        keys, mouse = net.actor(x[:, :-1], prev)
        weights = ((1 - net.prior) / net.prior).sqrt().clamp(1, 5)
        loss = (
            loss
            + 0.15
            * (
                F.binary_cross_entropy_with_logits(
                    keys, a[:, :, :K], pos_weight=weights, reduction="none"
                )
                * m
            ).sum()
            / m.sum().clamp_min(1)
            + 0.2 * F.smooth_l1_loss(mouse, a[:, :, K:])
        )
    if not torch.isfinite(loss):
        raise ValueError("diverged")
    opt.zero_grad()
    loss.backward()
    nn.utils.clip_grad_norm_(net.parameters(), 1)
    opt.step()


@torch.no_grad()
def score(net, rows):
    x, a, m, t, d, y = batch(rows)
    z = encode(net, x)
    # Shuffle within identical header masks so missing actions remain unknown.
    idx = torch.arange(len(x))
    for group in m[:, 0].unique(dim=0):
        ids = torch.where((m[:, 0] == group).all(1))[0]
        idx[ids] = ids.roll(1)

    def metrics(p, q):
        return dict(
            latent=(p - z[:, 1:]).square().mean((0, 2)).tolist(),
            brier=(q - y).square().mean((0, 2)).tolist(),
        )

    p, q = net(z[:, 0], a, m, t, d)
    u, v = net(z[:, 0], a[idx], m, t, d[idx])
    base = torch.zeros_like(y)
    base[:, :, 1] = a[:, :, :4].amax(2)
    return dict(
        n=len(x),
        learned=metrics(p, q.sigmoid()),
        shuffled=metrics(u, v.sigmoid()),
        static=metrics(z[:, :1], base),
    )


def load(path):
    data = torch.load(path, map_location="cpu", weights_only=True)
    if tuple(data["keys"]) != VK:
        raise ValueError("codec")
    net = Dynamics()
    net.load_state_dict(data["model"])
    if not all(torch.isfinite(p).all() for p in net.parameters()):
        raise ValueError("nonfinite")
    return net.eval(), data


def save(path, net, opt, cursor, steps):
    atomic_torch(
        path,
        dict(
            model=net.state_dict(),
            optimizer=opt.state_dict(),
            keys=VK,
            cursor=cursor,
            steps=steps,
        ),
    )


def train(rounds):
    torch.manual_seed(71)
    manifest = ROOT / "nxr-sessions.json"
    import hashlib

    if (
        hashlib.sha256(
            manifest.read_bytes() + digest(ROOT / "mc_tiny.pt").encode()
        ).hexdigest()
        != json.loads((ROOT / "nxr-results.json").read_text())["manifest"]
    ):
        raise ValueError("manifest drift")
    entries = json.loads(manifest.read_bytes())
    train = [r for r in entries if not r["eval"] and r["n"] >= 6]
    random.Random(289).shuffle(train)
    held = []
    sessions = set()
    for r in entries:
        if r["eval"] and r["session"] not in sessions and r["n"] > 30:
            try:
                rows = read(r, 90)
            except OSError:
                continue
            if rows:
                held += rows[:12]
                sessions.add(r["session"])
            if len(sessions) >= 12:
                break
    if len(sessions) < 5:
        raise RuntimeError("insufficient evaluation sessions")
    file = R / "work.pt"
    net, state = load(file) if file.exists() else (Dynamics(), dict(cursor=0, steps=0))
    opt = torch.optim.AdamW(net.parameters(), lr=0.0003)
    if "optimizer" in state:
        opt.load_state_dict(state["optimizer"])
    i, n = state["cursor"], state["steps"]
    for _ in range(rounds):
        if (R / "TRAIN_STOP").exists():
            break
        if not room():
            if rounds < 1000:
                break
            time.sleep(15)
            continue
        rows = []
        for j in range(24):
            try:
                rows.extend(read(train[i % len(train)], i + 49))
            except OSError:
                pass
            i += 1
        for j in range(0, len(rows), 24):
            fit(net, opt, rows[j : j + 24])
            n += 1
        save(file, net, opt, i, n)
        if not (R / "champion.json").exists() and n >= 60:
            seed = R / "initial.pt"
            save(seed, net, opt, i, n)
            check, _ = load(seed)
            assert score(check, held) == score(net, held)
            atomic_json(
                R / "champion.json",
                dict(
                    file=seed.name,
                    sha=digest(seed),
                    metrics=score(check, held),
                    steps=n,
                ),
            )
        report = dict(
            cursor=i, steps=n, sessions=len(sessions), metrics=score(net, held)
        )
        atomic_json(R / "validation.json", report)
    print(i, n)


if __name__ == "__main__":
    with (R / "dynamics.lock").open("a+b") as f:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        train(int(sys.argv[1]) if len(sys.argv) > 1 else 10000000)
