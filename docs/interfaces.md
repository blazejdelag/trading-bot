# Interfejsy (źródło prawdy — zmiany tylko za zgodą użytkownika)

Dane OHLCV: pd.DataFrame, index=DatetimeIndex (UTC), kolumny: open, high, low, close, volume.

```python
class DataProvider(Protocol):
    def get_ohlcv(self, symbol: str, timeframe: str,
                  start: date, end: date) -> pd.DataFrame: ...

@dataclass
class Signal:
    symbol: str
    direction: Literal["LONG", "FLAT"]   # v1: long-only
    strength: float                       # 0..1
    stop_loss: float | None
    timestamp: datetime
    reason: str                           # do logów "dlaczego"

class BaseStrategy(ABC):
    @abstractmethod
    def generate_signals(self, data: dict[str, pd.DataFrame]) -> list[Signal]: ...
    # KONTRAKT: sygnał na świecy N używa wyłącznie danych do świecy N włącznie

class RiskManager:
    def approve(self, signal: Signal, portfolio: Portfolio) -> Order | None: ...
    def check_kill_switch(self, portfolio: Portfolio) -> bool: ...

class Broker(Protocol):
    def place_order(self, order: Order) -> OrderResult: ...
    def cancel_order(self, order_id: str) -> None: ...
    def get_positions(self) -> list[Position]: ...
    def get_account(self) -> AccountState: ...
```
