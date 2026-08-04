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
## Etap: 3 — Backtester
### Spike silnika (CC, timebox ~1h, tylko instalacja tymczasowa `uv run --with`)
- [x] backtesting.py 0.6.5: import czysty z pandas 3.0.3/numpy 2.2.6 (bez zmian w wersjach), zero warningów/błędów
- [x] vectorbt 1.1.0: import czysty z pandas 3.0.3, ALE wymusza numpy 2.2.6→2.4.6 i numba 0.61.2→0.66.0 (odjazd od pary zablokowanej w Etapie 2 dla pandas-ta)
- [x] smoke test SMA(50/200) long-only na CSPX.L (cache, od świecy 600): oba silniki - 6 transakcji, spójne krzywe equity
- [x] ocena: portfel wielu instrumentów - vectorbt natywnie (`group_by`+`cash_sharing`, zweryfikowane na CSPX.L+IWDA.L wspólną gotówką); backtesting.py brak (1 Backtest = 1 instrument)
- [x] ocena: prowizja kwotowa z minimum - backtesting.py: `commission` jako callable(size,price), trywialne; vectorbt: `fees`/`fixed_fees` tylko addytywne (nie floor), prawdziwe minimum wymaga `from_order_func` (Numba, dużo więcej kodu)
- [x] ocena: spread/slippage - oba wspierają (backtesting.py: `spread`; vectorbt: `slippage`)
- [x] ocena: dostęp do transakcji/equity - oba pełne (`stats['_trades']`/`['_equity_curve']` vs `pf.trades.records_readable`/`pf.value()`)
- [x] licencje: backtesting.py AGPL-3.0; vectorbt (OSS) Apache-2.0 + Commons Clause (zakaz odsprzedaży jako usługi) - bez wpływu praktycznego przy prywatnym użyciu
- [x] raport porównawczy przedstawiony użytkownikowi, decyzja silnika: OTWARTA (czeka na użytkownika)
- [x] część B: potwierdzone z użytkownikiem - metrics.py wzorem wskaźników (szkielet+testy, implementację pisze użytkownik)
### Dogrywka spike'u: 2 dodatkowe checki pod decyzję o silniku (CC)
- [x] CHECK1: pełny pytest (52/52) pod wymuszonymi wersjami vectorbt (numpy 2.4.6, numba 0.66.0, llvmlite 0.48.0) - identyczny wynik jak baseline, zero nowych warningów/błędów (tylko znany, już wyciszony Pandas4Warning z pandas_ta)
- [x] CHECK2: `sl_stop` w vectorbt jako tablica per-bar (2*ATR(14)/close) zamiast stałej - działa poprawnie, exit price = dokładnie entry_price*(1-sl_stop@bar_wejścia) w większości transakcji (potwierdzone też per-symbol w trybie multi-asset group_by+cash_sharing, CSPX.L+IWDA.L)
- [x] ograniczenie API namierzone: `from_signals` wymaga jawnego `open`/`high`/`low` (nie tylko `close`) żeby stop reagował na przebicie po low - bez OHLC detekcja cichnie do close-only i potrafi w ogóle nie wyzwolić stopu (zaobserwowane: pozycja z 2020-07 zostająca otwarta 6 lat zamiast zamknąć się w tydzień)
- [x] drugie zjawisko: gdy bar wejścia w stop otwiera się już poniżej poziomu stopu (gap), fill leci po open, nie po teoretycznym poziomie stopu - realistyczne, ale trzeba o tym pamiętać przy testach metryk
- [x] raport z obu checków przedstawiony użytkownikowi, decyzja silnika nadal OTWARTA
### Decyzja: silnik = vectorbt 1.1.0 (OSS)
- [x] uzasadnienie: portfel wielu instrumentów ze wspólnym kapitałem to twardy wymóg (11 ETF), architektonicznie nieosiągalny w backtesting.py; brak floora w prowizji da się obejść, wektoryzacja przyda się pod Etap 4 (walk-forward/sensitivity)
### Zależności (CC)
- [x] `uv add vectorbt==1.1.0 numpy==2.4.6 numba==0.66.0 llvmlite==0.48.0` do pyproject.toml (osobny commit)
- [x] fix: pandas-ta==0.4.71b0 pinuje numba==0.61.2 SZTYWNO (bez zakresu) - koliduje z numba>=0.66 vectorbt; `[tool.uv] override-dependencies` wymusza numba==0.66.0, zweryfikowane pełnym pytest (dev-only zależność, nigdy nie importowana w kodzie produkcyjnym). Ephemeryczne `uv run --with` z Części A tego nie wykryło - realny konflikt widoczny tylko przy `uv add`/pełnej blokadzie
### config/settings.yaml: sekcja costs (CC)
- [x] `min_commission_gbp: 1.00` (IBKR Tiered UK, potwierdzone z użytkownikiem), `spread_pct`/`slippage_pct: 0.0005` (placeholder płynności ETF UCITS na LSE, NIE pomiar - do doprecyzowania)
- [x] walidacja w config/loader.py wzorem sekcji risk + testy
- [x] **warunek rewizji modelu kosztów**: fixed_fees=floor (bez % komponentu) przestaje realistycznie odzwierciedlać koszty przy zleceniach rzędu **~2000 GBP** (0.05% z 2000 GBP = floor 1 GBP - powyżej tego realna prowizja rośnie z wartością zlecenia, nasz model nie) - do rewizji przed Etapem 5 (position sizing), gdy będą znane realne rozmiary zleceń
### backtest/engine.py - wrapper na vectorbt (CC)
- [x] `fetch_ohlc()`: jedyna droga do danych wejściowych, zawsze pełny OHLC (nigdy samo close) - publiczne API strukturalnie nie ma ścieżki "podaj samo close"
- [x] `run_backtest()`: kontrakt sygnałów wymuszony w silniku (nie u wywołującego) - entries/exits i sl_stop przesunięte o 1 bar, wykonanie po open bara N+1, nigdy po close bara N
- [x] koszty wyłącznie z `CostConfig` (config/settings.yaml), nigdy hardcode
- [x] sl_stop jako tablica per-bar od pierwszej wersji
- [x] multi-asset: zawsze `group_by=True, cash_sharing=True`
- [x] 12 testów: kontrakt N→open(N+1) (2x), sl_stop z bara sygnału nie wejścia, wspólny kapitał multi-asset, koszty z configu (2x), buy&hold co do grosza (**DoD Etapu 3**), fetch_ohlc (pełny OHLC, wyrównanie dat, brak danych, guard niedodatnich cen, regresja wolumen=0)
- [x] pytest zielony: 65/65 (wszystko poza metrics.py, patrz niżej)
- [x] **odkrycie przy budowie (nieplanowane)**: świeca dociągnięta w trakcie trwającej jeszcze sesji potrafi trafić do cache z open/high/low=0 (close/volume częściowo obecne) - zaobserwowane realnie w data/cache/CSPX.L_1d.parquet i IWDA.L_1d.parquet na 2026-07-16. `fetch_ohlc()` ma teraz guard (odrzuca niedodatnie ceny, ValueError czytelny zamiast krypycznego numba crasha w vectorbt) - ale PRZYCZYNA (cache zapisuje niedomkniętą sesję na stałe) nie jest naprawiona. Osobna sprawa od high<low niżej - do decyzji użytkownika, czy fetch_data.py powinien unikać `end=date.today()` albo re-fetchować ostatnie N dni za każdym razem
### backtest/metrics.py: szkielet + testy (CC) - Implementacje (użytkownik)
- [x] sygnatury + docstringi (wzór słownie: sharpe roczny z dziennych zwrotów sqrt(252) rf=0 konfigurowalny, sortino z downside deviation, max_drawdown z peak/trough, calmar, profit_factor, expectancy, total_return, cagr, num_trades) + `buy_and_hold_equity()` jako benchmark bez kosztów
- [x] 24 testy: 16 brzegowych (puste transakcje/same straty/same zyski/stała equity/buy&hold) asertowane wprost z konwencji NaN/0/inf, 8 z TODO(user) @pytest.mark.skip - czekają na ręczne przeliczenie
- [x] test suite zweryfikowany end-to-end tymczasową implementacją referencyjną (podmieniona i wycofana) - wszystkie 16 nieskipowanych testów przechodzi
- [x] pytest: test_backtest_metrics.py czerwony (NotImplementedError, 16/16) - oczekiwane; pozostałe moduły zielone (65/65)
- [x] sharpe()
- [x] sortino()
- [x] max_drawdown()
- [x] calmar()
- [x] profit_factor()
- [x] expectancy()
- [x] total_return()
- [x] cagr()
- [x] num_trades()
- [x] buy_and_hold_equity()
- [x] wszystkie zaimplementowane iteracyjnie (review CC + fix użytkownika per funkcja); 22/22 nieskipowanych testów zielone
- [x] spójna obsługa pustej equity w całym module: `_require_nonempty_equity()` (wspólny guard) - `sharpe`/`sortino`/`max_drawdown`/`calmar`/`total_return`/`cagr` podnoszą `ValueError` zamiast cichego NaN, bo pusta equity to błąd wyżej (silnik zawsze startuje z init_cash), nie przypadek statystyczny. `trades`-owe funkcje bez zmian (zero transakcji to normalny wynik)
- [x] uzupełnić 8 wartości TODO(user) w tests/test_backtest_metrics.py i odblokować @pytest.mark.skip - wszystkie policzone ręcznie, po drodze kilka poprawionych błędów rachunkowych (znak zwrotów w sharpe, kierunek annualizacji w sortino, mianownik profit_factor); pytest 30/30 w tym pliku, 109/109 w całym projekcie, zero skipów
## Etap: 1 — Naprawa danych (CC, domyka oba blockery z Etapu 3; czeka na review użytkownika)
### Blocker: świece high<low (opcja A z propozycji - naprawa w granicach tolerancji)
- [x] `data/repair.py`: `repair_ohlcv(df, tolerance=0.0005)` - czysta, deterministyczna, idempotentna, przyczynowa (tylko wartości z tego samego bara); poniżej progu naprawia (`high=max(o,h,l,c)`, `low=min(o,h,l,c)`), powyżej - bez zmian
- [x] `ValidationReport`: nowe pole `repairs` (trzeci stan) - naruszenie w tolerancji NIE ustawia `is_valid=False`, tylko trafia do `repairs`; powyżej progu jak dotychczas w `high_lt_low` + `is_valid=False`
- [x] wpięcie: `fetch_with_cache` woła `repair_ohlcv` na zwracanym wyniku, PO zapisie do cache - plik parquet zostaje surowy (zweryfikowane testem), tylko to, co dostaje wywołujący, jest naprawione
- [x] 3 realne przypadki z 2013 (CSPX.L, IBTM.L, IBTS.L) - zweryfikowane z dokładnymi wartościami z cache; **uwaga**: naprawa `low=min(o,h,l,c)`/`high=max(o,h,l,c)` we wszystkich 3 przypadkach koryguje też ODLEGŁE od siebie pole (np. CSPX.L: `low` przesunięte o -0.172, nie tylko o pierwotne naruszenie 0.0002) - formuła naprawia przy okazji drugi, wcześniej niewykrywany problem (open/close poza zakresem [low,high]); widoczne w `RepairRecord.magnitude` per pole
- [x] pytest: 9/9 (repair.py) + 2/2 (validation.py, trzeci stan) + 3/3 (cache.py, wpięcie)
### Blocker: świeca zerowa z niedomkniętej sesji
- [x] reguła (zaproponowana w raporcie): bar z dzisiejszą datą wg kalendarza **Europe/London** (nie UTC/lokalny zegar maszyny) nigdy nie trafia do zapisu w cache - "dziś" przestaje obowiązywać (i bar staje się bezpieczny do utrwalenia) dopiero przy pierwszym fetchu NASTĘPNEGO dnia kalendarzowego Europe/London; brak założeń o dokładnej godzinie zamknięcia LSE/DST/opóźnieniu dostawcy danych
- [x] `data/cache.py`: `_drop_todays_incomplete_session()`, wpięte w `fetch_with_cache` przed `cache.save()` (i przed zwróceniem wyniku)
- [x] pytest: 2/2 (unit na regule + integracja przez fetch_with_cache)
- [ ] **NIE naprawione retroaktywnie**: istniejące zepsute wiersze (CSPX.L, IWDA.L, 2026-07-16, open/high/low=0) nadal siedzą w cache - nowa reguła zapobiega TYLKO przyszłym przypadkom. Guard w `backtest/engine.py::fetch_ohlc` (niezmieniony) nadal by je złapał przy próbie backtestu przez ten zakres dat
### Do review użytkownika
- [x] log decyzji: high<low → opcja A (naprawa w tolerancji); świeca zerowa → reguła Europe/London; oba potwierdzone, spójność pustej equity w metrics.py doprecyzowana
### Podsumowanie Etapu 3
Silnik: vectorbt 1.1.0 (portfel wielu instrumentów ze wspólnym kapitałem -
niedostępne w backtesting.py). Wrapper wymusza kontrakt sygnałów (N→open
N+1) i koszty z configu w jednym miejscu; sl_stop per-bar; multi-asset
group_by+cash_sharing. 10 funkcji metryk (użytkownik), spójna obsługa
pustej equity (ValueError, nie NaN). Po drodze zamknięte 2 blockery danych
z Etapu 1 (high<low w tolerancji, świeca z niedomkniętej sesji LSE).
DoD (roadmap): buy&hold co do grosza ✓, test look-ahead ✓.
Otwarte: 8 wartości TODO(user) do ręcznego przeliczenia; zepsute wiersze
2026-07-16 w cache CSPX.L/IWDA.L nienaprawione retroaktywnie.
- [x] tag stage-3-backtest
## Etap: 4 — Strategie (krok 1: pipeline end-to-end na jednej strategii)
Tryb edukacyjny: CC robi szkielet + testy + infrastrukturę, logikę sygnałów
pisze UŻYTKOWNIK. Bez walk-forwardu, bez pozostałych rodzin, bez optymalizacji.
### Decyzje (potwierdzone z użytkownikiem)
- [x] walk-forward: rolling, train 3 lata / test 1 rok / krok 1 rok — MODUŁ
  DOPIERO W KROKU 2, NIE implementowany teraz (tylko zapis decyzji)
