import numpy as np, cv2


def island(x):
    a = x[220:1130:2, 570:1980:2].astype("i2")
    r, g, b = a.transpose(2, 0, 1)
    m = ((g > r + 3) & (g > b + 14) & (g > 30)).astype("u1")
    n, _, boxes, centers = cv2.connectedComponentsWithStats(
        cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((3, 3), "u1"))
    )
    for i, (l, t, w, h, area) in enumerate(boxes[1:], 1):
        if not (6 <= w <= 240 and 0.57 < w / h < 1.75 and area > 0.44 * w * h):
            continue
        if min(l, t, m.shape[0] - t - h, m.shape[1] - l - w) < 4:
            continue
        if m.mean() > area * 1.25 / m.size:
            continue
        return ((centers[i, 0] - 355) / w, (centers[i, 1] - 236) / h, w)


def direction(v):
    dx, dy, w = v
    if max(abs(dx), abs(dy)) < 0.17:
        return ()
    return (65 if dx < 0 else 68,) if abs(dx) > abs(dy) else (87 if dy < 0 else 83,)
