"""픽률·밴율의 95% 구간 (LOL-15).

비율 하나는 Wilson 구간, 두 대회의 차이는 Newcombe(1998) 구간을 쓴다.
세트가 적거나 0회여도 구간이 0~100% 안에 머물기 때문이다.

세트는 서로 독립이 아니다. LCK 2026에서 시리즈 단위로 잰 분산은 독립이라고 볼 때의
픽 0.77배, 밴 1.5배(중앙값)였다.
  - 픽: 피어리스라 한 시리즈에서 한 번만 고를 수 있다. 보정하지 않으면 구간이 조금 넓은 쪽이라 그대로 둔다.
  - 밴: 같은 시리즈에서 되풀이된다. 보정하지 않으면 구간이 너무 좁아 세트 수를 1.5로 나눠 계산한다.
"""

from __future__ import annotations

from math import sqrt
from statistics import NormalDist

Z95 = NormalDist().inv_cdf(0.975)
DESIGN_EFFECT = {"pick": 1.0, "ban": 1.5, "banned_against": 1.5}


def wilson(x: int, n: int, deff: float = 1.0, z: float = Z95) -> tuple[float, float] | None:
    """x/n의 95% Wilson 구간. n이 0이면 None."""
    if not n:
        return None
    p, m, z2 = x / n, n / deff, z ** 2
    mid = (p + z2 / (2 * m)) / (1 + z2 / m)
    half = z / (1 + z2 / m) * sqrt(p * (1 - p) / m + z2 / (4 * m * m))
    return max(0.0, mid - half), min(1.0, mid + half)


def difference(x1: int, n1: int, x2: int, n2: int, deff: float = 1.0,
               z: float = Z95) -> tuple[float, float, float] | None:
    """x1/n1 - x2/n2와 그 95% Newcombe 구간 (차이, 아래, 위). 분모가 0이면 None."""
    a, b = wilson(x1, n1, deff, z), wilson(x2, n2, deff, z)
    if a is None or b is None:
        return None
    p1, p2 = x1 / n1, x2 / n2
    d = p1 - p2
    return d, d - sqrt((p1 - a[0]) ** 2 + (b[1] - p2) ** 2), d + sqrt((a[1] - p1) ** 2 + (p2 - b[0]) ** 2)


def is_clear(x1: int, n1: int, x2: int, n2: int, deff: float = 1.0, compared: int = 1) -> bool:
    """compared개를 한꺼번에 비교해도 차이의 구간이 0을 포함하지 않는가 (Bonferroni 보정).

    95% 구간을 그대로 쓰면 챔피언 90개 중 몇 개는 우연히 벗어나고, 월즈에서 한 번 고른 것도 잡힌다.
    """
    diff = difference(x1, n1, x2, n2, deff, NormalDist().inv_cdf(1 - 0.025 / max(compared, 1)))
    return diff is not None and (diff[1] > 0 or diff[2] < 0)
