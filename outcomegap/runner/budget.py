"""A spend cap shared by every paid call, including earlier runs."""

import os
import threading

from outcomegap.config import DEFAULT_MAX_SPEND_USD


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    def __init__(self, spent: float = 0.0, cap: float | None = None):
        if cap is None:
            cap = float(os.environ.get("MAX_SPEND_USD") or DEFAULT_MAX_SPEND_USD)
        self.cap, self.spent, self._reserved = cap, spent, 0.0
        self._lock = threading.Lock()

    def reserve(self, amount: float) -> None:
        """Claim the worst-case cost before a call, so parallel calls cannot overshoot."""
        with self._lock:
            if self.spent + self._reserved + amount > self.cap:
                raise BudgetExceeded(
                    f"spent ${self.spent:.2f}, in flight ${self._reserved:.2f}, next call up to "
                    f"${amount:.3f}: over the ${self.cap:.2f} cap (MAX_SPEND_USD)")
            self._reserved += amount

    def settle(self, reserved: float, actual: float) -> None:
        with self._lock:
            self._reserved -= reserved
            self.spent += actual