- [x] sizing placeholder: równe wagi, max 1/N kapitału POCZĄTKOWEGO na pozycję;
  N = liczba symboli w uniwersum (config `sizing.scheme=equal_weight`); rewizja
  w Etapie 5 (fixed-fractional po ATR)
### strategies/base.py (CC)
- [x] `Signal` (dataclass) + `BaseStrategy` (ABC, generate_signals) wiernie wg
  docs/interfaces.md; kontrakt look-ahead (sygnał na N tylko z danych <= N)
### strategies/trend.py — szkielet (CC) / logika (użytkownik)
- [x] `TrendStrategy(BaseStrategy)`: EMA(fast)xEMA(slow) + filtr ADX>próg;
  parametry wyłącznie z configu (`from_settings`), bez hardcode
- [x] `compute_signals()` — zwektoryzowane entries/exits (bool) na PEŁNEJ
  historii, wejście do run_backtest; ciało = raise NotImplementedError
- [x] `generate_signals()` — szkielet trybu live (Etap 6); ciało = raise
  NotImplementedError (backtest używa compute_signals, nie tej metody)
- [x] `compute_signals()` — IMPLEMENTACJA (użytkownik): entries = przecięcie
  EMA(fast) nad EMA(slow) od dołu (`~above_shifted & above`) z filtrem
  `adx > próg`; exits = przecięcie od góry. Iteracyjnie poprawiane pod
  review CC (indeksowanie serii symbolem, `is`/`==` na bool Series,
  nadpisywanie wyniku w pętli zamiast akumulacji do słownika per symbol,
  zgubione przypisanie `.fillna().astype()`) - finalnie 9/9 zielone
