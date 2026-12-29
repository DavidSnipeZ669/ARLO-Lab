"""Local challenger queue. One writer. Rehearse archive, learn consequences from all valid actions.
Only reinforced successful actions update imitation. No automatic live substitution on loss alone.
"""

from mc_dynamics import *
from mc_world import evidence
from mc_player import data, champion, BUF


def clips(files):
    rows = []
    positive = []
    for p in files:
        try:
            with np.load(p, allow_pickle=False) as z:
                if tuple(z["keys"]) != VK or z["point"][0] >= 0:
                    continue
                x = z["rgb"]
                a = z["actions"]
                m = z["mask"]
                t = np.diff(z["ms"])
                d = z["duration"]
                if len(a) != len(x) - 1 or len(t) != len(a):
                    continue
                y = evidence(x, a)
                for i in range(0, len(a) - H, H):
                    j = i + H
                    if not ((t[i : j + 1] >= 40) & (t[i : j + 1] <= 230)).all():
                        continue
                    row = x[i : j + 1], a[i:j], m[i:j], t[i:j], d[i:j], y[i:j]
                    rows.append(row)
                    if z["reward"].item() >= 1 and a[i:j].any():
                        positive.append(row)
        except (OSError, ValueError, KeyError):
            continue
    return rows, positive


def snapshot(path):
    # Open one generation without blocking the archive writer's atomic rename.
    import win32file as wf, io, hashlib

    handle = wf.CreateFile(
        str(path), wf.GENERIC_READ, 7, None, wf.OPEN_EXISTING, 0, None
    )
    try:
        size = wf.GetFileSize(handle)
        if not 0 < size < 64 * 1024**2:
            raise ValueError("snapshot size")
        _, raw = wf.ReadFile(handle, size)
    finally:
        handle.Close()
    if len(raw) != size:
        raise ValueError("partial snapshot")
    net, meta = load(io.BytesIO(raw))
    return net, meta["steps"], hashlib.sha256(raw).hexdigest()


def split_runs(files):
    # Use complete recording IDs, even when the current run exceeds the replay window.
    ids = list(dict.fromkeys(p.stem.split("-")[0] for p in files))
    if len(ids) < 2:
        return files[-256:], []
    hold = ids[-1]
    if sum(p.stem.startswith(hold + "-") for p in files) > 160:
        hold = ids[-2]
    return (
        [p for p in files if not p.stem.startswith(hold + "-")][-256:],
        [p for p in files if p.stem.startswith(hold + "-")][-160:],
    )


def cycle():
    if not room():
        return
    files = sorted(BUF.glob("*.npz"), key=lambda f: f.stat().st_mtime_ns)
    prior = data(R / "learning.json", {})
    if (
        len(files) < 12
        or sum(f.stat().st_mtime_ns > prior.get("watermark", 0) for f in files) < 12
    ):
        return
    net, base = champion()
    seq = prior.get("seq", 0) + 1
    manifest = json.loads((ROOT / "nxr-sessions.json").read_bytes())
    rng = random.Random(457 + seq)
    train = [r for r in manifest if not r["eval"] and r["n"] > 20]
    hold = [r for r in manifest if r["eval"] and r["n"] > 20]
    sample = []
    test = []
    sessions = set()
    for r in rng.sample(train, min(26, len(train))):
        try:
            sample += read(r, seq)[:6]
        except OSError:
            pass
    rng.shuffle(hold)
    for r in hold:
        if r["session"] in sessions:
            continue
        try:
            rows = read(r, 132)
        except OSError:
            continue
        if not rows:
            continue
        sessions.add(r["session"])
        test += rows[:12]
        if len(sessions) >= 12:
            break
    if len(sessions) < 5 or not sample:
        return
    local, held = split_runs(files)
    actual, success = clips(local)
    validation, _ = clips(held)
    if not actual or not room() or len(list(R.glob("candidate-*.pt"))) >= 128:
        return
    actual = actual[-160:]
    before = score(net, test)
    source = base["sha"]
    start = base["steps"]
    if (R / "work.pt").exists():
        challenger, steps, sha = snapshot(R / "work.pt")
        if steps > start:
            # Do not inherit motor drift from an unscreened archive actor.
            challenger.actor.load_state_dict(net.actor.state_dict())
            net = challenger
            source = sha
            start = steps
    opt = torch.optim.AdamW(net.parameters(), lr=4e-5)
    for rows, imitate in ((actual, False), (sample, True), (success[-32:], True)):
        for i in range(0, len(rows), 16):
            fit(net, opt, rows[i : i + 16], imitate)
    name = f"candidate-{seq}-{time.time_ns()}.pt"
    save(
        R / name,
        net,
        opt,
        0,
        start
        + sum(
            (n + 15) // 16 for n in [len(actual), len(sample), min(len(success), 32)]
        ),
    )
    net, _ = load(R / name)
    after = score(net, test)
    local_test = {}
    if validation:
        local_test = dict(
            current=score(champion()[0], validation[:80]),
            candidate=score(net, validation[:80]),
        )
    ok = len(validation) >= 12 and all(
        np.mean(t["learned"][key]) < 0.99 * np.mean(b["learned"][key])
        for key in ("latent", "brier")
        for b, t in [(before, after), (local_test["current"], local_test["candidate"])]
    )
    report = dict(
        at=time.time(),
        seq=seq,
        base=base["sha"],
        source=source,
        source_step=start,
        live_holdout=len(validation),
        name=name,
        sha=digest(R / name),
        watermark=files[-1].stat().st_mtime_ns,
        windows=len(actual),
        reinforced=len(success),
        archive=len(sample),
        sessions=len(sessions),
        before=before,
        after=after,
        local=local_test,
        eligible_for_trial=bool(ok),
        promoted=False,
    )
    atomic_json(R / (name + ".json"), report)
    atomic_json(R / "learning.json", report)
    print(name, len(actual), len(success), len(sample), "eligible", ok, flush=True)


if __name__ == "__main__":
    with (R / "rehearsal.lock").open("a+b") as f:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        psutil.Process().nice(psutil.IDLE_PRIORITY_CLASS)
        while not (R / "TRAIN_STOP").exists():
            cycle()
            if "--once" in sys.argv:
                break
            time.sleep(90)
