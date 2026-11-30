# C06 — Assessment Form (CZ)

## Projekt

```text
Hodnotící tým:       VoltBook - Jan Staněk, Dominik Volný, Šimon Exner
Hodnocený tým:       ParkingCrew (RomanGregor, Ondra-lab, Kirisok, olehkulcyckyj)
Projekt:             ParkingReservations — rezervace parkovacích míst
                     (Python 3.12+ jen standardní knihovna, SQLite, tkinter GUI)
                     https://github.com/RomanGregor/ParkingReservations
Assessed commit/tag: tag c06-baseline = main = a238f54
                     (merge f5daa75 „C04 quality measurement and C06 pre-assessment fixes“)
Datum:               2026-10-25
```

Převzetí projektu (krok 0 zadání C06):

| Položka | Hodnota |
|---|---|
| How to build | nic, jen standardní knihovna Pythonu (README „Stack“) |
| How to run | `python3 run.py` (README „Run“) |
| How to run tests | `PYTHONPATH=src python3 -m unittest discover -s tests -v` |
| C02 artefakty | `docs/specification.md`, `docs/evidence-and-evolution.md` „Evidence C02“ |
| C03 artefakty | `docs/architecture-and-decisions.md` „C03 — Architektura“, `docs/evidence-and-evolution.md` „C03 — Architecture Evidence“ |
| C04 evidence | `docs/evidence-and-evolution.md` „C04 — Quality & Measurement“, `measurements/confirm_latency.py`, D4 v `docs/architecture-and-decisions.md` |
| C05 artefakty | `docs/architecture-and-decisions.md` „C05 Detailed Design“ (DD-1..DD-9), `tests/test_detailed_design.py`, `docs/evidence-and-evolution.md` „C05 — Detailed Design Evidence“ |
| Prostředí hodnocení | Windows 11, Python 3.14.7, SQLite 3.50.4, Git Bash |

## Stavy

`YES / PARTLY / NO / N/A`

Každý řádek musí obsahovat Evidence.

## Baseline

| ID | Odpověď | Evidence / komentář |
|---|---|---|
| B1 Stejná identifikovaná baseline pro docs/code/tests | YES | `git ls-remote`: `refs/tags/c06-baseline` → `a238f54` = `refs/heads/main`. `diff -rq` hodnoceného ZIP proti klonu na `a238f54`: žádný rozdíl. Všech 12 commitů citovaných v evidenci (`7f21516`, `3aa3a47`, `569e723`, `bb72a77`, `1ab853e`, `3af6de7`, `2764ac8`, `a2f10de`, `bbe817b`, `91a9ed1`, `29d9382`, `5ba2b09`) existuje a jsou předky `main`; tagy `c03`, `c05` existují. Drobnost: evidence C04 (`evidence-and-evolution.md:213`) neuvádí hash („v tomto commitu“ = `f5daa75`) a poslední uvedený počet testů je 76 (C05), baseline jich má 78. |
| B2 Relevantní produkt nebo testy lze spustit | YES | `PYTHONPATH=src python -m unittest discover -s tests` → `Ran 78 tests in 1.216s — OK`. `measurements/confirm_latency.py --history 1000 10000` doběhl (výsledky u C04). GUI `App` (`gui.py`) se nad `ReservationService` sestaví (použito při ověření F2). Pozn.: README uvádí jen bash syntaxi (`PYTHONPATH=… python3`); variantu pro PowerShell má jen evidence C05 (`evidence-and-evolution.md:360-361`). |

## C02 — Engineering Specification

Vybraná operace: **OP-03 Confirm Reservation** (v0.1 + revize v0.2 pro místa se schválením)  
Vybraný business rule / invariant: **BR-02 Exkluzivní místo** (včetně REQ-04, souběh)