- [x] `/code-review` (CC, po zaimplementowaniu): zero problemów behawioralnych
  (logika już zweryfikowana wcześniej iteracyjnie) - drobne kosmetyczne fixy:
  kolejność importów (`indicators.core` scalone z `strategies.base`, oba
  first-party), redundantne nawiasy wokół `~above_shifted`/`above`/
  `above_shifted` usunięte (zweryfikowane empirycznie jako bit-w-bit
  równoważne - nawiasy wokół `(adx_line > adx_threshold)` ŚWIADOMIE
  zostawione, bo tam konieczne: `&` wiąże mocniej niż `>` w Pythonie),
  trailing whitespace. Commit `855e1bf`, pytest bez zmian: 147/147
- [ ] `generate_signals()` — ŚWIADOMIE odłożone na Etap 6 (docelowe miejsce
  wg docstringu): wymaga `stop_loss` z sizingu Etapu 5 i sensu "trybu live"
  z Brokera Etapu 6 - implementacja teraz byłaby przedwczesnym wejściem w
  kolejne etapy (zakaz w CLAUDE.md). Po drodze ustalona ważna pułapka na
  później: `entries.iloc[-1]` (ostatni wiersz UNII wszystkich symboli) może
  wypaść na dacie, której KONKRETNY symbol nie ma (artefakt `fillna(False)`
  z `compute_signals`, nie prawdziwy brak sygnału) - trzeba brać ostatnią
  WŁASNĄ datę z `data[symbol].index`, nie ostatni wiersz `entries`
