# Zasady pracy

## Projekt
Autonomiczny bot tradingowy: ETF-y UCITS jako prawdziwe papiery (bez CFD, bez dźwigni), v1 long-only, strategie rule-based.
Timeframe jest PARAMETREM z config/settings.yaml (start: "1d") — nigdy nie hardcoduj interwału.

## Twarde zasady
- KONTRAKT SYGNAŁÓW: sygnał na świecy N używa WYŁĄCZNIE danych do świecy N włącznie; wejście najwcześniej na open świecy N+1. Logika sygnałów ma testy na look-ahead.
- Żadne zlecenie nie omija RiskManager.approve().
- docs/interfaces.md to źródło prawdy o interfejsach — zmiany wyłącznie za zgodą użytkownika.
- Sekrety tylko w .env — nigdy w kodzie, commitach ani logach.
- Commit po każdym logicznym kawałku, NIGDY nie kończyć sesji z niezacommitowaną pracą — niezacommitowane zmiany nie są chronione przez git i giną bezpowrotnie przy jakiejkolwiek operacji przepisującej historię (filter-repo, rebase), nawet gdy operacja dotyczy tylko metadanych (np. maila autora). Incydent: 2026-08-04, 6 plików WIP przepadło przy `git filter-repo --force` (zmiana maila w historii), odtwarzane ręcznie z pamięci.

## Zakazy
- push --force i przepisywanie historii gita
- dodawanie zależności bez pytania użytkownika
- zmiany wartości w config/settings.yaml i .env bez pytania
- rozpoczynanie kolejnego etapu bez wyraźnego polecenia

## Workflow
- Start sesji: przeczytaj status.md. Start etapu: przeczytaj sekcję bieżącego etapu w docs/roadmap.md.
- Każda funkcja z logiką = test pytest. Commit po każdym logicznym kawałku (funkcja+test). Konwencja: feat/fix/test/docs/chore.
- Po ukończeniu zadania odhacz checkbox w status.md.
- Python 3.12+, pełne type hints, krótkie docstringi po polsku.

## Styl
Odpowiadaj zwięźle. Podsumowania max 10 linii.