| ID | Odpověď | Evidence / komentář |
|---|---|---|
| R1 Operation: input + precondition + postcondition/state | YES | `docs/specification.md:137-192` (OP-03): vstup = rezervace `X` (`reservation_id`); předpoklady: `X` existuje a je `DRAFT`; po úspěchu `X` = `CONFIRMED` a blokuje místo; změna stavu `DRAFT → CONFIRMED`; chybové výsledky (není `DRAFT`, `now >= start`, kolize) nechávají stav beze změny; tabulka příkladů ověření včetně hranice `now == start`. Revize v0.2 `specification.md:411-426`: na místě s `requires_approval` `DRAFT → PENDING_APPROVAL` bez kontroly kolize. |
| R2 Business rule/invariant je jednoznačný | YES | `specification.md:23-24` BR-02 + BR-01 `:19-21`. Vlastními slovy: v žádném uloženém stavu nesmí mít jedno místo dvě `CONFIRMED` rezervace, jejichž intervaly `[start, end)` mají společný okamžik. Navazující rezervace (`a.end == b.start`) jsou povolené. Místo blokuje jen `CONFIRMED`, ne `DRAFT`, `PENDING_APPROVAL`, `REJECTED`, `EXPIRED` ani `CANCELLED`. Platí i při souběžném potvrzení/schválení (REQ-04 `:148`, REQ-06). |
| R3 Operation/rule je konzistentní se state modelem | YES | Statechart v0.2 `specification.md:542-556`: `DRAFT → CONFIRMED [bez schválení, now < start, bez kolize]`, `DRAFT → PENDING_APPROVAL [se schválením, now < start]`, `PENDING_APPROVAL → CONFIRMED [approve, bez kolize]`. Do `CONFIRMED` vedou jen dva přechody a oba mají strážní podmínku BR-02. Text OP-03/OP-05, diagram aktivit v0.2 a tabulka „Kontrola konzistence — v0.2“ (`:582-591`) se shodují. Rozpor nenalezen. |
| R4 Implementace odpovídá specifikované semantics | YES | `service.py:258-261` `confirm` → `_transition` `:284-294` (`transaction()` = `BEGIN IMMEDIATE` v `repository.py:56` → `get` → `for_place` → pravidlo → `save` → `COMMIT` → notifikace jen při změně stavu) → `domain.py:135-150`: kontrola `DRAFT` (`:143`) → `_require_not_started` `now >= start` (`:119-121`) → větev `requires_approval` (`:146-148`) → `_require_no_conflict` (`:124-132`) → `evaluate_availability` filtruje `id != exclude_id ∧ stejné místo ∧ CONFIRMED ∧ overlaps_interval` (`:100-107`), `overlaps_interval` = `self.start < end and start < self.end` (`:54-56`), tedy `[start, end)`. Odpovídá OP-03, BR-01 i BR-02. |
| R5 Existuje vhodná verification evidence | YES | `tests/test_domain.py:69` `OP03ConfirmReservation` (překryv → zůstává `DRAFT`, navazující → `CONFIRMED`, hranice `now == start`, místo se schválením); `tests/test_detailed_design.py:150` `DTConfirm` (DT-C1..C6); REQ-04 `tests/test_concurrency.py:100-111`: dvě vlákna, dvě spojení nad jedním SQLite souborem, okno 0,2 s mezi kontrolou a zápisem, assert právě jedna `CONFIRMED`. Že testy claim skutečně ověřují, jsme potvrdili mutací (F3): bez zámku selžou. |

## C03 — Architecture

Vybraná responsibility: **R2** — vyhodnotit kolizi a zachovat BR-02 i při souběhu (čtení, kontrola a zápis jako jeden nedělitelný krok, hranice transakce)  
Vybraná interaction: **H1** — Approve `X` Facility managerem, `alt` větev kolize (`Y` mezitím schválila jiná instance)  
Vybrané ADR/decision: **ADR-04** — přechody stavu `Reservation` a hranici transakce vlastní Reservation Management (`ReservationService`)