### tests/test_trend_strategy.py (CC)
- [x] 8 testów; OBOWIĄZKOWE: (a) prefiksowy look-ahead — sygnały na prefiksie
  == na pełnej historii we wspólnym zakresie; (b) pułapka .shift() na boolach —
  entries/exits muszą mieć dtype bool (nie object → TypingError w numbie)
- [x] plus: filtr ADX (entry ⇒ adx>próg), brak hardcode progu/okresów EMA,
  brzeg (za krótka historia → same False), from_settings
- [x] zweryfikowane tymczasową impl referencyjną (podmieniona i wycofana); po
  wycofaniu 7 czerwonych (NotImplementedError) + from_settings zielony
### Badanie vectorbt cash_sharing / call_seq / sizing (CC, punkt 5)
- [x] size=inf (dotychczasowe domyślne) + cash_sharing: pierwsza kolumna zjada
  całą gotówkę, reszta bez wejścia; call_seq='default' faworyzuje kolumny z
  POCZĄTKU listy uniwersum (arbitralne — zależne od kolejności symboli)
- [x] size_type='Percent' 1/N liczy % z gotówki DOSTĘPNEJ → kolejne kupna w
  barze maleją (33/22/15k dla 3 symboli) = NIErówne wagi; from_signals w vbt
  1.1.0 NIE wspiera TargetPercent (tylko Amount/Value/Percent)
