"""Screen glyphs at the enrolled GUI scale. Never infer missing numbers from a click."""

import numpy as np

GLYPHS = [
    [14, 17, 19, 21, 25, 17, 14],
    [4, 12, 4, 4, 4, 4, 31],
    [14, 17, 1, 6, 8, 17, 31],
    [14, 17, 1, 6, 1, 17, 14],
    [3, 5, 9, 17, 31, 1, 1],
    [31, 16, 30, 1, 1, 17, 14],
    [6, 8, 16, 30, 17, 17, 14],
    [31, 17, 1, 2, 4, 4, 4],
    [14, 17, 17, 14, 17, 17, 14],
    [14, 17, 17, 15, 1, 2, 12],
]


def count(x, j, threshold=230):
    value = 0
    for a in (1114 + 40 * j, 1126 + 40 * j):
        rows = list(
            (x[1368:1382:2, a : a + 10 : 2].min(2) > threshold) @ [16, 8, 4, 2, 1]
        )
        if not any(rows) and not value:
            continue
        if rows not in GLYPHS:
            return None
        value = 10 * value + GLYPHS.index(rows)
    return value or None


def changed(x, y, z):
    for j in range(9):
        n = count(x, j)
        m = count(y, j)
        if n and m and m > n and count(z, j) == m:
            i = 1108 + j * 40
            if (
                np.abs(
                    x[1351:1366, i : i + 24].astype("i2") - z[1351:1366, i : i + 24]
                ).mean()
                < 9
            ):
                return f"slot {j+1} gained {m-n}"
    return ""
