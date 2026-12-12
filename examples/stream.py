"""Demo stdin only. One positive close per line. Replace I/O for the task."""

import sys

from apthq.indicators import Donchian


def solve():
    channel = Donchian(3)
    target = 0
    for line in sys.stdin:
        close = float(line)
        bounds = channel.update(close)
        if bounds:
            if close > bounds[1]:
                target = 1
            elif close < bounds[0]:
                target = -1
        print(target)


if __name__ == "__main__":
    solve()