- [x] DECYZJA: równe wagi 1/N = `size_type='Value'`, `size=init_cash/N` (dokładne
  równe wagi, potwierdzone testem); `call_seq='auto'` KONIECZNE — sprzedaże w
  barze zwalniają gotówkę PRZED kupnami niezależnie od kolejności kolumn
  (rotacja pozycji przy pełnym zaangażowaniu)
### backtest/engine.py (CC)
- [x] `run_backtest`: additive `size`/`size_type`/`call_seq` (domyślnie None →
  nieprzekazywane do vectorbt, zachowanie i istniejące testy bez zmian); +2 testy
  (równe wagi Value 1/N; call_seq='auto' sprzedaż-przed-kupnem przy najgorszej
  kolejności kolumn)
### config (CC)
- [x] settings.yaml: `strategy.trend` (EMA 50/200, ADX 14, próg 25) + `sizing.scheme`
- [x] loader: walidacja strategy.trend (typy; bool odrzucany jawnie) i sizing.scheme
  (dozwolone schematy) + testy
### Runner (CC)
- [x] `backtest/runner.py`: pipeline sygnały → run_backtest → metryki + benchmark
  buy&hold; strategia WSTRZYKIWANA (Protocol) → plumbing testowalny bez logiki
  sygnałów; annualizacja z timeframe (1d=252); mapowanie transakcji vectorbt →
  kontrakt metrics; benchmark = równoważony kup-i-trzymaj bez kosztów
- [x] `scripts/run_strategy.py`: cienki CLI, tabela strategia vs buy&hold
- [x] 7 testów runnera (atrapa strategii, syntetyczne sygnały); zweryfikowane też
  na realnym cache — przebieg na 11 ETF (zero sieci) dochodzi dokładnie do
  compute_signals (czeka na implementację użytkownika)
- [x] pytest: 121 zielonych + 7 czerwonych (compute_signals — oczekiwane)
## Etap: 1 — Naprawa danych, ciąg dalszy: blocker barów non-session (CC, domknięty)
Kontynuacja bloctera z Etapu 4 (open=0 na wczesnych dniach zero-volume,
IBTM.L/IMEU.L). Decyzja użytkownika: opcja "drop non-sessions" (nie fabrykować
cen, nie luzować guarda `fetch_ohlc`, cache zawsze surowy).
### Reguła (potwierdzona z użytkownikiem)
- [x] `data/repair.py::drop_nonsession_bars()` obok `repair_ohlcv` - usuwa bar
  w całości gdy `open<=0 ORAZ volume==0` (brak sesji/aukcji otwarcia). WĄSKI
  dyskryminator, celowo: samo `volume==0` przy poprawnych cenach zostaje
  (normalny rys danych ETF UCITS na LSE, obrót OTC); samo `open<=0` z
  `volume>0` (realne uszkodzenie na barze z faktycznym obrotem) też zostaje -
  trafia dalej do twardego `ValueError`, nigdy cicho maskowane
- [x] wpięte w `fetch_with_cache` (obok `repair_ohlcv`, PO `cache.save()` -
  plik parquet zostaje surowy) i w `validate_ohlcv` (nowe pole
  `ValidationReport.dropped_nonsessions` - czwarty stan, jak `repairs`
  pominięty w `is_valid`; `non_positive_values` liczone PO dropie)
