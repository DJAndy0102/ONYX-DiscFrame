"""Single-process reservations. No inter-process account synchronization."""
from decimal import Decimal
from threading import Lock
from uuid import uuid4


def authorize_network(caps, allow_network):
    if caps.requires_network and allow_network is not True:
        raise PermissionError('NETWORK_NOT_AUTHORIZED')


def money(value):
    if value is None:
        raise ValueError('COST_UNKNOWN')
    if type(value) not in (float, int, Decimal):
        raise ValueError('INVALID_REQUEST')
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0:
        raise ValueError('INVALID_REQUEST')
    return amount


class BudgetLedger:
    def __init__(self, limit):
        self.available = money(limit)
        self.lock = Lock()
        self.pending = {}

    def reserve(self, amount):
        amount = money(amount)
        with self.lock:
            if amount > self.available:
                raise ValueError('BUDGET_GATE_BLOCKED')
            token = uuid4().hex
            self.pending[token] = amount
            self.available -= amount
            return token

    def settle(self, token, actual):
        actual = money(actual)
        with self.lock:
            if actual > self.pending[token]:
                raise ValueError('BUDGET_GATE_BLOCKED')
            self.available += self.pending.pop(token) - actual

    def release(self, token):
        self.settle(token, 0)