| ID | Odpověď | Evidence / komentář |
|---|---|---|
| A1 Responsibility + owner jsou explicitní | YES | `architecture-and-decisions.md:166` (C2, R2, „jeden vlastník: ano“) a tabulka přidělení v G2 `:343`: owner = Reservation Management, který určuje hranici transakce; Reservation Store dává jen mechanismus `transaction()`. G3 `:370-372` přiřazuje oba přechody do `CONFIRMED` stejnému ownerovi. |
| A2 Skutečný code ownership odpovídá architektuře | YES | Hranice transakce je jen ve službě: `service.py:285` (`with self._repo.transaction()` v `_transition`, od `f5daa75` i `create` `:254`). Rozhodnutí o kolizi je v `domain.py` (`_require_no_conflict`, `evaluate_availability`). `repository.py:44-64` pravidla nepřijímá (AS-IS `apply(id, callback)` je odstraněné). GUI volá jen službu (`gui.py:122-144`). Spustili jsme `test_architecture.violations()`: baseline `[]`, AS-IS `bb72a77` 7 porušení, což se shoduje s tvrzením L2 (`:616-619`). |
| A3 Dynamic interaction odpovídá skutečnému call path | YES | H1 `:435-449` vs. kód: `App.approve` (`gui.py:128-132`) → `ReservationService.approve` (`service.py:263-265`) → `_transition` (`:284-294`): `BEGIN IMMEDIATE` (`repository.py:56`) → `get` + `for_place` → `domain.approve` (`domain.py:153-161`). Bez kolize: `save` + `COMMIT` → `_notify` po commitu (`service.py:292-300`). Při kolizi: `RuleViolation` → `ROLLBACK` (`repository.py:61-63`) a žádná notifikace. Pořadí zpráv i `alt` větev odpovídají. Test: `test_service.py:76` `test_approve_with_conflict_is_rolled_back_and_not_notified`. |
| A4 ADR/decision odpovídá současné implementaci | YES | ADR-04 `:252-298`. Všechny 4 body rozhodnutí jsou v kódu vidět: (1) přechody jen přes službu: `gui.py` importuje z `domain` jen datové typy, hlídá `tests/test_architecture.py`; (2) transakce = jedna metoda služby: `service.py:284-294`; (3) notifikace po commitu, best-effort: `service.py:292-300`, test `test_service.py:90` `test_failing_notification_does_not_undo_the_approval`; (4) vypršení spouští klient přes `expire_due()`: `gui.py:86-94`. ADR je po C04 aktualizované (spouštěč `:298`). Související nesoulad rozhodnutí D4 (C04) viz F2. |

## C04 — Quality & Measurement

Quality concern: časové chování (ISO 25010 *time behaviour*) operace Confirm pod zámkem celé SQLite databáze (ADR-04) s rostoucí historií místa (`evidence-and-evolution.md:216-222`)  
Criterion: **QC-1** p95 `ReservationService.confirm` ≤ 100 ms (1 instance, 10 000 rezervací/místo, 200 potvrzení); **QC-2** 0 chyb zámku ze 400 potvrzení (2 instance × 200 v řadě, 10 000 rezervací/místo) (`:238-239`)

| ID | Odpověď | Evidence / komentář |
|---|---|---|
| Q1 Criterion je skutečně evaluable | YES | Obě kritéria mají měřenou veličinu, hranici i kontext a dají jednoznačné ano/ne (QC-1: p95 ≤ 100 ms; QC-2: počet chyb = 0). Hranice jsou zdůvodněné: Nielsen 0,1 s a `LOCK_TIMEOUT` 5 s (`repository.py:20`). Pozn.: zdůvodnění QC-1 mluví o odezvě vnímané uživatelem, kritérium ale měří jen volání služby bez obnovení GUI. Je to vědomé zúžení, ne chyba. |
| Q2 Measurement měří criterion ve správném contextu | PARTLY | QC-1 je měřené tak, jak je deklarované (`confirm_latency.py:94-97`, 200 solo potvrzení, 10 000/místo). QC-2 ne: skript pouští 2 × `runs // 2` = **2 × 100** souběžných potvrzení (`:105`) ve **dvou vláknech jednoho procesu** (`:110`). Deklarováno je 2 × 200 ve dvou instancích, a podle G4 (`architecture-and-decisions.md:384-398`) jsou instance samostatné procesy. Do jmenovatele „ze 400“ skript přičítá 200 solo potvrzení, která na zámek čekat nemohou (`:124-125`). Viz F1. Týmový skript jsme zopakovali na Windows: QC-1 p95 94,7 ms (splněno), QC-2 1 chyba. |
| Q3 Decision odpovídá výsledku měření | PARTLY | Směr rozhodnutí D4 (`architecture-and-decisions.md:42-49`, evidence `:283-297`) měření odpovídá: index nepomáhá, QC-1 platí, QC-2 při 10 000/místo neplatí. Neodpovídá ale kvantifikace, o kterou se opírá přijetí nesplněného QC-2 a spouštěč „> 1 000/místo“: „1 ze 400“ je ve skutečnosti 1 chyba z 200 souběžných potvrzení a „do 1 000 platí“ znamená 0 chyb z 200 v jednom běhu. S deklarovanou zátěží jsme naměřili 2–3 chyby ze 400 (F1). Část rozhodnutí „GUI ukáže try again“ neplatí pro zápis vypršení (F2). |