- [x] `backtest/engine.py::fetch_ohlc` - ZERO zmian w guardzie (nadal twardy
  `ValueError` na niedodatnie ceny) - naturalnie już nigdy nie widzi barów
  non-session, bo są usunięte wcześniej na ścieżce odczytu
### Warunek akceptacji: dziury per-symbol w multi-asset (CC)
- [x] **ustalenie przy weryfikacji**: 37 barów ma DZIŚ zerowy wpływ marginalny
  na wspólną siatkę `run_backtest` w obecnym 11-ETF uniwersum - jest już
  zdominowana przez najpóźniej notowany ETF (AGGU.L, listing ~2018). Ale to
  ujawniło ODRĘBNY, ogólniejszy problem: `bundle_to_data()` liczyło wskaźniki
  na TEJ SAMEJ okrojonej wspólnej siatce dla WSZYSTKICH symboli, marnując
  ~10 lat historii CSPX.L/IWDA.L bez potrzeby (i podatne na przyszłe
  przypadki scattered braków, gdyby zmieniło się uniwersum)
- [x] naprawa ogólna: `OHLCBundle.per_symbol` (nowe pole) - pełna, nieprzycięta
  historia KAŻDEGO symbolu osobno, dokładnie to co `fetch_ohlc` już liczyło
  wewnętrznie przed przecięciem (wcześniej odrzucane). `open/high/low/close`
  (przecięte) zostają WYŁĄCZNIE do `run_backtest` (vectorbt+cash_sharing
  wymaga jednej siatki). `bundle_to_data()` zwraca `per_symbol` wprost
- [x] `strategies/trend.py::compute_signals` docstring wzmocniony (bez zmiany
  w `NotImplementedError`): licz `ema()`/`adx()` per symbol na WŁASNYM
  indeksie, dopiero potem łącz (unia, nie przecięcie) - inaczej cudzy brak
  cicho zniekształca wygładzanie Wildera wszystkich (`ewm` nie zna odstępów
  kalendarzowych)
- [x] dowód empiryczny (w obie strony): implementacja referencyjna
  per-symbol-first przechodzi wszystkie testy; TA SAMA implementacja ale
  intersect-first (jak dawniej) daje inny wynik na 247/3646 wierszach dla
  IWDA.L (ma 247 dat, których CSPX.L nie ma) - test faktycznie łapie błąd
### Testy (CC)
- [x] 9 testów `drop_nonsession_bars`: 8+29 realnych barów IBTM.L/IMEU.L
  usuniętych ze śladem; symbol bez usterek nietknięty; wąski dyskryminator
  (oba warunki osobno NIE usuwają); przyczynowość; idempotencja; brak mutacji
- [x] 2 testy `validate_ohlcv`: `dropped_nonsessions` (nie `non_positive_values`,
  `is_valid=True`); `open<=0` z `volume>0` nadal w `non_positive_values`
- [x] 2 testy `fetch_with_cache`: bar znika ze zwróconego wyniku, cache surowy;
  idempotencja na drugim wywołaniu
- [x] regresja złapana w locie: fixture `_make_frame()` (`range(n)`) miał
  `open=volume=0` na pierwszym wierszu - przypadkowo pasował do nowego
  dyskryminatora; fix `range(1, n+1)`
- [x] 3 testy `fetch_ohlc`: bar non-session usuwany po cichu (nie odrzuca -
  regresja dawnego blockera); czysty symbol NIE traci dni przez brak u innego
  symbolu (syntetyczny dowód); integracja na realnym cache 11 ETF (zero
  sieci) - IBTM.L/IMEU.L tracą dokładnie 8/29 wierszy, CSPX.L zachowuje
  DOKŁADNIE tyle ile jego własny surowy plik cache
- [x] 2 testy `runner`: `bundle_to_data` zwraca `per_symbol` wprost; sygnały
  z węższym indeksem wyrównują się w `run_strategy_backtest` do `False`,
  nigdy `NaN`
- [x] 1 test `trend_strategy` (nowy, obowiązkowy obok pozostałych 8): IWDA.L
  liczony samodzielnie == IWDA.L liczony razem z CSPX.L, na własnych datach
- [x] zweryfikowane end-to-end przez `scripts/run_strategy.py`/`run_from_settings`:
  pełna historia od 2005 (nie tylko od 2010-12 jak w tymczasowym obejściu)
  dochodzi dokładnie do `compute_signals`
