# Status
## Etap: 1 — Dane
- [x] zależności yfinance, pyarrow (uv)
- [x] config/settings.yaml: uniwersum 12 ETF UCITS
- [x] data/providers.py: DataProvider + YFinanceProvider + testy kontraktu
- [x] data/cache.py: cache Parquet z częściowym dociąganiem + testy
- [x] data/validation.py: raport walidacji OHLCV + testy
- [x] scripts/fetch_data.py: pobranie i raport całego uniwersum
- [x] pytest zielony
- [x] fix: end inclusive w YFinanceProvider (yfinance ma end wyłączający)
- [x] fix: cache pamięta first_available (sidecar JSON), koniec z ponownym odpytywaniem o zakres przed inception
- [x] uniwersum domknięte: 11 tickerów (usunięto VUAA.L, MEUD.PA; dodano IMEU.L)
- [x] scripts/fetch_data.py uruchomiony 2x - drugi przebieg zero zapytań sieciowych
- [x] fix: first_available zapisywany wyłącznie na podstawie dowodu pozytywnego (nigdy z pustego wyniku)
- [x] weryfikacja od zera: usunięto data/cache/, 2x fetch_data.py - drugi przebieg zero zapytań/komunikatów
- [x] tag stage-1-data
## Blockery: brak
