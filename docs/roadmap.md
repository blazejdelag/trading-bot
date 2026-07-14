# Roadmapa (etapy i Definition of Done)
- Etap 0 — Fundament: repo, środowisko, pliki sterujące, config+loader. DoD: pytest zielony, config się wczytuje.
- Etap 1 — Dane: DataProvider (Protocol) + implementacje yfinance/Stooq, cache Parquet, walidacja (braki/duplikaty/splity), uniwersum 10–20 ETF UCITS. DoD: jedna komenda pobiera i cache'uje 10+ lat D1 dla uniwersum.
- Etap 2 — Wskaźniki: własne RSI, EMA/SMA, MACD, ATR, ADX, Bollinger (czyste zwektoryzowane funkcje df->Series). DoD: zgodność z pandas-ta w testach (|diff| < eps).
- Etap 3 — Backtester: wrapper na backtesting.py/vectorbt, model kosztów (min. prowizja IBKR, spread, slippage), metryki (Sharpe, Sortino, maxDD, Calmar, PF, expectancy, liczba transakcji), benchmark buy&hold. DoD: buy&hold zgodny z rzeczywistością; test look-ahead przechodzi.
- Etap 4 — Strategie: BaseStrategy + trend (EMA cross + filtr ADX), mean reversion (RSI), breakout (Donchian); filtr reżimu ADX; walk-forward + sensitivity ±20%. DoD (Bramka 0): Sharpe OOS > 1.2, maxDD < 20%, 100+ transakcji, odporność na perturbacje.
- Etap 5 — Risk: sizing fixed-fractional po ATR, limity portfelowe, dzienny limit straty, kill-switch DD. DoD: pełne pokrycie testami, limity nieprzekraczalne w testach brzegowych.
- Etap 6 — Egzekucja: Broker (Protocol): PaperBroker + IBKRBroker (ib_async, paper), cykl życia zlecenia, rekoncyliacja, reconnect, stop-lossy po stronie brokera, scheduler. DoD: tydzień pełnych cykli na paper bez ingerencji.
- Etap 7 — Monitoring: logi decyzji z uzasadnieniem, dzienny raport, alerty Telegram. DoD: bot sam zgłasza każdą anomalię.
- Etap 8 — Paper trading: min. 3 mies.; obserwacja paper vs backtest. DoD (Bramka 1): wyniki w rozkładzie backtestu, 0 interwencji 4 tyg., przetestowany kill-switch/restart/utrata łączności.
