"""Money in minor units (contract §4.2). Never floats, never mixed currencies."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, StrictInt


class Money(BaseModel):
    model_config = ConfigDict(frozen=True)

    amount_minor: StrictInt
    currency: Literal["INR"] = "INR"

    @classmethod
    def rupees(cls, amount: int) -> Self:
        return cls(amount_minor=amount * 100)

    @classmethod
    def zero(cls) -> Self:
        return cls(amount_minor=0)

    def _other(self, other: "Money") -> int:
        if self.currency != other.currency:
            raise ValueError(f"cannot combine {self.currency} and {other.currency}")
        return other.amount_minor

    def __add__(self, other: "Money") -> "Money":
        return Money(amount_minor=self.amount_minor + self._other(other), currency=self.currency)

    def __sub__(self, other: "Money") -> "Money":
        return Money(amount_minor=self.amount_minor - self._other(other), currency=self.currency)

    def __lt__(self, other: "Money") -> bool:
        return self.amount_minor < self._other(other)

    def __le__(self, other: "Money") -> bool:
        return self.amount_minor <= self._other(other)

    def __gt__(self, other: "Money") -> bool:
        return self.amount_minor > self._other(other)

    def __ge__(self, other: "Money") -> bool:
        return self.amount_minor >= self._other(other)