## C05 — Detailed Design & Unit Verification

Vybraná software unit: **Availability & Confirmation decision** uvnitř Reservation Management (`domain.py`: `evaluate_availability`, `is_available`, `Reservation.overlaps(_interval)`, `confirm`, `approve`, `_require_not_started`, `_require_no_conflict`), DD-1 `architecture-and-decisions.md:643-683`

| ID | Odpověď | Evidence / komentář |
|---|---|---|
| D1 Design intent je explicitní a pochopitelný | YES | DD-2 odpovědnosti DR-1..DR-12 (`:685-704`), DD-3 ownership (`:706-723`), DD-4 kontrakty s Pre/Post/Failures a pořadím chyb (`:725-822`), DD-5 class diagram (`:824-897`), DD-6 sekvence (`:899-972`), DD-7 karty operací (`:974-986`), DD-8 pseudokód a rozhodovací tabulky DT-A1..A12, DT-C1..C6, DT-P1..P4 (`:988-1103`), DD-9 rozhodnutí ponechaná kódu. Z návrhu je jasné, jak jednotka rozhoduje. |
| D2 DD odpovídá skutečné implementaci | YES | `domain.py:89-107` odpovídá pseudokódu DD-8: `INVALID_INTERVAL` před průchodem, filtry `exclude_id` / místo / `CONFIRMED`, pořadí kolizí podle `existing`. `confirm` (`:135-150`) a `approve` (`:153-161`) kontrolují v pořadí stav → čas → schválení → kolize jako DD-8. `AvailabilityResult` je frozen dataclass s `outcome` a `conflicts` (`:67-70`) jako DD-4/DD-5. Chybové hlášky obsahují stav, „already started“ nebo id kolizí podle DD-4. Nesoulad nenalezen. |
| D3 Unit/component tests jsou odvoditelné z DD | YES | `tests/test_detailed_design.py`: každý test nese ve jménu DD prvek (DT-A\*, DT-C\*, DT-P\*, DD4, DR2), mapovací tabulka je v `evidence-and-evolution.md:328-356`. Drobná mezera: zadání C05 chtělo u ≥ 2 testů vysvětlit „Selected level / Why this level / What design decision“. V evidenci je jen sloupec „Úroveň“ a obecná definice úrovní (`:324-326`). |
| D4 Relevantní branches/boundaries/states/failures jsou ověřeny | YES | Hranice BR-01 (navazuje zleva/zprava, DT-A1/A2), všechny polohy intervalů (DT-A3..A6 a mřížka 100 dvojic), stavy (DT-A8, všech 5 neblokujících), filtry (DT-A7, DT-A9), selhání (DT-A11 neplatný interval, DD-4 naive datetime → `TypeError`), časová hranice `now == start` (DT-C5, DT-P3), pořadí kontrol (DT-C6, DT-P4), kolaborace se službou (4 component testy, `:286`). Mutační tabulka M1–M9 (`evidence-and-evolution.md:382-395`). Všech 36 testů v našem běhu prošlo. |
| D5 Vybraný test má smysluplný oracle/expected result | YES | `DTAvailability.test_DD4_BR01_matches_a_shared_hour_on_a_grid` (`test_detailed_design.py:105`): expected se nepočítá vzorcem z kódu (`start < end and …`), ale nezávislým orákulem „intervaly sdílejí aspoň jeden hodinový slot“ pro všech 100 dvojic intervalů 8–12 h. Vychází přímo z BR-01 `[start, end)`. Podobně DT-A1/A2 (`AVAILABLE` pro navazující intervaly) odpovídají příkladům ověření OP-02 ve specifikaci (`specification.md:95-135`). |

