from __future__ import annotations
import math

def _alpha(dt: float, cutoff: float) -> float:
    tau = 1.0 / (2.0 * math.pi * max(1e-4, cutoff))
    return 1.0 / (1.0 + tau / max(1e-4, dt))

class OneEuroFilter:
    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.01, d_cutoff: float = 1.0):
        self.min_cutoff, self.beta, self.d_cutoff = float(min_cutoff), float(beta), float(d_cutoff)
        self._x_prev = self._t_prev = None
        self._dx_prev = 0.0

    def reset(self) -> None:
        self._x_prev = self._t_prev = None
        self._dx_prev = 0.0

    @property
    def velocity(self) -> float:
        return self._dx_prev

    def __call__(self, x: float, t: float) -> float:
        if self._t_prev is None or self._x_prev is None:
            self._x_prev, self._dx_prev, self._t_prev = float(x), 0.0, float(t)
            return self._x_prev
        dt = max(1e-4, float(t) - self._t_prev)
        self._t_prev = float(t)
        dx = (x - self._x_prev) / dt
        a_d = _alpha(dt, self.d_cutoff)
        dx_hat = a_d * dx + (1.0 - a_d) * self._dx_prev
        a = _alpha(dt, self.min_cutoff + self.beta * abs(dx_hat))
        x_hat = a * x + (1.0 - a) * self._x_prev
        self._x_prev, self._dx_prev = x_hat, dx_hat
        return x_hat

class OneEuro2D:
    def __init__(self, min_cutoff: float = 1.15, beta: float = 0.012, d_cutoff: float = 1.0):
        self.fx = OneEuroFilter(min_cutoff, beta, d_cutoff)
        self.fy = OneEuroFilter(min_cutoff, beta, d_cutoff)

    def reset(self) -> None:
        self.fx.reset(); self.fy.reset()

    def update(self, x: float, y: float, t: float) -> tuple[float, float, float, float]:
        return self.fx(x, t), self.fy(y, t), self.fx.velocity, self.fy.velocity

class OneEuroAngle:
    def __init__(self, min_cutoff: float = 1.5, beta: float = 0.02, d_cutoff: float = 1.0):
        self._fc = OneEuroFilter(min_cutoff, beta, d_cutoff)
        self._fs = OneEuroFilter(min_cutoff, beta, d_cutoff)
        self._prev_rad = None

    def reset(self) -> None:
        self._fc.reset(); self._fs.reset(); self._prev_rad = None

    def update(self, rad: float, t: float) -> tuple[float, float]:
        filt = math.atan2(self._fs(math.sin(rad), t), self._fc(math.cos(rad), t))
        if self._prev_rad is None:
            self._prev_rad = filt
            return filt, 0.0
        delta = math.atan2(math.sin(filt - self._prev_rad), math.cos(filt - self._prev_rad))
        self._prev_rad = filt
        return filt, delta
