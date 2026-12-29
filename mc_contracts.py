"""Pure M1A excerpts. No jar or native loader, window controller or actuator."""
from dataclasses import dataclass
import numpy as np, re, io
native=None
# m1a/capture 50b0aa6b0222d67c15d98c3a46b85c5909b56df52d71542b5242834d95475015
@dataclass(frozen=True)
class Frame:
    seq: int
    at: float
    pixels: object
    menu: bool
    epoch: int
# hippocampus/pixel_hud 4de0ae03cc41abf9d81b6766fcdd536f666b0ea2d00b9ac82ce9cd21ca753e59
def hotbar(frame, s):
    """For a visible vanilla hotbar use the top highlight, not the hand texture."""
    h, w = frame.shape[:2]
    if w < 182 * s or h < 30 * s:
        return -1
    strip = frame[h - 22 * s:h - 20 * s, w // 2 - 90 * s:w // 2 + 90 * s]
    grey = strip.reshape(2 * s, 9, 20 * s, 3)[:, :, 4 * s:16 * s].mean((0, 2, 3))
    best = int(grey.argmax())
    other = np.delete(grey, best)
    return best if grey[best] > 105 and grey[best] - other.max() > 40 and (other.std() < 25) else -1
def icon(frame, s, slot):
    h, w = frame.shape[:2]
    x = w // 2 + (slot - 4) * 20 * s
    return frame[h - 17 * s:h - 7 * s:s, x - 6 * s:x + 6 * s:s].astype('i2')
# hippocampus/pixel_learning a0ec52a68361e94690713ea27508b8d3392a6baca6572379535403a1ba824d7c
ACTIONS = ('advance', 'back', 'strafe_left', 'strafe_right', 'jump', 'turn_left', 'turn_right', 'up', 'down', 'hit', 'hold_attack', 'use', 'hold_use', 'next_slot', 'inventory', 'place', 'look_build', 'wait')
MENU = ('close', 'slot', 'split', 'transfer', 'craft', 'result')
MOVES = ACTIONS + MENU
# hippocampus/eyes ba58877c2be362802c6e56a6af986a964bfa975cc7b220ab3f5a8564a1ede65f
ROWS = ('', '', '!"#$%&\'()*+,-./', '0123456789:;<=>?', '@ABCDEFGHIJKLMNO', 'PQRSTUVWXYZ[\\]^_', '`abcdefghijklmno', 'pqrstuvwxyz{|}~')
class Font:

    def __init__(self, png):
        from PIL import Image
        a = np.asarray(Image.open(io.BytesIO(png)).convert('RGBA'))[..., 3] > 127
        c = a.shape[0] // 16
        k = c // 8
        self.by = {}
        for r, row in enumerate(ROWS):
            for i, ch in enumerate(row if r != 2 else ' ' + row):
                g = a[r * c:(r + 1) * c:k, i * c:(i + 1) * c:k]
                w = np.flatnonzero(g.any(0))
                if ch == ' ' or not len(w):
                    continue
                t = tuple((int(v) for v in (g[:, :w[-1] + 1] * (1 << np.arange(8))[:, None]).sum(0)))
                self.by.setdefault(len(t), {}).setdefault(t, ch)
        self.wide = sorted(self.by, reverse=True)
        self.initial = np.zeros(65536, 'u1')
        for shapes in self.by.values():
            for glyph in shapes:
                self.initial[glyph[0] + ((glyph[1] if len(glyph) > 1 else 0) << 8)] = 1

    def line(self, c):
        """Every run of text in a strip of columns: [(x0,x1,text)]."""
        out = []
        x = 0
        n = len(c)
        s = ''
        x0 = 0
        gap = 0
        while x < n:
            hit = None
            if c[x] and (x == 0 or not c[x - 1]):
                for w in self.wide:
                    if x + w <= n and (x + w == n or not c[x + w]):
                        ch = self.by[w].get(tuple(c[x:x + w]))
                        if ch:
                            hit = (w, ch)
                            break
            if hit:
                if not s:
                    x0 = x
                elif gap >= 3:
                    s += ' '
                s += hit[1]
                x += hit[0] + 1
                gap = 0
                end = x - 1
                continue
            if s and (c[x] or gap >= 6):
                out.append((x0, end, s))
                s = ''
                gap = 0
            if not c[x]:
                gap += 1
            x += 1
        if s:
            out.append((x0, end, s))
        return out

    def read(self, img, scale=2, at=(0, 0), colour=None, near=60, least=3, grid=False):
        """All text in a picture: [(x,y,text)] with x,y the middle of it in screen pixels. White-ish unless a colour is given."""
        if native is not None and img.dtype == np.uint8 and (img.ndim == 3) and (img.shape[2] == 3) and (1 <= scale <= 16) and (least > 0) and img.size:
            found = []
            for ox, oy, y, bits in native.candidates(img, scale, grid, least, *(colour if colour is not None else (-1, 0, 0)), near, self.initial):
                for x0, x1, t in self.line(list(bits)):
                    if len(re.sub('[^A-Za-z0-9]', '', t)) >= least:
                        found.append((len(t), at[0] + ox + scale * (x0 + x1) / 2, at[1] + oy + scale * (y + 4), t))
            return self._finish(found, scale)
        a = img.astype(np.int16)
        m = (a.min(2) >= 165) & (a.max(2) - a.min(2) < 34) if colour is None else np.abs(a - np.array(colour)).max(2) < near
        found = []
        s = scale
        for oy in range(1 if grid else s):
            for ox in range(1 if grid else s):
                q = m[oy::s, ox::s]
                if s > 1:
                    h, w = ((m.shape[0] - oy) // s, (m.shape[1] - ox) // s)
                    q = m[oy:oy + h * s, ox:ox + w * s].reshape(h, s, w, s).all((1, 3))
                h, w = q.shape
                if h < 8:
                    continue
                b = np.zeros((h - 7, w), np.int32)
                for k in range(8):
                    b |= q[k:h - 7 + k].astype(np.int32) << k
                for y in np.flatnonzero((b > 0).sum(1) >= least):
                    for x0, x1, t in self.line(b[y].tolist()):
                        if len(re.sub('[^A-Za-z0-9]', '', t)) >= least:
                            found.append((len(t), at[0] + ox + s * (x0 + x1) / 2, at[1] + oy + s * (y + 4), t))
        return self._finish(found, s)

    def _finish(self, found, s):
        found.sort(key=lambda v: -v[0])
        keep = []
        for n, x, y, t in found:
            if not any((abs(y - v) < 8 * s and abs(x - u) < 3 * s * (n + len(o)) for u, v, o in keep)):
                keep.append((x, y, t))
        return sorted(keep, key=lambda v: (v[1], v[0]))