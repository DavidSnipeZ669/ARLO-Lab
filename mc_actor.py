"""ARLO motor imitation lab. Screen/action recordings only; no game input or live promotion.

Run --smoke before --train. Uses the existing read-only NXR manifest and an immutable
world-model encoder. Development-validation metrics do NOT establish gameplay ability.
"""
import argparse
import copy
import hashlib
import json
import math
import os
import random
import signal
import time
from pathlib import Path

from mc_world import ROOT, KEYS, T, torch, np, psutil, PROC, disk, pixels
from mc_stream import DT, signature
from torch import nn
import torch.nn.functional as F

# Extra keys not represented in the existing world model. Missing header entries
# are masked, not treated as demonstrations of a released key.
ACT_KEYS = tuple(dict.fromkeys((*KEYS, 9, 75, 187)))
K = len(ACT_KEYS)
D = K + 3
WORK = ROOT / 'mc_actor_work.pt'
BEST = ROOT / 'mc_actor_offline_best.pt'
REPORT = ROOT / 'mc_actor_results.json'
FILES_PER_ROUND = 96


def actor_rows(entry, seed, cap=96):
    """Eight consecutive observed frames/next actions; never read game state."""
    path = Path(entry['path'])
    if signature(path) != entry['stat']:
        return []
    n = int(entry['n'])
    count = min(cap, ((n - 1) // T) * T)
    if count < T:
        return []
    start = random.Random(seed).randrange(n - count)
    with path.open('rb') as fp:
        fp.seek(entry['offset'] + start * DT.itemsize)
        z = np.fromfile(fp, dtype=DT, count=count + 1)
    if len(z) != count + 1:
        return []
    keys = entry['keys']
    m = z['mask'][1:]
    present = np.array([key in keys for key in ACT_KEYS], dtype=np.float32)
    bits = [(m >> keys.index(key)) & 1 if key in keys else np.zeros_like(m)
            for key in ACT_KEYS]
    a = np.column_stack([*bits, z['mouse'][1:]]).astype('f')
    a[:, K:] = np.tanh(a[:, K:] / np.array([35, 35, 120], dtype='f'))
    f = pixels(z['rgb'])
    dt = np.diff(z['ms'].astype('i8'))
    rows = []
    for i in range(0, count, T):
        if not ((dt[i:i+T] >= 40) & (dt[i:i+T] <= 230)).all():
            continue
        mask = np.broadcast_to(present, (T, K)).copy()
        rows.append((f[i:i+T], a[i:i+T], mask))
    return rows


def batch(rows):
    x, a, mask = map(np.stack, zip(*rows))
    return (torch.from_numpy(x).permute(0, 1, 4, 2, 3).float() / 255,
            torch.from_numpy(a), torch.from_numpy(mask))


class Actor(nn.Module):
    def __init__(self, encoder):
        super().__init__()
        self.encoder = copy.deepcopy(encoder).requires_grad_(False)
        self.gru = nn.GRU(96 + D, 96, batch_first=True)
        self.head = nn.Linear(96, D)

    def forward(self, x, previous):
        b, t = x.shape[:2]
        with torch.no_grad():
            z = self.encoder(x.flatten(0, 1)).reshape(b, t, 96)
        h, _ = self.gru(torch.cat((z, previous), -1))
        out = self.head(h)
        return out[..., :K], out[..., K:].tanh()


def previous_actions(a):
    # Strictly causal: current action is a label, never an actor input.
    previous = torch.zeros_like(a)
    previous[:, 1:] = a[:, :-1]
    return previous


def fit(model, opt, rows, state):
    if not rows:
        return
    for i in range(0, len(rows), 8):
        x, a, m = batch(rows[i:i+8])
        kb, mouse = model(x, previous_actions(a))
        key_loss = (F.binary_cross_entropy_with_logits(kb, a[..., :K],
                                                       reduction='none') * m).sum() / m.sum().clamp_min(1)
        mouse_loss = F.smooth_l1_loss(mouse, a[..., K:])
        opt.zero_grad(set_to_none=True)
        loss = key_loss + mouse_loss
        if not torch.isfinite(loss):
            raise RuntimeError('Non-finite actor training loss')
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 1.)
        opt.step()
        state['ones'] += (a[..., :K] * m).sum((0, 1))
        state['known'] += m.sum((0, 1))
        state['updates'] += 1
        state['transitions'] += a.shape[0] * a.shape[1]
        state['loss'] = float(loss)


@torch.inference_mode()
def evaluate(model, rows, state, sessions):
    model.eval()
    prior = state['ones'] / state['known'].clamp_min(1)
    s = dict(key=0., prior=0., mouse=0., zero_mouse=0., mouse_active=0.,
             zero_mouse_active=0., known=0., mouse_n=0, active_n=0,
             tp=0, fp=0, fn=0)
    for i in range(0, len(rows), 8):
        x, a, m = batch(rows[i:i+8])
        kb, mouse = model(x, previous_actions(a))
        p = kb.sigmoid()
        y = a[..., :K]
        s['key'] += float(((p-y).square()*m).sum())
        s['prior'] += float(((prior-y).square()*m).sum())
        s['known'] += float(m.sum())
        pred = p >= .5
        valid = m > 0
        s['tp'] += int((pred & (y > .5) & valid).sum())
        s['fp'] += int((pred & (y <= .5) & valid).sum())
        s['fn'] += int((~pred & (y > .5) & valid).sum())
        target = a[..., K:]
        active = target.abs() > .02
        err = (mouse-target).abs()
        s['mouse'] += float(err.sum())
        s['zero_mouse'] += float(target.abs().sum())
        s['mouse_n'] += target.numel()
        s['mouse_active'] += float(err[active].sum())
        s['zero_mouse_active'] += float(target[active].abs().sum())
        s['active_n'] += int(active.sum())
    model.train()
    return dict(
        transitions=len(rows)*T, sessions=sessions,
        key_brier=s['key']/max(1,s['known']),
        constant_prior_brier=s['prior']/max(1,s['known']),
        active_key_f1=2*s['tp']/max(1,2*s['tp']+s['fp']+s['fn']),
        mouse_mae=s['mouse']/max(1,s['mouse_n']),
        zero_mouse_mae=s['zero_mouse']/max(1,s['mouse_n']),
        active_mouse_mae=s['mouse_active']/max(1,s['active_n']),
        active_zero_mouse_mae=s['zero_mouse_active']/max(1,s['active_n']),
        active_mouse_values=s['active_n'],
        ultimine_labelled=int(state['known'][ACT_KEYS.index(187)]),
        ultimine_pressed=int(state['ones'][ACT_KEYS.index(187)]),
    )


def atomic_torch(path, payload):
    tmp = path.with_suffix('.saving')
    with tmp.open('wb') as f:
        torch.save(payload, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_json(path, data):
    tmp = path.with_suffix('.writing')
    with tmp.open('w', encoding='utf8') as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def checkpoint(model, opt, state):
    atomic_torch(WORK, dict(weights=model.state_dict(), optimizer=opt.state_dict(),
                           state=state, keys=ACT_KEYS))


def eligible(entries):
    return [r for r in entries if int(r['n']) >= T+1]


def holdout_rows(entries, limit):
    # Prefer varied sessions. Remaining files are supplemental, not independent.
    rng = random.Random(1902)
    pool = entries.copy()
    rng.shuffle(pool)
    first, rest, seen = [], [], set()
    for r in pool:
        session = r['session']
        (rest if session in seen else first).append(r)
        seen.add(session)
    rows, sessions, used = [], set(), 0
    for r in first + rest:
        try:
            sample = actor_rows(r, 2114, 64)
        except OSError:
            continue
        if sample:
            rows.extend(sample)
            sessions.add(r['session'])
            used += 1
            if used >= limit:
                break
    return rows, len(sessions)


def wait_for_room(stop):
    last = 0.
    while not stop:
        if not disk():
            print('Disk reserve reached; stopping without touching archive.', flush=True)
            return False
        if psutil.virtual_memory().available >= 8*2**30 and psutil.cpu_percent(.25) < 75:
            return True
        if time.monotonic()-last >= 60:
            print('Actor trainer waiting for CPU/RAM headroom', flush=True)
            last = time.monotonic()
        time.sleep(2.)
    return False


def quality(report):
    # Development screening only; this never changes the live controller pointer.
    if report['sessions'] < 3 or report['active_mouse_values'] < 20:
        return False
    vals = [v for v in report.values() if isinstance(v, (int, float))]
    if not all(math.isfinite(v) for v in vals):
        return False
    return (report['key_brier'] < .99*report['constant_prior_brier']
            and report['active_key_f1'] > 0
            and report['mouse_mae'] <= report['zero_mouse_mae']
            and report['active_mouse_mae'] < report['active_zero_mouse_mae'])


def run(smoke, rounds):
    from mc_promote import load_active
    raw = (ROOT/'nxr-sessions.json').read_bytes()
    fingerprint = hashlib.sha256(raw).hexdigest()
    entries = json.loads(raw)
    train = eligible([r for r in entries if not r['eval']])
    test = eligible([r for r in entries if r['eval']])
    del raw, entries
    if not train or not test:
        raise RuntimeError('Need separate training and held-out recordings.')
    if os.name == 'nt':
        PROC.nice(psutil.IDLE_PRIORITY_CLASS)
    torch.manual_seed(4631)
    world, meta = load_active()
    model = Actor(world.cnn)
    opt = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=.0007)
    state = dict(manifest=fingerprint, encoder_sha=meta['sha'], cursor=0, updates=0,
                 transitions=0, ones=torch.zeros(K), known=torch.zeros(K), loss=0.)
    if not smoke and WORK.exists():
        previous = torch.load(WORK, weights_only=True, map_location='cpu')
        if tuple(previous['keys']) != ACT_KEYS or previous['state']['manifest'] != fingerprint:
            raise RuntimeError('Actor checkpoint dataset differs; preserve both and reconcile.')
        model.load_state_dict(previous['weights'])
        opt.load_state_dict(previous['optimizer'])
        state = previous['state']
    held, held_sessions = holdout_rows(test, 3 if smoke else 24)
    if not held:
        raise RuntimeError('No valid held-out action windows.')
    print('Actor', 'SMOKE' if smoke else 'TRAIN', 'train files',len(train),
          'heldout files',len(test),'sample sessions',held_sessions,
          'cursor',state['cursor'],'updates',state['updates'],flush=True)
    stop = []
    prior_handler = signal.signal(signal.SIGINT, lambda *_: stop.append(True))
    start = state['cursor']
    target = 3 if smoke else None if rounds == 0 else rounds*FILES_PER_ROUND
    cached_epoch = None
    order = []
    best_score = float('inf')
    if not smoke and BEST.exists():
        best = torch.load(BEST,weights_only=True,map_location='cpu')
        if best.get('manifest') == fingerprint:
            best_score = float(best['selection_score'])
    valid_files = 0
    try:
        while not stop and (target is None or state['cursor']-start < target):
            if not smoke and not wait_for_room(stop):
                break
            epoch, j = divmod(state['cursor'], len(train))
            if cached_epoch != epoch:
                order = list(range(len(train)))
                random.Random(868+epoch).shuffle(order)
                cached_epoch = epoch
            r = train[order[j]]
            try:
                rows = actor_rows(r, 1827+state['cursor'], 64 if smoke else 96)
            except OSError as e:
                print('Skipped unreadable recording:', type(e).__name__, flush=True)
                rows = []
            fit(model,opt,rows,state)
            state['cursor'] += 1
            valid_files += bool(rows)
            completed = state['cursor']-start
            if not smoke and completed % 16 == 0:
                checkpoint(model,opt,state)
                print('Actor files',state['cursor'],'updates',state['updates'],
                      'transitions',state['transitions'],'loss',round(state['loss'],5),flush=True)
            if (not smoke and completed%FILES_PER_ROUND==0) or (smoke and completed == target):
                if smoke and not valid_files:
                    raise RuntimeError('No valid training windows in smoke sample.')
                report = evaluate(model,held,state,held_sessions)
                report.update(files=state['cursor'],updates=state['updates'],
                              training_transitions=state['transitions'],
                              encoder_sha=state['encoder_sha'],offline_screening_pass=quality(report))
                print(json.dumps(report),flush=True)
                if not smoke:
                    atomic_json(REPORT,report)
                    checkpoint(model,opt,state)
                    score=report['key_brier']+report['mouse_mae']
                    if report['offline_screening_pass'] and score < best_score:
                        atomic_torch(BEST,dict(weights=model.state_dict(),keys=ACT_KEYS,
                                               manifest=fingerprint,selection_score=score,metrics=report))
                        best_score=score
                        print('New offline best (not enabled for gameplay)',flush=True)
        if smoke:
            if stop or state['cursor']-start != target or not valid_files or not state['updates']:
                raise SystemExit('Actor smoke did not finish successfully.')
            import io
            model.eval()
            x,a,_=batch(held[:1])
            with torch.no_grad():
                probe=model(x,previous_actions(a))
                buf=io.BytesIO()
                torch.save(model.state_dict(),buf)
                buf.seek(0)
                copy_model=Actor(world.cnn).eval()
                copy_model.load_state_dict(torch.load(buf,weights_only=True,map_location='cpu'))
                restored=copy_model(x,previous_actions(a))
                if not all(torch.equal(v,w) for v,w in zip(probe,restored)):
                    raise RuntimeError('Actor checkpoint roundtrip changed predictions.')
            print('Actor checkpoint roundtrip passed',flush=True)
        elif state['cursor']>start:
            checkpoint(model,opt,state)
    finally:
        signal.signal(signal.SIGINT,prior_handler)
    print('Actor smoke passed (data/forward/backward/validation only)' if smoke else
          'Actor stopped; run same command to resume.',flush=True)


def main():
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--smoke',action='store_true')
    mode.add_argument('--train',action='store_true')
    parser.add_argument('--rounds',type=int,default=0)
    opt=parser.parse_args()
    if opt.rounds<0:
        parser.error('rounds must be nonnegative')
    if os.name=='nt':
        import msvcrt
        with (ROOT/'mc_actor.lock').open('a+b') as lock:
            if lock.tell()==0:
                lock.write(b'\0');lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            run(opt.smoke,opt.rounds)
    else:
        raise SystemExit('Use the existing ARLO-Lab Windows environment.')


if __name__=='__main__':
    main()
