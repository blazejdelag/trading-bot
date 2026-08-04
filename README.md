# trading-bot

*Autonomous trading system for a portfolio of 11 UCITS ETFs. Documentation in Polish.*

[![tests](https://github.com/blazejdelag/trading-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/blazejdelag/trading-bot/actions/workflows/tests.yml)

Autonomiczny system tradingowy dla koszyka 11 ETF-ów UCITS notowanych na LSE, handlujący przez Interactive Brokers. Bot pobiera dane, liczy wskaźniki, generuje sygnały, waliduje je warstwą ryzyka i składa zlecenia - bez dźwigni, bez CFD, na rachunku typu Cash.

**Projekt jest w budowie - etap 4 z 8.** Warstwa danych, wskaźniki i backtester są gotowe i otagowane; strategie i walidacja czasowa powstają teraz. Nic tu jeszcze nie handluje prawdziwymi pieniędzmi i nie będzie, dopóki system nie przejdzie bramek opisanych niżej.

---

## Spis treści

- [Instalacja i uruchomienie](#instalacja-i-uruchomienie)
- [Przykładowy output](#przykładowy-output)
- [Architektura](#architektura)
- [Decyzje projektowe](#decyzje-projektowe)
- [Walidacja](#walidacja)
- [Historia z vectorbt](#historia-z-vectorbt)
- [Znane pułapki](#znane-pułapki)
- [Bramki przejścia](#bramki-przejścia)
- [Status etapów](#status-etapów)
- [Testy](#testy)
- [Licencja](#licencja)

---

## Instalacja i uruchomienie

Wymagania: Python 3.12+, [uv](https://github.com/astral-sh/uv), Linux (rozwijane na WSL2 Ubuntu).

```bash
git clone git@github.com:blazejdelag/trading-bot.git
cd trading-bot
uv sync
uv run pytest
```

Backtest na skonfigurowanym uniwersum:

```bash
uv run python scripts/run_strategy.py --trades
```

Konfiguracja uniwersum, timeframe'u, kosztów i limitów ryzyka znajduje się w `config/`. Dane dostępowe brokera wyłącznie w `.env`, nigdy w repozytorium.

Środowisko docelowe to Raspberry Pi - klucze zostają na własnym sprzęcie. Silnik backtestu (vectorbt/numba) jest zależnością wyłącznie deweloperską i nie wchodzi do środowiska produkcyjnego.

---

## Przykładowy output

Przebieg pojedynczej rodziny strategii (trend: przecięcie EMA + filtr ADX) na pełnym uniwersum, parametry podręcznikowe, bez optymalizacji:

```
Uniwersum: 11 ETF | timeframe: 1d | kapitał: 100,000 | sizing: equal_weight (1/N)
Zakres: 2008-01-02 .. 2026-07-31

metryka       | strategia | buy&hold
--------------+-----------+---------
total_return  | 0.212     | 2.900
cagr          | 0.010     | 0.076
sharpe        | 0.491     | 0.616
sortino       | 0.688     | 0.855
max_drawdown  | -0.041    | -0.248
calmar        | 0.255     | 0.306
profit_factor | 2.272     | n/d
expectancy    | 390.477   | n/d
num_trades    | 32.000    | 0.000
```

```
Transakcje: 32 zamkniętych (suma PnL: 12495.27), 5 otwartych (niezrealizowany PnL: 8690.54)

symbol | status | wejście    | wyjście    | cena wej. | cena wyj. | qty       | pnl
-------+--------+------------+------------+-----------+-----------+-----------+---------
IBTM.L | Closed | 2014-08-29 | 2017-07-21 | 87.12     | 119.73    | 104.4497  | 3403.75
CSPX.L | Closed | 2016-04-06 | 2018-12-13 | 192.05    | 260.35    | 47.3830   | 3234.14
EIMI.L | Closed | 2019-11-04 | 2020-03-16 | 28.77     | 22.59     | 316.3156  | -1957.26
IWDA.L | Closed | 2020-06-25 | 2022-03-11 | 58.68     | 79.50     | 155.0820  | 3227.09
IBTS.L | Closed | 2023-10-04 | 2024-09-24 | 93.59     | 90.24     | 97.2315   | -328.21
IWDA.L | Open   | 2025-05-06 | 2026-07-31 | 108.23    | 142.93    | 84.0817   | 2916.79
CSPX.L | Open   | 2025-05-19 | 2026-07-31 | 627.69    | 800.53    | 14.4977   | 2504.82
```

Niska ekspozycja (kapitał przez większość czasu leży w gotówce) to własność placeholdera wielkości pozycji, nie strategii - właściwy sizing powstaje na etapie 5.

---

## Architektura

```
trading-bot/
├── config/              # YAML: uniwersum, timeframe, limity ryzyka, koszty
├── data/                # DataProvider + cache (Parquet) + repair.py
├── indicators/          # czyste funkcje: df -> Series
├── strategies/          # BaseStrategy + implementacje + filtr reżimu
├── backtest/            # engine.py (wrapper na vectorbt), metrics.py, walk-forward
├── scripts/             # CLI: run_strategy.py
├── risk/                # sizing, limity, kill-switch          (etap 5)
├── execution/           # PaperBroker, IBKRBroker, scheduler   (etap 6)
├── monitoring/          # logi decyzji, raporty, alerty        (etap 7)
├── docs/                # roadmap.md (etapy z DoD), interfaces.md (kontrakty)
└── tests/
```

Katalogi oznaczone numerem etapu to zaplanowane warstwy - interfejsy są ustalone w `docs/interfaces.md`, implementacja powstaje w kolejnych etapach.

Przepływ sterowania jest jednokierunkowy:

```
DataProvider → Strategy → RiskManager → Broker
              (proponuje)  (dysponuje)   (wykonuje)
```

Strategia nie ma dostępu do rachunku i nie decyduje o wielkości pozycji - zwraca `Signal` z uzasadnieniem. Warstwa ryzyka zamienia go na `Order` albo odrzuca. Żadne zlecenie nie trafia do brokera z pominięciem tej ścieżki.

---

## Decyzje projektowe

<details>
<summary><b>Silnik backtestu: vectorbt zamiast backtesting.py</b></summary>

Twardym wymogiem był portfel 11 instrumentów ze wspólną gotówką. vectorbt ma to natywnie (`group_by` + `cash_sharing`); backtesting.py symuluje jeden instrument na przebieg. Dopisanie własnej warstwy współdzielonego kapitału oznaczałoby napisanie najbardziej błędogennej części backtestera samodzielnie - czyli unieważnienie sensu brania gotowego silnika.
</details>

<details>
<summary><b>Naprawa danych przy odczycie, cache zostaje surowy</b></summary>

Uszkodzone świece (artefakty zaokrągleń po korektach splitów i dywidend) są naprawiane w `get_ohlcv`, nie w pliku cache. Daje to pełną proweniencję danych źródłowych i jeden punkt przejścia dla wszystkich konsumentów. Naprawa jest przyczynowa - korzysta wyłącznie z wartości tej samej świecy, więc nie wprowadza look-ahead - a także deterministyczna i idempotentna. Poniżej progu tolerancji naprawia i zapisuje ślad; powyżej flaguje, zamiast maskować.
</details>

<details>
<summary><b>Niemożliwe stany rzucają wyjątek w miejscu wykrycia</b></summary>

Zamiast zwracać `None`, `NaN` albo wartość-wytrych. Powód jest praktyczny: `NaN > 1.2` daje `False` bez ostrzeżenia, więc bramka jakościowa „nie przechodzi", zamiast wybuchnąć. Dla systemu decydującego o pieniądzach to najgorszy możliwy tryb awarii - błąd, który wygląda jak wynik.
</details>

<details>
<summary><b>Unia kalendarzy zamiast przecięcia</b></summary>

Przecięcie kalendarzy 11 ETF-ów obcinało backtest do daty debiutu najmłodszego funduszu: 10 lat historii pozostałych szło do kosza, a rok 2020 wypadał z okien out-of-sample - czyli krach covidowy mógł być wyłącznie materiałem treningowym, nigdy egzaminem. Przy unii instrumenty wchodzą do portfela wtedy, gdy pojawiają się w danych, tak jak w prawdziwym portfelu.
</details>

<details>
<summary><b>Egzekucja czeka na następną sesję danego instrumentu</b></summary>

Sygnał z dnia N wykonuje się na otwarciu następnej istniejącej sesji *tego symbolu*, a nie następnego wiersza wspólnej siatki. Bez tego zlecenie trafiające na dzień bez notowań danego ETF-a znikało po cichu. Ceny nie są nigdy uzupełniane w przód na potrzeby egzekucji - wycena mark-to-market to co innego niż cena transakcji.
</details>

<details>
<summary><b>Zakaz wskaźników wolumenowych</b></summary>

Wolumen ETF-ów na LSE jest niewiarygodny: znaczna część obrotu idzie poza księgą zleceń, w danych są setki dni z zerem. OBV, VWAP i pochodne są wykluczone ze strategii - nie dlatego, że są słabe, tylko dlatego, że na tym rynku mierzą szum.
</details>

<details>
<summary><b>Rachunek Cash, zero dźwigni</b></summary>

Wymuszone po stronie brokera, nie tylko w kodzie - konto bez marginu nie pozwala na dźwignię niezależnie od tego, co zrobi bot. Konsekwencja dla egzekucji: środki ze sprzedaży są dostępne dopiero po rozliczeniu (T+1/T+2), a sprzedaże muszą być przetwarzane przed kupnami w tej samej sesji.
</details>

---

## Walidacja

Naiwny backtest domyślnie pozwala strategii kupować po cenach, których w momencie decyzji jeszcze nie znała, handlować bez kosztów i dobierać parametry na tych samych danych, na których jest potem oceniana. Trzy mechanizmy, wokół których zbudowany jest pipeline:

**Look-ahead bias.** Sygnał policzony na świecy N nie może korzystać z żadnej informacji z N+1 ani późniejszej. Dotyczy to nie tylko wskaźników, ale też transformacji danych (naprawa uszkodzonej świecy na podstawie sąsiednich dni to look-ahead) i egzekucji (wejście najwcześniej na otwarciu świecy N+1, nigdy po cenie zamknięcia dnia sygnału). Każdy wskaźnik i każda strategia mają test prefiksowy: wynik policzony na obciętej historii musi być identyczny z wynikiem z pełnej historii we wspólnym zakresie.

**Koszty.** Przy minimalnej prowizji brokera bindującej na każdym realistycznym zleceniu, spreadzie i poślizgu, strategia z dodatnim wynikiem brutto potrafi być trwale stratna netto. Koszty są w modelu od pierwszej wersji silnika, a strategia musi przeżyć test przy 0.5×, 1× i 2× założonych kosztów.

**Walidacja czasowa.** Ocena systemu pochodzi wyłącznie z walk-forwardu (rolling: 3 lata treningu → 1 rok testu, krok roczny), a metryki liczone są ze sklejonych okien out-of-sample. Okno testowe każdego folda nie brało udziału w doborze parametrów, które są w nim oceniane.

---

## Historia z vectorbt

*Cichy fallback i 7,3% różnicy w cenach wyjścia.*

Przy weryfikacji, czy `from_signals` przyjmuje stop-loss jako tablicę wartości per świeca - mechanizm potrzebny pod stopy oparte o ATR - wyszła rzecz, która zmieniła kształt publicznego API wrappera.

Pierwsze przejście: do silnika trafiła sama cena zamknięcia. Wyniki wyglądały poprawnie. Transakcje się wykonywały, ceny wyjścia były prawdopodobne. Dopiero porównanie faktycznej ceny wyjścia z teoretycznym poziomem stopu pokazało rozbieżności **sięgające 7,3%**, a jedna pozycja, która powinna zostać zamknięta w ciągu tygodnia, wisiała otwarta przez sześć lat.

Przyczyna: bez pełnego OHLC biblioteka wykrywa przebicie stopu wyłącznie po cenie zamknięcia, nie po minimum świecy. Nie rzuca wyjątku. Nie loguje ostrzeżenia. Po prostu przechodzi na gorszy model i zwraca liczby, które wyglądają wiarygodnie.

Po przekazaniu pełnego OHLC cena wyjścia zgadzała się dokładnie z `cena_wejścia × (1 − sl_stop)` w 9 z 11 zamkniętych transakcji, przy różnych wartościach stopu i różnych wejściach. Dwie pozostałe weszły w stop na luce cenowej i wypełniły się po cenie otwarcia - czyli realistycznie, tak jak zachowują się prawdziwe zlecenia stop.

Wniosek trafił do architektury, nie do notatek: wrapper w `backtest/engine.py` sam pobiera pełne OHLC z warstwy danych, a w publicznym interfejsie **nie istnieje ścieżka „podaj samo close"**. Tego błędu nie da się już popełnić, bo nie da się go wyrazić.

---

## Znane pułapki

Lista utrzymywana na bieżąco i sprawdzana przy każdym przeglądzie kodu. Większość pozycji trafiła tu po tym, jak coś cicho popsuła.

| Pułapka | Dlaczego boli |
|---|---|
| Look-ahead bias | Sygnał na świecy N nie widzi danych z N+1; wejście najwcześniej na open N+1. Dotyczy też transformacji danych. |
| Off-by-one na indeksach świec | Klasyk przy przesuwaniu sygnałów o jeden bar. |
| Brak modelowania kosztów | Minimalna prowizja, spread, poślizg - przy małym rachunku decydują o znaku wyniku. |
| Overfitting | Mało parametrów, walk-forward, test wrażliwości ±20%. |
| Survivorship bias | Uniwersum dobrane z dzisiejszej listy funduszy pomija te, które upadły. |
| Świece „H4" na ETF-ach | To nie są świece z rynku ciągłego - gapy sesyjne zmieniają zachowanie wskaźników. |
| `from_signals` bez pełnego OHLC | Cichy fallback: stopy wykrywane po close zamiast po low/high (→ [historia wyżej](#historia-z-vectorbt)). |
| Fill stopa na luce cenowej | Idzie po cenie otwarcia, nie po poziomie stopu - testy nie mogą asertować groszy na takich transakcjach. |
| `.shift()` na boolowskim DataFrame | dtype cicho ucieka do `object` → kryptyczny błąd typowania w numbie. |
| `NaN <= 0` zwraca `False` | Każdy guard oparty na porównaniu jest strukturalnie ślepy na NaN; predykat musi jawnie sprawdzać `isna()`. |
| NaN w metrykach | Propaguje bezgłośnie: `NaN > próg` daje `False`, więc bramka „nie przechodzi", zamiast rzucić błąd. |
| Auto-adjust w danych źródłowych | Nawarstwione korekty splitów i dywidend dają artefakty zaokrągleń na starych świecach (low > high o ułamek grosza); migracje funduszy potrafią zresetować historię u dostawcy. |

---

## Bramki przejścia

System nie przechodzi dalej, dopóki nie spełni kryteriów zapisanych **przed** rozpoczęciem testów. Progi są nieprzesuwalne - to zabezpieczenie przed racjonalizowaniem słabych wyników po fakcie.

| Bramka | Przejście | Kryteria |
|:---:|---|---|
| **0** | backtest → paper | Sharpe OOS > 1,2 · max drawdown < 20% · min. 100 transakcji · walk-forward obejmujący 2020 i 2022 · odporność na ±20% zmiany parametrów · koszty wliczone · test look-ahead zielony |
| **1** | paper → live | min. 3 miesiące kalendarzowe paper tradingu · wyniki w rozkładzie z backtestu · zero ręcznych interwencji przez ostatnie 4 tygodnie · przetestowany kill-switch, restart po awarii i utrata łączności z otwartą pozycją |
| **2** | skalowanie | min. 3 miesiące live · rzeczywiste koszty zgodne z modelem · drawdown w normie · rewizja modelu prowizji przed zwiększeniem kapitału |

Zasada cofania jest zaimplementowana w kodzie, nie w postanowieniach: drawdown na żywym rachunku powyżej 15% zatrzymuje bota i cofa projekt do fazy analizy.

### Dlaczego repozytorium nie zawiera wyników strategii

Bramka 0 nie została jeszcze zaliczona. Liczby z backtestu przed pełnym walk-forwardem i testem wrażliwości nie znaczą nic - opisują przeszłość, na której dobrano parametry, a nie zdolność systemu do zarabiania w przyszłości. Publikowanie ich byłoby mylące, więc jedyny output w tym README to smoke-test pipeline'u na parametrach podręcznikowych, wprost oznaczony jako taki.

Wyniki pojawią się tutaj wtedy, gdy będą pochodzić ze sklejonych okien out-of-sample i przejdą komplet kryteriów Bramki 0.

---

## Status etapów

| Etap | Zakres | Status |
|:---:|---|---|
| 0 | Fundament, repozytorium, konfiguracja | ✅ `stage-0-fundament` |
| 1 | Warstwa danych, cache, walidacja | ✅ `stage-1-data` |
| 2 | Wskaźniki techniczne | ✅ `stage-2-indicators` |
| 3 | Backtester i metryki | ✅ `stage-3-backtest` |
| 4 | Strategie, walk-forward, sensitivity | 🔨 w trakcie |
| 5 | Zarządzanie ryzykiem | ⬜ zaplanowane |
| 6 | Egzekucja i integracja z brokerem | ⬜ zaplanowane |
| 7 | Monitoring i alerty | ⬜ zaplanowane |
| 8 | Paper trading (min. 3 miesiące) | ⬜ zaplanowane |

Wskaźniki i metryki są pisane ręcznie, nie brane z gotowych bibliotek - biblioteka referencyjna służy wyłącznie jako weryfikacja w testach (`|różnica| < 1e-6`). To świadomy wybór: system, który ma sam decydować o pieniądzach, nie powinien zawierać modułów, których autor nie rozumie linijka po linijce.

---

## Testy

```bash
uv run pytest
```

Zestaw testów jest uruchamiany w CI przy każdym pushu (badge na górze). Obowiązkowe kategorie:

- test prefiksowy (brak look-ahead) dla każdego wskaźnika i każdej strategii,
- weryfikacja wskaźników wobec implementacji referencyjnej,
- kontrakt egzekucji: sygnał N → otwarcie N+1, zachowanie na lukach w danych,
- guardy warstwy danych: uszkodzone świece, NaN, bary bez sesji,
- zgodność backtestu buy & hold z rzeczywistością co do grosza.

---

## Licencja

MIT - patrz [LICENSE](LICENSE).

## Disclaimer

Projekt edukacyjny i badawczy. Nie stanowi porady inwestycyjnej ani rekomendacji. Kod udostępniony bez gwarancji - handel instrumentami finansowymi wiąże się z ryzykiem utraty kapitału. Używasz na własną odpowiedzialność.