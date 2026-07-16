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
## Etap: 2 — Wskaźniki
### Szkielet + testy (CC)
- [x] zależność pandas-ta (dev/test-only, uv - numpy dociągnięty w dół do 2.2.6 dla zgodności z numba)
- [x] indicators/core.py: sygnatury + docstringi (wzór słownie, konwencje, warm-up) dla sma/ema/rsi/macd/atr/adx/bollinger, ciała raise NotImplementedError
- [x] tests/test_indicators.py: 26 testów (a: zgodność z pandas-ta x7, b: właściwości x5, c: look-ahead x7, d: brzegi x7)
- [x] dane testowe: CSPX.L z cache od świecy 600 (~2013-01) - wcześniejsza historia to zero-volume/flat-price tuż po debiucie, psuje zbieżność rekurencji Wildera
- [x] test suite zweryfikowany end-to-end tymczasową implementacją referencyjną (podmieniona i wycofana) - wszystkie 26 testów przechodzi na poprawnej implementacji
- [x] pytest: test_indicators.py czerwony (NotImplementedError, 26/26) - oczekiwane; pozostałe moduły zielone (25/25)
### Implementacje (użytkownik)
- [x] sma()
- [x] ema()
- [x] rsi()
- [x] macd()
- [x] atr()
- [x] adx()
- [x] bollinger()
### Fixy testów (CC, w trakcie implementacji)
- [x] fix: test_adx_zgodnosc_z_pandas_ta - okno porównania 5*period za wąskie dla adx (ta.adx() wewnętrznie liczy pomocnicze ATR z prenan=True, inaczej niż samodzielne ta.atr()/nasze atr() - seed rekurencji przesunięty o wiersz, zbiega dopiero ok. 20*period); poprawione na 25*period, implementacja użytkownika bez zmian
- [x] pytest zielony: 51/51 (wszystkie 7 wskaźników zaimplementowane i zweryfikowane)
## Blockery: brak