- [x] pytest: 139 zielonych + 8 czerwonych w momencie zamknięcia tego bloku
  (`compute_signals` + 1 nowy obowiązkowy test — oczekiwane); po
  implementacji `compute_signals` przez użytkownika: **147/147 zielonych,
  zero czerwonych, zero skipów**
## Etap 4, krok 1 — pierwszy realny przebieg (smoke-test, NIE ocena Bramki 0)
- [x] `scripts/run_strategy.py` uruchomiony end-to-end na realnym 11-ETF
  uniwersum (parametry podręcznikowe z configu, zero optymalizacji, zero sieci
  - cache): wspólny zakres backtestu **2017-11-21 .. 2026-07-17** (krótki,
  bo zdominowany przez późny listing AGGU.L - patrz badanie cash_sharing
  wyżej), 21 transakcji, strategia vs buy&hold: total_return 13.1% vs 109.6%,
  sharpe 0.554 vs 0.940, max_drawdown -4.4% vs -19.2%, profit_factor 1.658
- [x] interpretacja: mniejszy drawdown niż buy&hold (typowe dla trend-
  -following, wychodzi w bessach) ale niższy total return (spodziewane bez
  optymalizacji, na krótkim wspólnym oknie ~9 lat z EMA(50/200) - mało
  pełnych cykli). To NIE jest ocena względem DoD Etapu 4 (Sharpe OOS>1.2,
  maxDD<20%, 100+ transakcji) - ta wymaga walk-forwardu (krok 2, jeszcze nie
  zaimplementowany, świadomie poza zakresem kroku 1)
## Etap 4, krok 1 — ciąg dalszy: unia siatek + egzekucja na własnym kalendarzu
Kontekst: pakiet niezacommitowany, przepadł przy przepisywaniu historii gita
(zmiana maila autora, `git filter-repo --force`). Odtworzone z pamięci
użytkownika, 1:1 z opisem, z commitem po każdym kawałku.
- [x] `fetch_ohlc` (backtest/engine.py): grid do `run_backtest` to teraz
  UNIA dat wszystkich symboli (`.union()`+`.reindex()`), nie przecięcie -
  młodszy symbol dostaje wiodące NaN przed debiutem, wewnętrzna dziura też
  zostaje NaN, zero ffillowania cen. Koniec z ucinaniem CAŁEGO backtestu do
  zakresu najpóźniej zadebiutowanego symbolu (poprzednio: AGGU.L, patrz
  krok 1 wyżej)
- [x] `_shift_own_calendar` (backtest/engine.py): egzekucja NA WŁASNYM
  kalendarzu symbolu, nie na wierszu wspólnej unii - sygnał z bara N
  wykonuje się na open następnej ISTNIEJĄCEJ świecy TEGO symbolu, nigdy nie
  znika w wewnętrznej dziurze. Dla symbolu bez braków wynik bit-w-bit
  identyczny z dawnym naiwnym `.shift(1)` (regresja pokryta testem)
- [x] `_guard_no_orders_on_missing_bars` (backtest/engine.py): ValueError
  (symbol+data), gdy sygnał mimo wszystko wypadnie na barze z NaN open -
  vectorbt cicho pomija taki order, to nie może zostać ciche
- [x] `buy_and_hold_equity` (backtest/runner.py): każdy symbol wchodzi na
  WŁASNYM debiucie (`first_valid_index`), przed debiutem jego 1/N leży jako
  płaska gotówka (nie NaN); wewnętrzne dziury po debiucie - ffill wyceny
  (mark-to-market, nie egzekucja)
- [x] `BacktestSummary.all_trades` (backtest/runner.py) + flaga `--trades`
  (scripts/run_strategy.py, domyślnie wyłączona): pełna tabela Open+Closed,
  suma PnL zamkniętych + niezrealizowany PnL otwartych
- [x] docstring `run_backtest`: rozróżnienie ffill cen do egzekucji (NIGDZIE)
  vs wewnętrzny ffill wyceny vectorbt (mark-to-market pozycji, zostaje)
- [x] testy: 8 nowych (unia+3 symbole schodkowe, dziura wewnętrzna nie gubi
  sygnału, regresja bit-w-bit bez dziur, guard 2x rzuca + 1x nie rzuca,
  buy&hold własny debiut, all_trades Open+Closed) - pytest 147→155 zielonych,
  zero czerwonych
- [x] przebieg kontrolny (realny cache, `run_from_settings` do 2026-07-17):
  zakres **2008-01-02..2026-07-17**, **37 transakcji (32 Closed + 5 Open)**,
  **CNDX.L: 0 transakcji** - zgodne co do liczby z oczekiwaniem sprzed utraty
