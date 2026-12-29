"""Screen trial registration and guarded promotion. No in-place weight edits."""

from mc_player import *


def candidate(name):
    if not re.fullmatch(r"candidate-\d+-\d+\.pt", name):
        raise ValueError("invalid candidate")
    r = data(R / (name + ".json"), {})
    if (
        not r.get("eligible_for_trial")
        or r["base"] != data(R / "champion.json", {})["sha"]
    ):
        raise ValueError("not independently eligible")
    if digest(R / name) != r["sha"]:
        raise ValueError("candidate digest")
    return load(R / name)[0], dict(file=name, sha=r["sha"], metrics=r["after"])


def compare(base, new):
    # Match by objective and observed context, one trial per run per arm.
    import collections

    trials = collections.defaultdict(lambda: collections.defaultdict(dict))
    with (R / "results.jsonl").open() as f:
        for line in f:
            r = json.loads(line)
            if not r.get("trial") or r.get("version") not in (base, new):
                continue
            if r["goal"] in ("Explore island", "Observe", "Read quest guidance"):
                continue
            k = r["trial"], r["goal"], r["context"]
            outcome = r["feedback"]
            if outcome.startswith("placed "):
                from mc_counts import count

                b = read_proof(r["run"] + "-" + str(r["seq"]) + "-before")
                a = read_proof(r["run"] + "-" + str(r["seq"]))
                if verify(b, a, a, r["action"]) != outcome:
                    raise ValueError("unverified result")
                credit = 1
            else:
                credit = 0
            scores = trials[k][r["version"]].setdefault(r["run"], [])
            scores.append(credit - 0.2 * r["stall"])
    matched = []
    for arms in trials.values():
        if all(len(arms[k]) >= 3 for k in (base, new)):
            matched.append(
                [np.mean([np.mean(a) for a in arms[k].values()]) for k in (base, new)]
            )
    return len(matched) >= 2 and all(b > a for a, b in matched)


def release(mode):
    with (R / "release.lock").open("a+b") as f:
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        old = data(R / "champion.json", {})
        if mode == "rollback":
            c = data(R / "previous.json", {})
            if not c or digest(R / c["file"]) != c["sha"]:
                raise ValueError("missing validated backup")
            load(R / c["file"])
        else:
            _, c = candidate(mode)
            if not compare(old["sha"], c["sha"]):
                raise ValueError("missing matched gameplay improvement")
        atomic_json(R / "previous.json", old)
        atomic_json(R / "champion.json", c)


if __name__ == "__main__":
    release(sys.argv[1])