## Candidate findings

### F1

```text
Source:
C04

Engineering claim:
QC-2 „0 potvrzení selže na zámku ze 400 (2 instance × 200 v řadě, 10 000 rezervací/místo)“;
výsledek „1 ze 400 v každém běhu → nesplněno; při ≤ 1 000/místo 0 chyb“
(docs/evidence-and-evolution.md:239, 261-269). Instance = samostatný proces
`python3 run.py` (G4, docs/architecture-and-decisions.md:384-398).

Expected:
Měření QC-2 spustí 2 instance × 200 souběžných potvrzení a chyby zámku počítá
z těchto 400 potvrzení.

Observed:
measurements/confirm_latency.py měří 200 solo potvrzení (:94-97) a 2 × runs // 2
= 2 × 100 souběžných potvrzení (:105) ve dvou vláknech jednoho procesu (:110-114).
`errors` i „confirmed 400/400“ sčítají solo i souběžná potvrzení (:124-125).
„1 ze 400“ je tedy 1 chyba z 200 souběžných potvrzení.

Evidence:
measurements/confirm_latency.py:94-125
docs/evidence-and-evolution.md:239, 249-269

Verification performed:
1) Dočasný skript (mimo repo) obalil `timed_confirms` a spustil `measure(100, 200)`:
   dávky [200, 100, 100] → solo 200, souběžných 2 × 100, skript hlásí 400/400.
2) Opakované měření s deklarovanou zátěží, 2 samostatné procesy × 200
   (Windows 11, Python 3.14.7, SQLite 3.50.4):
     1 000/místo:  0/400 chyb, p95 16 ms, max čekání 2,4 s
    10 000/místo:  3/400 chyb (p95 103 ms) a 2/400 chyb (p95 91 ms),
                   StoreBusy po 5,1–5,2 s
3) Týmový skript beze změny na stejném stroji: 10 000/místo → 1 chyba,
   solo p95 94,7 ms.

Result: VERIFIED FINDING
Měření neodpovídá deklarované zátěži a evidence uvádí zhruba poloviční míru chyb.
Závěr „QC-2 při 10 000/místo nesplněno“ platí i po opravě. Spouštěč „> 1 000/místo“
je podložený slabě: tým 0/200 v jednom běhu, náš běh 0/400, ale max čekání už 2,4 s z 5 s.
```

### F2

```text
Source:
C04 (rozhodnutí D4) / C03 (ADR-04)

Engineering claim:
„Selhání zámku je teď definovaný výsledek: transaction() vyhodí StoreBusy, nic se
nezměnilo a GUI ukáže ‚try again‘“ (docs/evidence-and-evolution.md:290-294);
D4: „every write … goes through transaction()“ (docs/architecture-and-decisions.md:46-48).

Expected:
Každý zápis spuštěný z GUI skončí při StoreBusy hláškou „Busy / try again“.

Observed:
Zápis vypršení `service.expire_due()` (service.py:275-282, každý přechod přes
`_transition` → `transaction()`) volá GUI v `refresh()` (gui.py:91-94) mimo
try/except. `_guard` volá `self.refresh()` až za blokem except (gui.py:77-84)
a `_tick` (gui.py:86-89) volá `refresh()` bez ošetření. StoreBusy tak uteče jako
neošetřená výjimka Tk callbacku: uživatel nedostane hlášku a tabulka se neobnoví,
i když jeho akce (např. Confirm) už proběhla.

Evidence:
src/parking/gui.py:77-94
src/parking/service.py:275-282
src/parking/repository.py:55-58
tests/test_concurrency.py:76-91 (pokrývá jen confirm, ne cestu vypršení)

Verification performed:
Dočasný skript (mimo repo): DB s jednou PENDING_APPROVAL po `start`, druhé
spojení drží `transaction()`, služba s `lock_timeout=0.1`.
1) `service.expire_due()` → StoreBusy('the reservation store is busy, try again').
2) `App(service)` (okno skryté), posun hodin služby za `start`,
   `app._guard(lambda: None)` (= libovolná úspěšná akce tlačítka) → StoreBusy
   propadne ven z `_guard` (refresh → expire_due → repository.transaction).

Result: VERIFIED FINDING
Dopad: nastane jen při existující propadlé PENDING_APPROVAL a čekání na zámek
> 5 s, tedy právě v kontextu QC-2. Data zůstanou konzistentní; chybí
definovaná reakce GUI, kterou rozhodnutí D4 slibuje.
```