- [x] efekt uboczny odnotowany przy okazji (NIE naprawiany teraz, poza
  zakresem tego odtworzenia): `scripts/run_strategy.py` bez `--trades`
  woła `date.today()` - żywy fetch potrafi dociągnąć niedomkniętą świecę
  "dzisiaj" (NaN open/high/low/close mimo realnego wolumenu, różni się od
  znanego wzorca open=0∧volume=0 z Etapu 1) i zanieczyścić cache wszystkim
  symbolom jednocześnie; PnL transakcji Open liczone przez vectorbt z
  ostatniego wiersza `close` wtedy też wychodzi NaN (nie 0, mimo że raport
  CLI to sumuje jako 0.00 - `sum(skipna=True)` na samych NaN). Cache
  wyczyszczony ręcznie z tego wiersza podczas tej sesji
## Etap 4, krok 1 — domknięcia po odbudowie (test coverage + guard NaN)
- [x] luka w pokryciu potwierdzona: żaden test nie przepuszczał symbolu z
  WIODĄCYM blokiem NaN (późny debiut, kształt entries/exits jaki produkuje
  runner.reindex(fill_value=False)) przez pełny run_backtest - istniejące
  testy kalendarza własnego (_shift_own_calendar) sprawdzały wyłącznie
  wewnętrzną dziurę. Dopisany test: dtype bool (nie object - PUŁAPKA DTYPE
  w strategies/trend.py), zero zleceń przed debiutem, brak wyjątku -
  pytest 155→**156/156**, zgodne z liczbą sprzed utraty
- [x] przyczyna źródłowa świecy 2026-08-03 (NaN OHLC, volume>0) w cache mimo
  guarda z Etapu 3: dwa NIEZALEŻNE powody, oba w rodzinie "porównanie z
  wartością nie łapie NaN" (`NaN <= 0` → `False` w pandas):
  1. jedyny guard NA ŚCIEŻCE ZAPISU (`_drop_todays_incomplete_session`) to
     dowód POZYTYWNY z DATY (bar kompletny, gdy przestaje być "dziś"), nie
     guard WARTOŚCI - 2026-08-03 nie było "dziś" (fetch szedł z
     `date.today()`=2026-08-04), więc guard się nie odpalił, mimo że dane
     były niekompletne. Data ≠ kompletność
  2. `drop_nonsession_bars` (open<=0∧volume==0) i `validate_ohlcv
     .non_positive_values` (col<=0, na ścieżce ODCZYTU, w `fetch_ohlc`) są
     zbudowane na `<=0` - strukturalnie ślepe na NaN niezależnie od tego,
     na której ścieżce by stały
- [x] naprawa - DWA guardy, różna rola, NIE alternatywa (Etap 8: codzienny
  fetch bez nadzoru):
  - **odczyt** (`data/validation.py::validate_ohlcv`): predykat
    `non_positive_values` rozszerzony na `<=0 LUB isna()` - łapie GŁOŚNO
    (ValueError w `fetch_ohlc`) każdy bad bar, który mimo wszystko trafił
    do danych, w tym legacy (już zapisany przed tą poprawką) - świadomie
    NIE ucisza tego cicho, wymaga zauważenia
  - **zapis** (`data/cache.py::_drop_bars_with_nan_prices`, nowa,
    dowód NEGATYWNY): bar z NaN w KTÓREJKOLWIEK z open/high/low/close
    (nie volume - to inna, znana kategoria) nigdy nie trafia do pliku
    cache - stosowany wyłącznie do świeżo pobranej części, PRZED
    `cache.save()`. Self-healing: dociągnięcie ponawia się przy kolejnym
    fetchu, aż dostawca zwróci komplet - bez tego każdy kolejny run na
    zatrutym cache rzucałby ValueError w nieskończoność (sprzeczne z
    Bramką 1: 0 interwencji przez 4 tygodnie)
- [x] testy: 6 nowych (drop_bars_with_nan_prices: usuwa NaN + nie rusza
  volume==0; fetch_with_cache: bad bar ani do cache ani do wyniku;
  validate_ohlcv: NaN → non_positive_values + regresja volume==0
  niezmieniona; fetch_ohlc: legacy NaN już w cache → ValueError przy
  odczycie) - pytest 156→**162/162 zielonych**, zero czerwonych
- [x] zweryfikowane: przebieg kontrolny (2008-01-02..2026-07-17, 37
  transakcji, 32C+5O) niezmieniony po obu guardach
## Blockery
brak