### F3

```text
Source:
C02 / C05 (verification evidence pro REQ-04 a REQ-06)

Engineering claim:
„Bez atomického zápisu test prokazatelně selže“ (docs/specification.md:185-191);
„po odstranění BEGIN IMMEDIATE z transaction() selžou 3 ze 4“
(docs/architecture-and-decisions.md:601).

Expected:
Testy souběhu selžou, když chybí zámek nebo transakce.

Observed (kandidát):
SlowRepository zpomaluje jen `save` (tests/test_concurrency.py:30-33). Podezření,
že okno nemusí ležet mezi kontrolou a zápisem a test projde i bez zámku.

Evidence:
tests/test_concurrency.py:30-33, 100-135

Verification performed:
Dvě mutace v kopii src/ ve scratchpadu, spuštěn tests/test_concurrency.py z repa:
a) `BEGIN IMMEDIATE` → `BEGIN` (deferred):        4 z 5 testů FAIL
b) `_transition` bez `transaction()` (nullcontext): 3 FAIL + 1 ERROR z 5
Na nezměněném kódu 5/5 OK.

Result: REJECTED CANDIDATE
Testy REQ-04, REQ-06 i Cancel × Confirm chybějící zámek spolehlivě odhalí.
Tvrzení týmu platí (dnes je testů 5, protože C04 přidal test_lock_timeout_…).
```

## Owner disposition

Vyplní hodnocený tým (ParkingCrew) po předání findings.

| Finding | ACCEPTED / REJECTED / DEFERRED | Reason/evidence | Action / no-change |
|---|---|---|---|
| F1 | ACCEPTED | Nález potvrzujeme. `measurements/confirm_latency.py` pouští 2 × 100 souběžných potvrzení ve dvou vláknech jednoho procesu (`:105-114`) a do „ze 400“ počítá i 200 solo potvrzení (`:124-125`). Deklarovaná zátěž je 2 instance (procesy, G4) × 200. Hodnotitelé při ní naměřili 2–3 chyby ze 400. Závěr „QC-2 při 10 000/místo nesplněno“ platí dál, chybná je jen kvantifikace v evidenci a v D4. | Upravit skript: 2 samostatné procesy × 200 souběžných potvrzení, chyby počítat jen ze souběžných, solo běh (QC-1) vykazovat zvlášť. Přeměřit 1 000 i 10 000/místo a opravit čísla v `evidence-and-evolution.md:239, 249-269` a v D4 (`architecture-and-decisions.md:42-49`). Spouštěč „> 1 000/místo“ přehodnotit podle nového měření (max. čekání už 2,4 s z 5 s). |
| F2 | ACCEPTED | Chybu potvrzujeme. `refresh()` volá `service.expire_due()` (`gui.py:91-94`) mimo try/except: `_guard` volá `refresh()` až za blokem except (`:77-84`) a `_tick` (`:86-89`) ho neošetřuje vůbec. `StoreBusy` z `transaction()` tak propadne jako neošetřená výjimka Tk callbacku a hláška „try again“, kterou slibuje D4, se nezobrazí. Data zůstávají konzistentní. | Ošetřit `StoreBusy` i při `refresh()`/`expire_due()` v `_guard` i `_tick`: zobrazit „Busy / try again“, při ticku jen přeskočit vypršení do dalšího cyklu. Doplnit test cesty vypršení se zamčenou DB do `tests/test_concurrency.py` a upřesnit text D4 / evidence C04 (`evidence-and-evolution.md:290-294`). |
| F3 | — | REJECTED CANDIDATE, nic k rozhodnutí. Souhlasíme se zamítnutím: obě mutace (deferred `BEGIN`, `_transition` bez `transaction()`) testy souběhu odhalí. | no-change (jen při další úpravě dokumentace aktualizovat „3 ze 4“ na současných 5 testů, `architecture-and-decisions.md:601`) |
