# Evidence and evolution

# C01 Engineering Spike

Spike variant: **A – Persistence** (issue #1, PR from `spike/sqlite-persistence`).

Question / unknown:
Can a `Reservation` (with a `State` enum and timezone-aware `datetime`s) be
stored in SQLite and loaded back *identically* in a new connection, so that
the overlap rule can be evaluated against persisted data? SQLite has no
datetime or enum column type, so we were not sure the round trip is lossless.

What we did:
Wrote `src/parking/repository.py` (`ReservationRepository` with `save`,
`get`, `for_place`) and `tests/test_persistence_spike.py`, which saves a
confirmed reservation to a temporary `.db` file, closes the connection,
opens a fresh one, loads by id and compares with the original. A second test
confirms a new reservation against reservations loaded from the DB.

Run: `PYTHONPATH=src python3 -m unittest discover -s tests -v`

Observed result:
```
test_loaded_reservations_feed_the_overlap_rule ... ok
test_reservation_survives_round_trip ... ok
Ran 5 tests in 0.003s
OK
```
`datetime.isoformat()` / `datetime.fromisoformat()` preserves the UTC offset,
`loaded == original` holds (dataclass equality), and `State(row)` restores the
enum. Note: `end` is a reserved word in SQLite, so the column is quoted.

Decision / what changes because of the result:
- Times are stored as ISO-8601 strings in UTC (recorded as D3 in
  `docs/architecture-and-decisions.md`); no custom adapters needed.
- The overlap rule stays in the domain and takes loaded reservations as
  input; the repository does not duplicate the rule.
- SQLite is sufficient for the CP1 walking skeleton. The `Unknown` in the
  Project Frame (real load) stays open.

## Evidence C02: specifikace → běžící aplikace

Specifikace: `docs/specification.md`.

**Přijatá baseline:** Specification Baseline v0.2, schválená týmem.
- v0.1: OP-01..OP-04 a BR-01..BR-05.
- v0.2: změna „schvalovací proces“. Přidává stavy `PENDING_APPROVAL`,
  `REJECTED`, `EXPIRED` a operaci OP-05 Approve Reservation.

**Předvedené základní operace:** Create, Check Availability, Confirm, Cancel
a z v0.2 Approve/Reject. Doména je v `src/parking/domain.py`. Ovládá se
z tkinter GUI (`src/parking/gui.py`, `python run.py`), kde místo `VIP-01`
vyžaduje schválení.

**Skutečně provedené příklady ověření:** 32 automatických testů.
- 27 v `tests/test_domain.py`, rozdělených podle operací
  (`OP01CreateReservation`, `OP02CheckAvailability`,
  `OP03ConfirmReservation`, `OP04CancelReservation`,
  `OP05ApproveReservation` včetně Reject a Expire).
- 2 v `tests/test_persistence_spike.py` (C01 spike).
- 3 v `tests/test_concurrency.py`: REQ-04 (dvě souběžná konfliktní
  potvrzení), souběh Cancel × Confirm a operace nad neexistující rezervací.
  Běží nad skutečným SQLite souborem, dvě vlákna mají každé vlastní
  spojení.

Každá operace má aspoň jeden úspěšný a jeden negativní nebo hraniční
příklad. Vstupy odpovídají tabulkám „Příklady ověření“ ve specifikaci.

```
$ PYTHONPATH=src python3 -m unittest discover -s tests
................................
Ran 32 tests in 0.535s

OK
```

**Nalezený nesoulad a způsob vyřešení:** ve všech případech jsme opravili
implementaci podle specifikace.
- **Cancel bez časové hranice.** `cancel()` z C01 nekontrolovala čas.
  Specifikace (BR-03) stanoví `now < start`, proto přibyl parametr `now`.
  Chyběla tu hranice ve specifikaci z C01, ne záměr.
- **Confirm nerozlišoval místa.** `confirm()` neuměla rozlišit místa se
  schválením, proto dostala parametr `place` (OP-03 v0.2).
- **Create přijímal začátek v minulosti.** `create_reservation()` přijala
  i `start` v minulosti, proto přibylo pravidlo BR-05
  (`start >= now + 1 h`). Výchozí interval v GUI byl pevně „dnes
  08:00–10:00“, což od 7:00 BR-05 porušuje. Nově je výchozí interval
  `now + 2 h` až `now + 4 h`.
- **Rozhodnutí po začátku rezervace.** Při revizi specifikace vyšlo najevo,
  že `confirm()`, `approve()` a `reject()` nekontrolují čas. Šlo tak
  potvrdit rezervaci zpětně nebo schválit žádost, která už měla vypršet
  (REQ-08). Všechny tři teď vyžadují `now < start`. Testy
  `test_cannot_confirm_after_start` a
  `test_cannot_approve_or_reject_after_start` ověřují hranici
  `now == start`.
- **REQ-04 přijatý, ale nesplněný.** Specifikace vedla REQ-04 jako
  přijatý požadavek a zároveň jako TBD, protože aplikace kolizi
  zkontrolovala a zapsala ve dvou krocích. Chyba byla v implementaci, ne
  v požadavku: dvojí rezervace místa je přesně to, čemu má systém
  zabránit. Všechny změny stavu teď jdou přes
  `ReservationRepository.apply()`, které čtení, kontrolu i zápis provede
  pod jedním zámkem pro zápis. Test v `tests/test_concurrency.py` bez
  zámku prokazatelně selže (obě rezervace `CONFIRMED`, resp. zrušená
  rezervace přepsaná na `CONFIRMED`) a se zámkem projde.
- **Neplatný interval v Check Availability.** `is_available()` pro
  `end <= start` odpovídala „available“. Nově dotaz zamítne
  (`test_invalid_interval_is_rejected`).

**Shrnutí dopadu změny:** viz změnová karta a „Dopad změny C02“ ve
specifikaci.
- Dotčené: REQ-03 (Confirm se větví podle místa), REQ-05 a BR-03 (zrušit
  jde i `PENDING_APPROVAL`).
- Nedotčené: REQ-01, REQ-02, REQ-04, BR-01, BR-02, BR-04, BR-05.
- Nová operace OP-05 Approve/Reject pro existujícího aktéra Facility
  manager.

**Zbývající předpoklad / neznámá:**
- Přihlášení Drivera, role Facility managera a seznam míst řeší zatím GUI
  (pevný seznam míst). Doména role nerozlišuje. Patří to do architektury
  v C03.
- Lhůta pro schválení končí na `start` rezervace. Jestli má být kratší,
  zadání neurčuje (TBD u OP-05).

**Architektonické drivery přenesené do C03:**
- **AD-01:** atomické potvrzení a schválení (REQ-04, REQ-06). Aplikace je
  teď splňuje zámkem celé SQLite databáze. Pro C03 zůstává, kde má ležet
  hranice transakce a jestli zámek celé databáze vydrží víc klientů.
- **AD-02:** schvalování a vypršení v čase. Vypršení se teď kontroluje jen
  při obnovení GUI. Chybí časovač a napojení na Notification Service z C01.

**Commit / tag aplikace:** větev `c02-specification` (commity jsou v historii
`main`), aplikace odpovídající
baseline v0.2 je commit `3aa3a47` (doména `569e723`). Navazuje na `7f21516`
z C01.

## C03 — Architecture Evidence

Podrobnosti ke všem bodům jsou v `docs/architecture-and-decisions.md`,
sekce „C03 — Architektura“.

**Baseline:** v0.2

**Part A:** AS-IS nad commitem `bb72a77`. Use-casy skládá GUI (F1),
atomičnost drží `repository.apply` jen při správném použití (F2), katalog
míst je v GUI (F3), vypršení jen při obnovení (F4), notifikace chybí (F5),
role se nerozlišují (F6).

**Drivers:** AD-01 atomické Confirm/Approve (BR-02, REQ-04, REQ-06), AD-02
odložené schválení a vypršení (REQ-06..08), AD-03 selhání Notification
Service, AD-04 druhý klient v CP1 (HTTP).

**Decision question:** Kde má být vlastněno provádění přechodů stavu
`Reservation` včetně hranice transakce, aby BR-02 a statechart v0.2 platily
stejně pro každého klienta i při odloženém schválení?

**Alternatives:** A — klient skládá use-case a volá `repository.apply`;
B — aplikační služba `ReservationService` je jediný vstup pro přechody.
(C — trigger v DB — zavržena v E1.)

**Scenario walkthrough:** Confirm na `VIP-01` → `PENDING_APPROVAL` → konec
požadavku → souběžné Approve dvou překrývajících se žádostí ve dvou
instancích, uplynutí `start`, výpadek notifikace. Obě varianty fungují,
A jen pokud každý klient použije `apply` správně.

**ADR:** ADR-04 — rozhodnuto B. Negativní důsledky: další vrstva, riziko
přerostlé služby, zámek celé DB, vypršení jen s běžící instancí, notifikace
bez opakování.

**Views:**
- domain class — C1
- context — G1
- static architecture — G2 (5 prvků, přidělení R1–R8)
- state ownership — G3 (9 přechodů, vše Reservation Management)
- runtime/deployment — G4 (1 deployable, N instancí, 1 SQLite soubor)
- design sequence — H1 (Confirm → později Approve, `alt` kolize)
- focused design class — H2 (9 tříd/rozhraní)

**Cross-view issues found/resolved:** 3, opraveny v dokumentech před
změnou kódu: operace `list` v G2 bez vlastníka v H2; vlastník selhání
notifikace v G2 proti ADR-04; rozsah notifikací v G1/C2 proti H1.

**AS-IS → TO-BE delta:** 7× CHANGE (use-casy, hranice transakce, katalog
míst, `now`, vypršení, notifikace, testy souběhu), 2× KEEP (zámek SQLite,
`domain.py`), 2× VERIFY (pravidlo závislostí, doména bez I/O → L2).

**Implementation changes:** commit `1ab853e`. Nové `service.py`,
`places.py`, `notification.py`; `repository.apply` → `transaction()`; GUI
volá jen službu a kontroluje vypršení každou minutu.

**Behaviour verification:** 40 testů OK (27 domain, 2 spike, 4 souběh,
6 služba, 1 architektura). Patří k nim úspěšná cesta, kolize při Approve,
výpadek notifikace, vypršení a souběžné Approve. Mutace bez zámku shodí
3 testy souběhu. Scénář je projitý i v běžícím GUI (řízeném skriptem přes jeho tlačítka).

**Architecture conformance rule + result:** Stav `Reservation` mění jen
Reservation Management. `tests/test_architecture.py` (AST): TO-BE OK,
AS-IS `bb72a77` 7 porušení, mutace v GUI zachycena.

**Remaining uncertainty / risk:**
- vypršení i notifikace běží jen, když běží aspoň jedna instance aplikace;
- notifikace je jen `LogNotifier` bez opakování; při výpadku se ztratí;
- zámek celé SQLite DB řadí všechny zápisy. Při serverové DB otevřít ADR-04;
- role (Driver × Facility manager) se neověřují (F6);
- architektonický test nepozná volání pravidla přes alias importu
  (`import parking.domain as d`).

**Commit/tag:** větev `c03-architecture`, implementace `1ab853e`,
architektonický test `3af6de7`, tag `c03` na commitu s touto
evidencí.

## C04 — Quality & Measurement

Doplněno 2026-10-24 před C06, tedy po C05 (commit `f5daa75`). Po nálezu
C06 F1 přeměřeno v C07 se správnou zátěží QC-2, viz „Přeměření v C07“
níže; výsledek, rozhodnutí a spouštěč níže platí podle přeměření.

**Quality concern:** časové chování (ISO 25010 *performance efficiency /
time behaviour*) operace Confirm. ADR-04 řadí všechny zápisy přes zámek
celé SQLite (`BEGIN IMMEDIATE`). Uvnitř zámku `for_place` načte a
`evaluate_availability` projde všechny rezervace místa včetně historie
(riziko C05 „Lineární průchod uvnitř zámku“). Doba Confirm je tedy
i doba, po kterou čeká druhá instance (G4). Pokud čeká déle než timeout
zámku, její operace selže.

**Deklarovaný kontext:**
- 5 míst z `PlaceCatalog`, jeden soubor `parking.db` na lokálním disku;
- historie: **10 000 minulých rezervací na místo** (50 000 řádků). Je to
  předpoklad, ne data (Unknown z C01): nejvýš 4 rezervace na místo a den
  včetně nikdy nepotvrzených `DRAFT` ≈ 1 000 za rok, tedy zhruba 10 let
  bez úklidu. Stavy historie jsou smíšené (`CONFIRMED`, `CANCELLED`,
  `DRAFT`, `EXPIRED`);
- 1 instance (QC-1) a 2 instance, které potvrzují souběžně bez pauzy
  (QC-2). QC-2 je zátěžový horní odhad, ne běžné klikání v GUI.

**Evaluable criteria:**

| ID | Criterion | Zdroj hranice |
|---|---|---|
| QC-1 | p95 doby `ReservationService.confirm` ≤ **100 ms** pro 1 instanci a 10 000 rezervací/místo (200 potvrzení) | 0,1 s je hranice, kdy uživatel vnímá odezvu jako okamžitou (J. Nielsen, *Response Times: The 3 Important Limits*). Stejně dlouho čeká druhá instance na zámek. |
| QC-2 | **0** potvrzení selže na zámku ze 400 (2 instance × 200 v řadě, 10 000 rezervací/místo) | timeout zámku 5 s (výchozí `sqlite3.connect`, `LOCK_TIMEOUT` v `repository.py`). Kdo čeká déle, operace selže. |

**Measurement:** `measurements/confirm_latency.py` (jen standardní
knihovna). Pro každou velikost historie vytvoří nový SQLite soubor, naplní
historii a měří `perf_counter` kolem `service.confirm` na nových `DRAFT`.
Notifier nic nedělá, takže čas je čtení, pravidlo, zápis a `COMMIT`
v zámku, u 2 instancí navíc čekání na zámek. Volba `--index` měří
alternativu s indexem na `place_id` (jen v testovací DB).

Původní měření (`f5daa75`, Linux). **Neodpovídá QC-2 (C06 F1):** sloupec
„2-inst“ byl 2 × 100 potvrzení ve dvou vláknech jednoho procesu a „lock
errors“ i „confirmed“ počítaly i 200 solo potvrzení. Platí jen sloupce solo
(QC-1).

```
$ PYTHONPATH=src python3 measurements/confirm_latency.py --history 100 1000 10000 50000
Python 3.12.3, SQLite 3.45.1, Linux x86_64, 16 CPUs; runs=200, index on place_id: no
history/place  rows   solo p50  solo p95  solo max  2-inst p95  2-inst max  lock errors  confirmed
          100    500    5.62 ms   6.97 ms   7.66 ms     8.99 ms   737.24 ms            0  400/400
         1000   5000   11.19 ms  12.60 ms  17.98 ms    13.92 ms  1143.71 ms            0  400/400
        10000  50000   70.83 ms  80.33 ms  96.50 ms    80.97 ms  2705.80 ms            1  399/400
        50000  250000  140.86 ms 375.42 ms 411.69 ms   381.13 ms  3579.79 ms            3  397/400

$ PYTHONPATH=src python3 measurements/confirm_latency.py --index --history 10000
        10000  50000   66.61 ms  72.89 ms  81.02 ms    77.58 ms  2209.65 ms            1  399/400
```

Řádek 10 000 bez indexu je opakovaný 4× (p95 solo 78–80 ms, vždy 1 chyba
zámku). Chyba je `database is locked` po 5,0 s.

### Přeměření v C07 (C06 F1)

Skript od `ffb9c70` spouští pro QC-2 dva samostatné procesy (každý vlastní
spojení, jako dvě instance v G4), každý vytvoří a pak současně potvrzuje
200 `DRAFT`. Chyby zámku se počítají jen z těchto 400 souběžných potvrzení,
solo běh (QC-1) je zvlášť. Měřeno 2026-10-26 na Windows (lokální SSD).

```
$ PYTHONPATH=src python measurements/confirm_latency.py
Python 3.14.3, SQLite 3.50.4, Windows AMD64, 8 CPUs; runs=200, index on place_id: no
solo = 1 instance x 200 (QC-1); 2-proc = 2 processes x 200 at the same time (QC-2); 2-proc max = longest successful confirm incl. waiting for the lock
history/place  rows    solo p50   solo p95   solo max  2-proc p95  2-proc max  lock errors  confirmed
          100     500    5.16 ms    6.10 ms    7.07 ms     9.89 ms  1643.92 ms        0/400  600/600
         1000    5000    9.74 ms   11.76 ms   13.59 ms    18.66 ms  2581.68 ms        0/400  600/600
        10000   50000  101.41 ms  150.18 ms  786.09 ms    94.04 ms  3925.98 ms        2/400  598/600

$ PYTHONPATH=src python measurements/confirm_latency.py --history 10000     # 5 dalších běhů
        10000   50000   41.22 ms   57.75 ms  112.93 ms    78.54 ms  1065.55 ms        2/400  598/600
        10000   50000   41.56 ms   45.79 ms   72.62 ms    77.24 ms  1503.04 ms        2/400  598/600
        10000   50000   42.26 ms   47.32 ms   55.52 ms    70.22 ms  5641.26 ms        1/400  599/600
        10000   50000   60.17 ms   66.70 ms   80.72 ms    62.57 ms  4045.34 ms        1/400  599/600
        10000   50000   41.59 ms   54.05 ms   75.20 ms    67.87 ms  5098.15 ms        1/400  599/600

$ PYTHONPATH=src python measurements/confirm_latency.py --index --history 10000
        10000   50000   35.15 ms   42.13 ms   55.09 ms    42.04 ms  1923.26 ms        1/400  599/600

$ PYTHONPATH=src python measurements/confirm_latency.py --history 50000
        50000  250000  205.14 ms  229.94 ms  426.79 ms   234.18 ms  3380.97 ms        7/400  593/600
```

Kontrola na druhém stroji (2026-11-02, Linux, čistý checkout `0c263f0`, příkazy
podle README):

```
$ PYTHONPATH=src python3 measurements/confirm_latency.py
Python 3.12.3, SQLite 3.45.1, Linux x86_64, 16 CPUs; runs=200, index on place_id: no
history/place  rows    solo p50   solo p95   solo max  2-proc p95  2-proc max  lock errors  confirmed
          100     500    5.38 ms    6.22 ms    6.70 ms     8.18 ms  1439.19 ms        0/400  600/600
         1000    5000    8.67 ms    9.63 ms   12.53 ms    11.80 ms  2146.19 ms        0/400  600/600
        10000   50000   26.78 ms   48.93 ms   55.45 ms    46.41 ms  1265.55 ms        1/400  599/600

$ PYTHONPATH=src python3 measurements/confirm_latency.py --history 10000     # 3 další běhy
        10000   50000   27.13 ms   49.70 ms   55.94 ms    50.16 ms  1261.62 ms        1/400  599/600
        10000   50000   26.86 ms   30.19 ms   31.90 ms    49.67 ms  1161.83 ms        1/400  599/600
        10000   50000   27.06 ms   30.05 ms   32.01 ms    46.57 ms  1264.87 ms        1/400  599/600
```

Tentýž stroj dal v C04 solo p95 77–80 ms. Solo část skriptu ani kód Confirm se
od té doby nezměnily, příčina rozdílu není ověřená (pravděpodobně zatížení
stroje), proto uvádíme rozsah, ne jedno číslo.

Kolísání QC-1 na Windows (C07 P2, 2026-11-02, skript od `322bc58`, měření
se nezměnilo). Stroj: notebook AMD Ryzen 7 4700U (8 jader), 15,4 GB RAM,
NVMe SSD, Windows 11 IoT Enterprise LTSC 10.0.26100, plán napájení
Balanced, **připojený adaptér**, během měření nic dalšího neběželo:

```
$ PYTHONPATH=src python measurements/confirm_latency.py --history 10000     # 10 běhů
Python 3.14.3, SQLite 3.50.4, Windows AMD64, 8 CPUs; runs=200, index on place_id: no
history/place  rows    solo p50   solo p95   solo max  2-proc p95  2-proc max  lock errors  confirmed
        10000   50000   39.47 ms   52.93 ms   89.05 ms    48.38 ms  2525.43 ms        1/400  599/600
        10000   50000   38.00 ms   40.90 ms   59.73 ms    53.13 ms  2351.99 ms        1/400  599/600
        10000   50000   37.98 ms   56.58 ms   69.11 ms    57.77 ms  3018.90 ms        1/400  599/600
        10000   50000   37.97 ms   55.57 ms   77.31 ms    47.19 ms  2627.70 ms        1/400  599/600
        10000   50000   50.00 ms   57.26 ms   86.69 ms    82.74 ms  5690.77 ms        1/400  599/600
        10000   50000   37.49 ms   39.79 ms   59.77 ms    41.79 ms  2291.21 ms        1/400  599/600
        10000   50000   37.50 ms   39.80 ms   53.00 ms    45.04 ms  2392.90 ms        1/400  599/600
        10000   50000   38.02 ms   41.10 ms   49.44 ms    42.18 ms  2311.42 ms        1/400  599/600
        10000   50000   37.47 ms   39.89 ms   51.37 ms    42.03 ms  2244.69 ms        1/400  599/600
        10000   50000   37.85 ms   40.52 ms   59.31 ms    41.80 ms  2422.49 ms        1/400  599/600
```

Na adaptéru je QC-1 p95 39,8–57,3 ms v 10 z 10 běhů (rezerva ≥ 43 %),
nejhorší jednotlivé potvrzení 89 ms. Bezprostředně před měřením běžel
notebook na baterii. Stav napájení u běhů z 2026-10-26 zapsaný není, proto
je napájení (škrcení CPU na baterii) **pravděpodobná, ne ověřená** příčina
odlehlého běhu 150 ms. Pravidlo pro další měření: na adaptéru a se
zapsaným stavem napájení.

„2-proc max“ je nejdelší *úspěšné* potvrzení. Že může přesáhnout 5 s,
pravděpodobně způsobuje to, že busy handler SQLite započítává do timeoutu
součet svých plánovaných uspání, ne skutečně uplynulý čas (neověřeno).

**Výsledek** (platí od C07):

| Criterion | Naměřeno (10 000/místo) | Výsledek |
|---|---|---|
| QC-1 p95 ≤ 100 ms | Linux 77–80 ms ve 4 bězích (C04) a 30–50 ms ve 4 bězích (2026-11-02); Windows 2026-10-26 46–67 ms v 5 bězích ze 6, jeden běh 150 ms (max 786 ms); Windows 2026-11-02 na adaptéru 40–57 ms v 10 z 10 běhů; hodnotitelé C06 na Windows 94,7 ms | **splněno ve 23 ze 24 vlastních běhů**; odlehlý běh pravděpodobně na baterii (neověřeno). Rezerva na Windows hodnotitelů jen 5 %. Při 50 000/místo 230 ms |
| QC-2 0 chyb zámku ze 400 souběžných | Windows 1–2/400 v každém ze 16 běhů; Linux 1/400 v každém ze 4 běhů; hodnotitelé C06 2–3/400 | **nesplněno**. Při 1 000/místo 0/400 (náš běh i hodnotitelé), při 50 000/místo 7/400 |

Co měření ukázalo navíc:
- čas roste s počtem rezervací místa, ne s SQL dotazem. Index na
  `place_id` zlepšil p95 v jednom běhu o 10–25 % (42 ms proti 46–67 ms) a
  chyby zámku nezměnil (1/400). Většinu času stojí převod řádků na
  `Reservation` a průchod v Pythonu;
- chyby u QC-2 nejsou dlouhé jednotlivé transakce (p95 souběžně 62–94 ms).
  Je to nespravedlivé čekání na zámek SQLite: držitel zámek uvolní a hned
  ho znovu vezme, čekající mezitím spí v busy handleru;
- nejdelší čekání při 1 000/místo je už 2,6 s, tedy přes polovinu
  `LOCK_TIMEOUT`. Rezerva spouštěče „> 1 000/místo“ je malá;
- před C04 byla tahle chyba `sqlite3.OperationalError`, kterou GUI
  nechytalo (`_guard` chytal jen `RuleViolation` a `ValueError`).
  Uživatel nedostal hlášku. Stav zůstal správně beze změny.

**Trade-off / decision** (D4 v `docs/architecture-and-decisions.md`):
- **ADR-04 se nemění, index se nepřidává.** QC-1 platí i bez indexu a
  index QC-2 nesplní, jen přidá schéma.
- **Nesplněné QC-2 přijímáme pro deklarovaný horní odhad.** Nastává až při
  10 000 rezervacích na místo a nepřetržitém souběhu dvou instancí. Do
  1 000 rezervací na místo (zhruba první rok podle předpokladu výše) platí
  obě kritéria, i se správnou zátěží.
- **Selhání zámku je definovaný výsledek:** `transaction()` vyhodí
  `StoreBusy`, nic se nezměnilo a GUI ukáže „try again“. Týká se i Create,
  který zapisuje přes `transaction()`, a od `3021f97` i kontroly vypršení
  v `refresh()` (C06 F2): po akci tlačítka GUI ukáže „Busy“, časovač jen
  odloží kontrolu na další minutu. Testy
  `test_concurrency.test_lock_timeout_is_store_busy_and_changes_nothing`
  a `test_concurrency.ExpiryWhileStoreBusy`.
- **Spouštěč pro znovuotevření ADR-04:** víc než 1 000 rezervací na místo
  (poslední naměřený bod, kde QC-2 platí se správnou zátěží, potvrzený
  i hodnotiteli), nebo první chyba zámku v měření 2 procesů × 200 při
  aktuálním objemu. Nejdelší čekání sledujeme jako indikátor: při 1 000/místo
  je už 2,6 s z 5 s. Pak úklid historie nebo filtr v SQL podle stavu
  a intervalu.

**Zbývající mezery:** QC-2 se správnou zátěží je měřené na jednom stroji
s Windows a jednom s Linuxem, oba lokální SSD; síťový disk měřen není. Běh
QC-1 na Windows 150 ms má jen pravděpodobné vysvětlení (napájení z baterie,
C07 P2); rozdíl mezi linuxovými měřeními (77–80 ms proti 30–50 ms) je
nevysvětlený. Historie je syntetická a objem je předpoklad, ne údaj provozu.

## C05 — Detailed Design Evidence

Detailní návrh je v `docs/architecture-and-decisions.md`, sekce
„C05 Detailed Design“ (DD-1 až DD-9). Řetěz: Reservation Management (G2)
→ DD-1..DD-9 → `domain.py` (`bbe817b`) → `tests/test_detailed_design.py`
(`91a9ed1`).

**Selected unit:** *Availability & Confirmation decision* uvnitř
Reservation Management: `evaluate_availability`, `is_available`,
`Reservation.overlaps(_interval)`, `confirm`, `approve`,
`_require_not_started`, `_require_no_conflict` (DD-1). Hraniční prvek je
`ReservationService`. Architektura ani ADR-04 se nemění.

**Návrhová změna (DD-4):** dostupnost vrací výsledek a důvod
(`AvailabilityResult(outcome, conflicts)`, `Availability.AVAILABLE |
UNAVAILABLE | INVALID_INTERVAL`) místo `bool`. `confirm` a `approve`
hlásí v `RuleViolation` id kolidujících rezervací. `is_available` zůstává
odpovědí OP-02 ano/ne.

### Tests derived from DD

Unit = čisté funkce `domain.py`. Component = `ReservationService` se
skutečným `ReservationRepository` nad dočasnou SQLite. Integration =
souběh dvou spojení nad jedním souborem.

| DD rozhodnutí / DT-x | Test (`tests/test_detailed_design.py`, není-li uvedeno jinak) | Úroveň |
|---|---|---|
| DT-A1 navazuje zleva | `DTAvailability.test_DT_A1_touching_on_the_left_is_available` | unit |
| DT-A2 navazuje zprava | `DTAvailability.test_DT_A2_touching_on_the_right_is_available`; dotaz 09:00–10:00 v `DDServiceCollaboration.test_DT_A8_only_confirmed_rows_in_the_store_block_check` | unit, component |
| DT-A3 částečný překryv | `DTAvailability.test_DT_A3_partial_overlap_is_unavailable` | unit |
| DT-A4 dotaz uvnitř | `DTAvailability.test_DT_A4_query_inside_is_unavailable` | unit |
| DT-A5 dotaz obsahuje | `DTAvailability.test_DT_A5_query_containing_is_unavailable` | unit |
| DT-A6 shodný interval | `DTAvailability.test_DT_A6_same_interval_is_unavailable` | unit |
| DT-A7 jiné místo | `DTAvailability.test_DT_A7_confirmed_on_another_place_does_not_block` | unit |
| DT-A8 blokuje jen `CONFIRMED` | `DTAvailability.test_DT_A8_only_confirmed_blocks` (5 stavů jako `subTest`); `DDServiceCollaboration.test_DT_A8_only_confirmed_rows_in_the_store_block_check` (`DRAFT` a `CANCELLED` v DB) | unit, component |
| DT-A9 / DR-2 vyloučení sebe sama | `DTAvailability.test_DT_A9_excluded_reservation_does_not_block_itself`; `DTConfirm.test_DR2_stored_copy_of_itself_does_not_block` | unit |
| DT-A10 všechny kolize v pořadí `existing` | `DTAvailability.test_DT_A10_all_conflicts_in_existing_order` | unit |
| DT-A11 neplatný interval | `DTAvailability.test_DT_A11_invalid_interval_is_an_outcome_before_any_comparison`, `DD4IsAvailable.test_DT_A11_invalid_interval_gets_no_answer`, `DTConfirm.test_DT_A11_…`, `DTApprove.test_DT_A11_…`; `DDServiceCollaboration.test_DT_A11_check_rejects_an_invalid_interval` | unit, component |
| DT-A12 prázdné `existing` | `DTAvailability.test_DT_A12_no_reservations_is_available` | unit |
| DD-4 Post, BR-01 pro všechny polohy intervalů | `DTAvailability.test_DD4_BR01_matches_a_shared_hour_on_a_grid` (100 dvojic intervalů proti nezávislému orákulu „sdílí hodinový slot“) | unit |
| DD-4 Post: `existing` beze změny, výsledek je neměnná hodnota | `DTAvailability.test_DD4_existing_reservations_are_not_changed`, `test_DD4_result_is_an_immutable_value` | unit |
| DD-4 Pre: aware datetime, porušení = `TypeError`, stav beze změny | `DTAvailability.test_DD4_naive_datetime_violates_the_precondition`, `DTConfirm.test_DD4_naive_now_violates_the_precondition_and_changes_nothing` | unit |
| DR-6 `is_available` = `AVAILABLE` | `DD4IsAvailable.test_DD4_available_is_true_unavailable_is_false` | unit |
| DT-C1 confirm, volné místo | `DTConfirm.test_DT_C1_free_place_confirms`; `DDServiceCollaboration.test_DT_C1_for_place_contains_the_reservation_itself_and_confirm_still_succeeds` | unit, component |
| DT-C2 kolize pojmenovaná, zůstává `DRAFT` | `DTConfirm.test_DT_C2_conflict_is_named_and_draft_stays` | unit |
| DT-C3 místo se schválením | `DTConfirm.test_DT_C3_approval_place_goes_pending` | unit |
| DT-C4 kolize odložena na approve | `DTConfirm.test_DT_C4_approval_place_defers_the_conflict_check`; `DDServiceCollaboration.test_DT_C4_DT_P2_conflict_is_deferred_to_approve_and_named_there` | unit, component |
| DT-C5 + DD-8 čas před kolizí | `DTConfirm.test_DT_C5_at_or_after_start_is_too_late_even_with_a_conflict` (`now == start` i po něm, obě místa) | unit |
| DT-C6 + DD-8 stav před časem | `DTConfirm.test_DT_C6_only_draft_can_be_confirmed_and_state_is_checked_first` (5 stavů × před/po `start`) | unit |
| DT-P1 jiné žádosti neblokují | `DTApprove.test_DT_P1_no_confirmed_conflict_confirms_other_requests_do_not_block` | unit |
| DT-P2 všechny kolize pojmenované, zůstává `PENDING_APPROVAL` | `DTApprove.test_DT_P2_every_conflict_is_named_and_request_stays_pending`; `DDServiceCollaboration.test_DT_C4_DT_P2_…` (stav v DB, rollback, bez notifikace) | unit, component |
| DT-P3 po `start` | `DTApprove.test_DT_P3_at_or_after_start_is_too_late_even_with_a_conflict` | unit |
| DT-P4 + DD-8 stav před časem | `DTApprove.test_DT_P4_only_pending_approval_can_be_approved_and_state_is_checked_first` | unit |
| REQ-04, REQ-06: pravidlo + zámek SQLite při souběhu | `tests/test_concurrency.py` (4 testy, beze změny z C03) | integration |

**Proč tato úroveň** (doplněno v C07 podle připomínky C06 k D3):

| Test | Selected level | Why this level | What design decision |
|---|---|---|---|
| `DTAvailability.test_DT_A1_touching_on_the_left_is_available` | unit | rozhodnutí je jen porovnání intervalů v čisté funkci `evaluate_availability`; úložiště ani hodiny výsledek nemění, takže vyšší úroveň by přidala jen šum | DT-A1, DR-4: interval `[start, end)`, navazující rezervace nekoliduje (BR-01) |
| `DDServiceCollaboration.test_DT_C4_DT_P2_conflict_is_deferred_to_approve_and_named_there` | component | výsledek závisí na tom, co vrátí skutečné `for_place` ze SQLite, na rollbacku transakce a na tom, že se při chybě nenotifikuje; to unit test s ručně sestaveným `existing` neověří | DT-C4 (kolize se odkládá na approve), DT-P2 (kolize pojmenovaná, stav zůstává), ADR-04 (hranice transakce a notifikace po commitu) |
| `test_concurrency.test_two_concurrent_conflicting_confirmations_confirm_at_most_one` | integration | souběh dvou instancí vzniká až mezi dvěma spojeními nad jedním souborem; zámek `BEGIN IMMEDIATE` je vlastnost SQLite, ne kódu jednotky | REQ-04, DD-6: kontrola kolize a zápis v jedné transakci |

### Unit/component tests executed

Příkaz: `PYTHONPATH=src python -m unittest discover -s tests -v`
(PowerShell: `$env:PYTHONPATH="src"; python -m unittest discover -s tests -v`).

- celkem **76 testů, OK**: 40 z C03 beze změny (27 `test_domain`,
  2 `test_persistence_spike`, 4 `test_concurrency`, 6 `test_service`,
  1 `test_architecture`) + **36 nových** v `test_detailed_design`
  (32 unit, 4 component);
- `test_architecture` (ADR-04) projde i po změně `domain.py`. Nové typy
  i funkce jsou v `domain.py` a žádný import nepřibyl.

```
$ PYTHONPATH=src python -m unittest discover -s tests
............................................................................
----------------------------------------------------------------------
Ran 76 tests in 1.300s

OK
```

**Mutace** (vždy jedna změna v `domain.py`, spuštěna celá sada, soubor
vrácen, `git status` čistý):

| # | Mutace (rozbité rozhodnutí DD) | Selhalo testů | Z toho nové (`test_detailed_design`) |
|---|---|---|---|
| M1 | `overlaps_interval`: `<` → `<=` (DT-A1, DT-A2) | 8 | 5 |
| M2 | filtr bez `State.CONFIRMED` (DT-A8, DT-P1) | 9 | 4 (+ 2 souběh, 2 domain, 1 service) |
| M3 | filtr bez `exclude_id` (DR-2, DT-A9) | 2 | 2 — **jen nové testy** |
| M4 | filtr bez `place_id` (DT-A7) | 1 | 1 — **jen nový test** |
| M5 | confirm kontroluje kolizi před větví `requires_approval` (DT-C4) | 3 | 2 |
| M6 | confirm kontroluje čas před stavem (DD-8, DT-C6) | 1 | 1 — **jen nový test** |
| M7 | hranice `now >= start` → `now > start` (DT-C5, DT-P3) | 5 | 2 |
| M8 | `evaluate_availability` bez kontroly `end <= start` (DT-A11) | 6 | 5 |
| M9 | `RuleViolation` bez id kolizí, tj. chování z C03 (DT-C2, DT-P2) | 3 | 3 — **jen nové testy** |

Každou mutaci zachytí aspoň jeden test odvozený z DD. M3, M4, M6 a M9
by bez C05 testů prošly, protože C03 sada tato rozhodnutí neověřovala.

### Design ↔ implementation mismatch

Kontrola rozhodnutí DD-1..DD-9 proti kódu (review, testy, mutace).
Kód se upravoval směrem k návrhu. Návrh jsme upravili jen tam, kde
popisuje skutečné a zdůvodněné chování, nikdy ne podle chybného kódu.

| DD rozhodnutí | Doklad (test / review / mutace) | Výsledek | Akce (keep / update design / update code) |
|---|---|---|---|
| DD-4 výsledek nese důvod (DR-5, DR-10) | review C03: `is_available` vracel jen `bool`, `confirm`/`approve` hlásily kolizi bez id; M9 | nesoulad | **update code** `bbe817b`: `evaluate_availability`, `AvailabilityResult`, `_require_no_conflict` s id ve zprávě |
| DD-3/DD-4 vstupem je interval, ne rezervace (DR-4) | review: `is_available` tvořil pomocnou `Reservation(place_id, "", start, end)` s novým `uuid` jen kvůli `overlaps` | nesoulad (falešná rezervace bez uživatele) | **update code** `bbe817b`: `Reservation.overlaps_interval`, `overlaps` na ni deleguje |
| DD-3 BR-02 při vzniku alokace má jednoho vlastníka (DR-10) | review: `confirm` i `approve` měly vlastní kopii filtru `others` a volání `is_available` | duplicita | **update code** `bbe817b`: obě volají `_require_no_conflict` s `exclude_id` |
| DD-4 Pre: datetime jsou timezone-aware | `test_DD4_naive_*` (2 testy): `TypeError`, stav beze změny | kód tak funguje, C02/C03 to neříkaly | **update design** (DD-4 Pre a Failures, `2764ac8`), **keep code**: smíchání naive a aware je chyba volajícího, ne porušení pravidla, a uživatel ji nemá dostat jako `RuleViolation` |
| DR-2 vyloučení sebe sama, DR-3 filtr místa | M3 a M4 chytí jen nové unit testy (DT-A9, DR-2, DT-A7), žádný test služby | v tocích služby jsou filtry jen obranné: `for_place` vrací jedno místo, vlastní kopie je `DRAFT` / `PENDING_APPROVAL` | **update design** (odstavec v DD-4, commit s touto evidencí), **keep code**: kontrakt nesmí záviset na tom, co volající do `existing` dá |
| DT-C4 confirm na místě se schválením nekontroluje kolizi | DT-C4 (unit i component), M5 | soulad, dřív jen v docstringu a REQ-03 v0.2 | **keep**, teď explicitně v DD-8 |
| DD-8 pořadí kontrol stav → čas → schválení → kolize | DT-C5, DT-C6, DT-P3, DT-P4; M6 chytí jen DT-C6 | soulad | **keep** |
| DD-4 Pre `place.id == reservation.place_id` | review `confirm` | kód ji nevynucuje | **keep**: jediný volající je `ReservationService` (ADR-04, hlídá `test_architecture`) a místo bere z katalogu podle `r.place_id` |
| DD-4 neplatný interval: `evaluate_availability` vrací hodnotu, ostatní odmítají | `test_invalid_interval_is_rejected` (C02), DT-A11 (5 testů), M8 | soulad | **keep** |
| DT-A1..A12, DT-C1..C6, DT-P1..P4 | 36 testů OK | soulad po změně kódu | **keep** |
| `expire_if_due` vrací `bool`, `ReservationService.expire_due` ho nečte | review `service.py` | mimo hranici DD-1 | **keep**: služba po přechodu filtruje podle stavu, protože o žádosti mohla mezitím rozhodnout jiná instance (C03). `bool` čte `test_domain` |
| H2 (C03) nezná `evaluate_availability` | review | H2 je pohled C03, DD-5 je zoom do stejného modulu | **keep** H2, DD-5 na něj odkazuje |

### Remaining design risk

- **Lineární průchod uvnitř zámku.** `for_place` vrací rezervace místa ve
  všech stavech včetně historie a `DRAFT`, které po `start` zůstávají
  navždy. S historií roste doba, po kterou transakce drží zámek celé
  SQLite (ADR-04). Zmírnění by bylo filtrovat v SQL podle stavu a
  intervalu, tím by se ale část BR-02 přesunula do Reservation Store.
  Otevřít s ADR-04. Změřeno v C04 (QC-1, QC-2), spouštěč je víc než
  1 000 rezervací na místo.
- **Časová zóna jen jako precondition.** HTTP adaptér z CP1 musí převést
  vstup na aware UTC. Jinak dostane klient `TypeError` (chyba 500) místo
  chyby pravidla. *C07: ošetřeno v `http_api.py` (`1670c5c`), čas bez
  offsetu je 400, test `test_time_without_utc_offset_is_400_and_nothing_is_stored`.*
- **`approve` neověřuje `requires_approval` znovu.** Když se katalog změní
  mezi confirm a approve, rozhoduje stav žádosti, ne aktuální místo.
- **Hláška kolize obsahuje id cizí rezervace.** Dnes GUI ukazuje všechny
  rezervace. Až budou role (F6), je potřeba rozhodnout, co smí Driver
  vidět.
- **Role se neověřují (F6).** `approve` může vyvolat kdokoli.
- **Rozsah příkladů.** Dostupnost je ověřená tabulkou DT-A a hodinovou
  mřížkou (všechny vzájemné polohy dvou intervalů). Hranice pod minutu
  (sekundy, mikrosekundy) zvlášť testované nejsou. Pravidlo je ale jen
  porovnání `datetime`, takže na přesnosti nezávisí.

### Commit/tag

Větev `c05-detailed-design` (z `c03-architecture`). DD před kódem:
`2764ac8` (DD-1..DD-4), `a2f10de` (DD-5..DD-9). Implementace `bbe817b`,
testy `91a9ed1`. Evidence a doplnění DD-4 z kontroly kódu `29d9382`
(tag `c05`). Sloučeno do `main` přes PR #7 (`5ba2b09`).

## C06 — Nálezy nezávislého assessmentu a jejich vypořádání

Hodnotil tým VoltBook (J. Staněk, D. Volný, Š. Exner) 2026-10-25 nad
baseline `c06-baseline` = `a238f54` (Windows 11, Python 3.14.7, SQLite
3.50.4). Výsledek: B1–B2, R1–R5, A1–A4 a D1–D5 YES; Q1 YES, Q2 a Q3
PARTLY. Tři candidate findings, dva ověřené. Vyplněný formulář včetně
naší owner disposition: `docs/c06-assessment-received.md` (kopie tak, jak
jsme ho dostali; doplněno do repozitáře 2026-11-30).

*Naše hodnocení jiného týmu* (role reviewing team v C06, vzájemná výměna
s týmem VoltBook): projekt SWI_Charger_stations (rezervace nabíjecích stanic), assessed `main`
(v0.5.0), 2026-10-25. Výsledek: B1–B2, R1–R5, A1–A3 a D1–D5 YES; A4
PARTLY; Q1–Q3 NO (C04 v projektu chybí). Candidate findings: F1 (C03
ADR-01 outbox – po 5 pokusech se zpráva už nedoručí) a F2 (C04 chybí
concern, criterion i měření) VERIFIED FINDING, F3 (specifikace jen
v docx mimo repo) REJECTED CANDIDATE. Kopie odevzdaného formuláře:
`docs/c06-assessment-given.md` (doplněno do repozitáře 2026-12-07; owner
disposition vyplňuje hodnocený tým, v naší kopii je proto prázdná).

| ID | Claim (C01–C05) | Expected → Observed | Verify | Disposition | Action / closure evidence |
|---|---|---|---|---|---|
| F1 | C04 QC-2: „0 chyb zámku ze 400 (2 instance × 200)“, výsledek „1 ze 400“ | 2 procesy × 200 souběžných potvrzení → skript pouštěl 2 × 100 ve dvou vláknech jednoho procesu a do „ze 400“ počítal 200 solo potvrzení (`confirm_latency.py:94-125` na `a238f54`) | potvrzeno čtením skriptu; hodnotitelé se správnou zátěží naměřili 2–3/400 chyb | VERIFIED FINDING → **ACCEPT**. Závěr „QC-2 při 10 000/místo nesplněno“ platil, chybná byla kvantifikace a spouštěč v D4 | skript měří 2 procesy × 200 (`ffb9c70`); přeměřeno, opravena evidence C04, D4 a spouštěč ADR-04 (viz C04 výše). **Uzavřeno** |
| F2 | D4: „StoreBusy, nic se nezměnilo, GUI ukáže try again“ | každý zápis z GUI skončí hláškou → zápis vypršení v `refresh()` (`gui.py:91-94` na `a238f54`) byl mimo try/except, StoreBusy utekl z Tk callbacku | reprodukováno testem se zamčenou DB; na původním `gui.py` test padá na `StoreBusy` | VERIFIED FINDING → **ACCEPT**. Data zůstávala konzistentní, chyběla slíbená reakce GUI | `refresh()` chytá StoreBusy a tabulku překreslí, `_guard` ukáže „Busy“, `_tick` jen odloží vypršení (`3021f97`); testy `test_concurrency.ExpiryWhileStoreBusy` (2). **Uzavřeno** |
| F3 | testy souběhu odhalí chybějící zámek (REQ-04, REQ-06) | podezření, že `SlowRepository` zpomaluje jen `save` → mutace: deferred `BEGIN` 4 z 5 FAIL, bez `transaction()` 3 FAIL + 1 ERROR | mutace hodnotitelů | REJECTED CANDIDATE | no-change; poznámka o 5 testech doplněna k L1 v `architecture-and-decisions.md` |

Drobnosti z formuláře, opravené v C07: evidence C04 neuváděla commit (je to
`f5daa75`), poslední uvedený počet testů byl 76 (baseline měla 78, po C07
je 80), README mělo jen bash syntaxi (doplněn PowerShell), u D3 chybělo
zdůvodnění úrovně testů (tabulka „Proč tato úroveň“ v C05).

Testy po opravách: `PYTHONPATH=src python -m unittest discover -s tests`
→ `Ran 80 tests — OK` (78 z baseline + 2 nové pro F2).

Review oprav F2 (`3021f97`) a F1 (`ffb9c70`): O. Malinák, 2026-11-02, s pomocí
Claude Code. Čistý checkout `0c263f0` na Linuxu: 80 testů OK, žádný přeskočený.
S `gui.py` z `3021f97^` skončí
`test_gui_reports_a_busy_expiry_check_and_keeps_running` chybou `StoreBusy`,
ostatní testy projdou. Skript měří 2 procesy × 200, chyby počítá jen ze
souběžných potvrzení a solo běh hlásí zvlášť. Připomínka bez změny kódu: když
proces měření spadne před bariérou (např. `StoreBusy` při vytváření `DRAFT`),
skript se zablokuje. Týká se jen měření, ne aplikace; zatím se to nestalo.
Opraveno v `322bc58` (viz „C07 — Otevřené položky po review“).

## C07 — Otevřené položky po review (2026-11-02)

**Čistý checkout na Windows** (doplnění k R-03): `git clone` větve `main` na
`63cbc0e`, příkazy z README pro PowerShell
(`$env:PYTHONPATH = "src"; python -m unittest discover -s tests`) →
`Ran 80 tests in 2.501s — OK`, žádný přeskočený. Windows 11 IoT Enterprise
LTSC 10.0.26100, Python 3.14.3, SQLite 3.50.4.

**Měřicí skript se už nezablokuje** (připomínka z review, `322bc58`): proces,
který selže, to ohlásí rodiči a zruší bariéru, takže druhý proces nečeká
navždy; bariéra má navíc timeout a rodič pozná i proces, který skončil bez
výsledku. Měření pak skončí `RuntimeError` s popisem. Ověřeno ručně:
dvě zdravé instance měří dál; jedna instance neotevře databázi → chyba po
0,3 s; obě dostanou `StoreBusy` při vytváření `DRAFT` → chyba po 5,8 s.

**HTTP API, CP1 walking skeleton** (R-04, `1670c5c`). Tým rozhodl, že CP2
zahrnuje HTTP klienta, takže R-04 přešlo z AVOID na MITIGATE. `http_api.py`
je tenký klient nad `ReservationService` jako GUI (ADR-04, AD-04, D5):

```
POST /reservations {place_id, user_id, start, end} -> 201 {id, state: "DRAFT"}
GET  /reservations/<id>                           -> 200 uložená rezervace
400 vadný požadavek nebo čas bez UTC offsetu, 422 porušené pravidlo,
503 + Retry-After při StoreBusy, 404 neznámé id nebo cesta
```

Každý požadavek otevře vlastní službu a spojení jako další instance v G4,
takže zámek SQLite řadí i API proti GUI. Čas bez offsetu je 400, ne
`TypeError` (riziko C05 „Časová zóna jen jako precondition“ je tím pro HTTP
ošetřené). Architektonický test hlídá oba klienty (`gui.py`, `http_api.py`).
Spuštění: `python3 run_api.py [parking.db] [--port 8000]`.

Testy `tests/test_http_api.py` (8): kontrola z README end to end (POST →
`DRAFT` → GET podle id), služba na straně GUI potvrdí rezervaci vytvořenou
přes HTTP, převod offsetu na UTC, 400 pro čas bez offsetu / vadný JSON /
chybějící pole (nic se neuloží), 422 pro BR-04 a neznámé místo, 404.
Mutace: import repozitáře v `http_api.py` shodí architektonický test;
bez kontroly offsetu spadne test 400. Ručně: `run_api.py` + `curl` POST/GET.

Testy celkem: `Ran 88 tests — OK` (80 + 8 pro HTTP API).

## C07 — Risk register

Klasifikace před ošetřením: L a I 1–3, priorita L × I (1–2 LOW, 3–4
MEDIUM, 6–9 HIGH). Actual residual se snižuje jen s ověřeným opatřením,
jinak NOT VERIFIED. Stav k 2026-11-02, větev `c07-open-items` (nad
`63cbc0e`).

### R-01
- statement: Implementaci a evidenci C02–C04 (`service.py`, `test_concurrency.py`, `confirm_latency.py`; 24 ze 40 commitů) napsal hlavně jeden člen → při jeho nedostupnosti nikdo jiný neopraví nálezy ani nezopakuje měření → uzavření C06 findings a příprava CP2 se zpozdí.
- category: People / Resources
- initial: L=2, I=3 → HIGH (6); zastupitelnost nebyla vyzkoušena, C05 také vytvořil jediný člen.
- strategy: MITIGATE – omezit single point of failure.
- plan: opravy F1 a F2 udělá jiný člen než autor původního kódu, s review autora; čistý checkout + testy + měření podle README na druhém stroji (Windows). Owner: R. Gřegoř.
- evidence: F1 a F2 opravil R. Gřegoř (`3021f97`, `ffb9c70`), měření proběhlo na jeho stroji s Windows. Review autorem původního kódu: O. Malinák 2026-11-02 (viz C06), včetně čistého checkoutu, testů a měření na Linuxu.
- expected: L=1, I=2 → LOW (2)
- actual: L=1, I=2 → LOW (2) – oprava i měření jiným členem a review proběhly; zastupitelnost je ověřená na opravách F1 a F2.
- acceptance: přijato R. Gřegořem za tým, rozhodnuto 2026-10-30 s podmínkou review; podmínka splněna review O. Malináka 2026-11-02.
- monitor: trigger – PR k opravě bez review od jiného člena nebo selhání čistého buildu; přezkum na C08.

### R-02
- statement: ADR-04 řadí zápisy zámkem celé SQLite a Confirm v zámku prochází celou historii místa → se 2 instancemi a rostoucí historií čeká potvrzení déle než `LOCK_TIMEOUT` 5 s → operace skončí StoreBusy a uživatel musí opakovat (BR-02 zůstává splněno).
- category: Technical / Quality (C04 QC-2, riziko C05 „lineární průchod uvnitř zámku“)
- initial: L=2, I=2 → MEDIUM (4); objem historie je předpoklad (Unknown z C01), ne provozní údaj.
- strategy: ACCEPT (D4) s monitoringem; ADR-04 a schéma beze změny.
- plan: přijetí opřít o měření ve správném kontextu (F1). Owner: R. Gřegoř.
- evidence: přeměřeno se 2 procesy × 200 (C04 výše): 1–2/400 chyb při 10 000/místo, 0/400 při 1 000/místo, nejdelší čekání při 1 000/místo 2,6 s.
- expected: L=2, I=2 → MEDIUM (4) – přijetí riziko nesnižuje.
- actual: MEDIUM (4), přijato na základě nového měření.
- acceptance: tým pro CP2; contingency: filtr v SQL podle stavu a intervalu nebo úklid historie (C05).
- monitor: trigger – víc než 1 000 rezervací na místo, nebo první chyba zámku v měření 2 procesů × 200 při aktuálním objemu (D4); indikátor – nejdelší čekání na zámek; přezkum při každém novém měření.

### R-03
- statement: Evidence C04 a návod ke spuštění vznikly na jednom vývojovém stroji (Linux, README jen v bash syntaxi) → na demonstračním stroji s Windows se příkazy podle README nespustí nebo se QC-1 nepotvrdí → tvrzení QC-1 nelze při obhajobě reprodukovat.
- category: Release / Operation
- initial: L=2, I=2 → MEDIUM (4); hodnotitelé na Windows naměřili QC-1 p95 94,7 ms (rezerva 5 %).
- strategy: MITIGATE
- plan: README s PowerShell příkazy; měření i na Windows, výsledky uvádět po prostředích. Owner: R. Gřegoř.
- evidence: README doplněno; čistý checkout `63cbc0e` podle README na Windows: 80 testů OK (viz „C07 — Otevřené položky po review“). QC-1 na Windows: 2026-10-26 5 z 6 běhů 46–67 ms a jeden 150 ms; 2026-11-02 na adaptéru 10 z 10 běhů 40–57 ms (C04 výše). Trigger (> 90 ms) nastal během 150 ms; příčina je pravděpodobně napájení z baterie (neověřeno).
- expected: L=1, I=2 → LOW (2)
- actual: LOW (2) – spuštění podle README ověřené čistým checkoutem, QC-1 na Windows na adaptéru stabilně s rezervou ≥ 43 %. Platí s podmínkou měřit a obhajovat na adaptéru; výsledek hodnotitelů 94,7 ms (jiný stroj) zůstává jako upozornění.
- acceptance: R. Gřegoř za tým, 2026-11-02; contingency: obhajovat na stroji, kde je měření doložené, a na síťovém napájení.
- monitor: trigger – p95 QC-1 > 90 ms na kterémkoli vykázaném stroji (rezerva < 10 %) při měření na adaptéru; u každého měření zapsat stav napájení.

### R-04
- statement: README plánuje HTTP adaptér (CP1 walking skeleton, AD-04), který neexistuje; DD-4 předpokládá vstup jako aware UTC → adaptér psaný těsně před CP2 → `TypeError` místo chyby pravidla, neověřený druhý proces nad SQLite, nehotová demonstrace.
- category: Schedule / Integration
- initial: L=2, I=2 → MEDIUM (4); adaptér nezačat, termín CP2 v plánu týmu chybí.
- strategy: MITIGATE – tým 2026-11-02 rozhodl, že CP2 zahrnuje HTTP klienta (původní návrh AVOID tím odpadl).
- plan: tenký adaptér nad `ReservationService` + E2E test hned, ne těsně před CP2. Owner: R. Gřegoř.
- evidence: `1670c5c` – `POST /reservations` a `GET /reservations/<id>`, 8 testů v `test_http_api.py` včetně kontroly z README a času bez offsetu (400); architektonický test hlídá i `http_api.py` (viz „C07 — Otevřené položky po review“).
- expected: L=1, I=2 → LOW (2)
- actual: LOW (2) – adaptér je integrovaný a ověřený testy. Termín CP2 tým dál nezná (planning gap ve status reportu, ne toto riziko).
- acceptance: R. Gřegoř za tým, 2026-11-02.
- monitor: trigger – CP2 bude požadovat další operace přes HTTP (confirm, approve, cancel) nebo přihlášení; pak nové rozhodnutí o rozsahu a R-05.

### R-05
- statement: Role se neověřují (C03 F6) a hláška kolize ukazuje id cizí rezervace → při víceuživatelském provozu schválí VIP žádost neoprávněná osoba → obejití schvalování v0.2.
- category: Security / Privacy
- initial: L=1, I=2 → LOW (2); lokální aplikace, přihlášení C01–C05 nevyžaduje.
- strategy: ACCEPT
- plan: žádné opatření pro CP2.
- evidence: 2026-11-02 trigger nastal (přibyl HTTP klient, R-04) a riziko je přehodnocené: API poslouchá ve výchozím stavu jen na `127.0.0.1` a umí jen vytvořit `DRAFT` a přečíst rezervaci podle id; approve, reject ani cancel přes HTTP nejdou. Nová expozice je jen čtení cizí rezervace (vč. `user_id`) pro toho, kdo zná její id.
- expected: LOW (2)
- actual: LOW (2), přijato i po přehodnocení (L=1, I=2).
- acceptance: tým; důvod: CP2 nepožaduje přihlášení, rozhodující operace zůstávají v GUI.
- monitor: trigger – přihlášení, HTTP operace měnící stav (approve, cancel), API dostupné mimo `127.0.0.1` nebo víc uživatelů nad jednou DB.

### Issues (už nastaly, nejsou rizika)
- I-01 = C06 F2 (P1) – uzavřeno `3021f97`.
- I-02 = C06 F1 (P2) – uzavřeno `ffb9c70` + přeměření v C04 (`da3d858`).
- I-03 drobné nekonzistence dokumentace (viz C06 „Drobnosti z formuláře“) – opraveno v `da3d858`; zkontrolováno 2026-11-02 (commit v C04, 80 testů, PowerShell v README, „Proč tato úroveň“, poznámka k L1).
- I-04 měřicí skript se mohl zablokovat (připomínka z review C07) – opraveno `322bc58`.

### Přezkum rizik v C08–C10 (2026-11-16)

- **R-01:** trigger je otevřený – větev `c08-c10-ev-place` zatím nemá
  review jiného člena (C08 rozhodnutí i C09 diff) ani jeho čistý checkout.
  Proto C09 HOLD. Hodnocení LOW (2) platí jen, pokud se review a checkout
  doplní. *Doplněno 2026-11-30:* review rozhodnutí a diffu CR-08 udělal
  O. Malinák (`09f2f06`, 2026-11-16); review opravy z C10 (`f4e98b6`) a
  čistý checkout jiným členem dál chybí, trigger je tedy pořád otevřený a
  actual residual pro tuto větev je NOT VERIFIED. *Doplněno 2026-12-07:*
  review `f4e98b6` i nezávislý čistý checkout `11e385d` z GitHubu udělal
  O. Kulčyckyj (`c9f2969`, oboje PASS / ACCEPT). Trigger je uzavřený,
  actual residual LOW (2) platí i pro tuto větev; zastupitelnost je teď
  ověřená třemi členy (R. Gřegoř, O. Malinák, O. Kulčyckyj).
- **R-02:** přeměřeno po přidání `p6` (6 míst, 60 000 řádků, jeden běh na
  `8969cf5`): QC-2 1/400 při 10 000/místo, nejdelší úspěšné potvrzení
  2,77 s – v rozsahu běhů C04 při 10 000/místo (1–2/400, 1,1–5,6 s).
  Trigger D4 (víc než 1 000/místo) se netýká, objem se nezměnil. MEDIUM (4).
- **R-03:** QC-1 na Windows, na adaptéru (`BatteryStatus` 2), p95 41,2 ms;
  trigger nenastal. LOW (2).
- **R-04:** HTTP přibylo jen ošetření chyb úložiště (503), žádná nová
  operace. LOW (2).
- **R-05:** beze změny; EV jen pro majitele elektromobilů je DEFER právě
  kvůli chybějícímu přihlášení. LOW (2).
- **Nové issue I-05** (C10, už nastalo): chyba při otevření DB → HTTP bez
  odpovědi, log bez času; opraveno `f4e98b6`.

## C08 — Řízená změna: baseline a testy před změnou

Change Card CR-08 (EV nabíjecí místo, max 4 h), Impact Matrix, varianty a
rozhodnutí: `docs/intent-and-change.md`, sekce „C08 / CR-08“.

### Baseline (krok 0)

| Položka | Hodnota |
|---|---|
| commit | `743fb2a` (`main`, merge `c07-open-items`); práce na větvi `c08-c10-ev-place` |
| specifikace | `docs/specification.md` v0.2: BR-01..BR-05, REQ-01..REQ-08; BR-02 = žádné dvě překrývající se `CONFIRMED` téhož místa |
| architektura | ADR-04 (stavové změny jen v `ReservationService`, jedna transakce), D3 (UTC ISO-8601), D4 (zámek, bez indexu) |
| schéma DB | tabulka `reservation` z C01 (`repository.py`, `_SCHEMA`), bez čísla verze a bez migrací; místa nejsou v DB, ale v kódu (`places.py`, `p1`..`p5`) |
| runtime | Windows 11 IoT Enterprise LTSC 10.0.26100, Python 3.14.3, SQLite 3.50.4; jen standardní knihovna (D1), žádné závislosti k instalaci |
| testovací data | každý test si vytvoří vlastní soubor SQLite v dočasném adresáři; žádná sdílená DB, žádná hesla ani tajné proměnné |
| příkaz | `$env:PYTHONPATH = "src"; python -m unittest discover -s tests` → na `743fb2a`: `Ran 88 tests — OK` (2026-11-16) |

### TC-C08-01 — navazující rezervace lze potvrdit

- **Test basis:** BR-01 (`[start, end)`, navazující se nepřekrývají), BR-02,
  REQ-03 (spec v0.2, příklad „`DRAFT` 10:00–11:00, existuje `CONFIRMED`
  08:00–10:00 → `CONFIRMED`“). Riziko: N/A.
- **Baseline:** `743fb2a` + testovací soubor `tests/test_c08_baseline.py`
  (kód aplikace beze změny).
- **Rozhraní:** skutečný `ReservationService` nad souborem SQLite (stejná
  cesta jako tlačítko Confirm v GUI). Uložený stav čte test **vlastním novým
  spojením `sqlite3`**, ne přes službu ani repozitář.
- **Předpoklady a data:** pevné hodiny `now` = 2026-12-01 06:00 UTC; místo
  `p1` (A-01, bez schválení); B1 `CONFIRMED` [10:00, 11:00); B2 `DRAFT`
  [11:00, 12:00); uživatelé `tc-driver-1`, `tc-driver-2` (žádné osobní údaje).
- **Příkaz:** `$env:PYTHONPATH = "src"; python -m unittest tests.test_c08_baseline -v`

| # | Akce | Expected (před během) | Actual (po běhu) |
|---|---|---|---|
| 1 | nový soubor DB, vytvořit a potvrdit B1, vytvořit B2 | jen B1 `CONFIRMED`, B2 `DRAFT` | B1 `CONFIRMED`, B2 `DRAFT` |
| 2 | nezávisle přečíst intervaly a stavy | B1 končí 11:00, B2 začíná 11:00; žádná jiná `CONFIRMED` | `[('…T10:00…', '…T11:00…', 'CONFIRMED'), ('…T11:00…', '…T12:00…', 'DRAFT')]` |
| 3 | `service.confirm(B2)` | uspěje, vrátí `CONFIRMED` | vráceno `CONFIRMED` |
| 4 | nové spojení, přečíst uložený stav | B1 i B2 `CONFIRMED`, bez překryvu | B1 i B2 `CONFIRMED`, intervaly [10,11) a [11,12) |
| 5 | celé znovu z nového souboru | stejný výsledek | běh 2 dal totožné řádky i výsledek |

### TC-C08-02 — překrývající se potvrzení je odmítnuto, nic se nezmění

- **Test basis:** BR-02, REQ-03 (chybový výsledek „kolize s `CONFIRMED`
  rezervací → zůstává `DRAFT`“). Riziko: N/A (souběh pokrývá zvlášť REQ-04
  v `test_concurrency.py`).
- **Baseline, rozhraní, hodiny, příkaz:** jako TC-C08-01.
- **Data:** B1 `CONFIRMED` [10:00, 11:00); B2 `DRAFT` [10:30, 11:30) na `p1`.
- **Kontrakt odmítnutí:** služba vyhodí `RuleViolation`, hláška jmenuje
  kolidující rezervaci (GUI ji ukáže jako chybu). HTTP pro Confirm zatím
  neexistuje.

| # | Akce | Expected (před během) | Actual (po běhu) |
|---|---|---|---|
| 1 | nový soubor DB, B1 `CONFIRMED`, B2 `DRAFT` | jen B1 `CONFIRMED` | B1 `CONFIRMED`, B2 `DRAFT` |
| 2 | nezávisle přečíst výchozí stav | intervaly se překrývají, `CONFIRMED` je jen B1 | `[('…T10:00…', '…T11:00…', 'CONFIRMED'), ('…T10:30…', '…T11:30…', 'DRAFT')]` |
| 3 | `service.confirm(B2)` | `RuleViolation`, hláška obsahuje id B1 | `RuleViolation: confirmed reservations for the same place must not overlap; conflicts with <id B1>` |
| 4 | nové spojení, přečíst uložený stav | totožný s krokem 2: B1 `CONFIRMED`, B2 `DRAFT` | totožný s krokem 2 (porovnání celých řádků) |
| 5 | celé znovu z nového souboru | stejný výsledek | běh 2 dal totožné řádky i výsledek |

**Co testy nepokrývají:** souběžné Confirm (REQ-04, zvlášť v
`test_concurrency.py`), Approve na místě se schválením, GUI samotné.

### Provedení (2026-11-16 11:50 UTC)

Kód aplikace = `743fb2a` (`git diff 743fb2a -- src` je prázdný), testy z
`8618470` (Expected zapsané a commitnuté před během).

```
python -m unittest tests.test_c08_baseline -v
test_tc_c08_01_adjacent_reservation_can_be_confirmed ... ok
test_tc_c08_02_overlapping_confirm_is_rejected_and_nothing_changes ... ok
Ran 2 tests in 0.077s — OK
python -m unittest discover -s tests  ->  Ran 90 tests — OK (88 + 2)
```

Řádky v tabulkách výše jsou výpis nezávislého čtení souboru (časy zkrácené
na `…T10:00…`, plně `2026-12-01T10:00:00+00:00`).

| Test | Verdikt | Pozorovaný základ |
|---|---|---|
| TC-C08-01 | **PASS** | oba běhy: B2 `CONFIRMED`, v souboru dvě navazující `CONFIRMED` |
| TC-C08-02 | **PASS** | oba běhy: `RuleViolation` s id B1, uložené řádky beze změny |

**Umí test selhat?** Mutace v kopii kódu (z `domain.confirm` odstraněno
`_require_no_conflict`) → TC-C08-02 `FAIL: RuleViolation not raised` v obou
bězích. Test tedy BR-02 při Confirm skutečně hlídá.

**Limit důkazu:** jde o integraci služba → SQLite soubor ve stejném procesu;
GUI ani HTTP (Confirm přes HTTP neexistuje) se neprocházely. Souběh tu
není, ten ověřuje `test_concurrency.py`.

## C09 — Integration, CI and Release Record (CR-08)

**C08 Change Card a rozhodnutí:** `docs/intent-and-change.md`, „C08 / CR-08“
– ACCEPT varianty A (limit délky jako vlastnost místa), navrženo vlastníkem
R. Gřegořem 2026-11-16. **Peer review rozhodnutí:** Ondrej M, 2026-11-16, ACCEPT
podpořen s poznámkami (`docs/intent-and-change.md`).

**Before / after:** before = `743fb2a`. Kód CR-08 = `d4e7cc5`, automatizace
= `8969cf5`, oprava z C10 = `f4e98b6`, test GUI pro AC-06 a aktualizace
návrhových pohledů = `11e385d` (= **release candidate**; pozdější commity
mění jen dokumentaci). Větev `c08-c10-ev-place`, pushnutá 2026-11-16 (CI
níže), bez tagu. Do `main` (předtím `743fb2a`) se slučuje spolu
s `c11-c12-submission` fast-forwardem, bez merge commitu a bez přepisu
historie, takže všechna id commitů v této evidenci jsou i na `main`.
Zkušebně ověřeno 2026-11-30 v samostatném worktree: `743fb2a` → `09f2f06`
→ `679aba2` jde fast-forwardem, `check.py` po krocích 103 a 108 testů PASS.

*Poznámka k id commitů:* 2026-11-16 byly zprávy commitů této větve před
pushem přepsány (odstraněn řádek spoluautora). Obsah (stromy) se nezměnil,
změnila se jen id. Běhy C08, C10 a měření proběhly pod původními id se
stejnými stromy (`8618470` = dřív `cbe35ec`, `d4e7cc5` = `1969157`,
`8969cf5` = `21bbb36`, `a4b5b1a` = `b176e39`, `f4e98b6` = `0398941`,
`11e385d` = `e30cefe`); dokument uvádí nová id. `check.py`, čistý checkout
a smoke níže jsou znovu spuštěné na `11e385d` (103 testů, PASS); tree id RC
je stejné jako před přepsáním.

**Dotčená tvrzení:** nové AC-01..AC-06 (BR-06, REQ-01 v0.3). Regresní báze:
TC-C08-01/02, BR-04 na ostatních místech, BR-02 na EV místě, všech 88
testů z baseline.

**Změněno:** `domain.py` (`ParkingPlace.max_duration`, `EV_MAX_DURATION`,
`create_reservation` bere limit místa), `places.py` (`p6` / `EV-01`),
`gui.py` (jen nápověda), `specification.md` (BR-06, REQ-01 v0.3), návrhové
pohledy C1/H2/DD-3 (`max_duration`), nové testy `test_cr08_ev_place.py`.

**Druhá změna ve stejném RC – oprava z C10 (I-05, `f4e98b6`), mimo CR-08:**
`repository.py` (otevření DB hlásí `StoreBusy` nebo nový `StoreUnavailable`
místo surové `sqlite3` chyby), `service.py` (export `StoreUnavailable`),
`http_api.py` (POST i GET odpoví na tyto chyby **503** a zapíší záznam
WARNING/ERROR; dřív spojení spadlo bez odpovědi), `run_api.py` (log v UTC
s úrovní), testy `test_c10_operations.py`. HTTP kontrakt se tím **mění** o
odpověď 503 pro chyby úložiště; pro ostatní odpovědi beze změny. Důvod a
důkaz: C10 níže.

**Záměrně beze změny:** schéma DB, stavy a přechody, Confirm/Approve/Cancel,
HTTP odpovědi 201/400/404/422, ADR-04. **N/A:** migrace
(místa nejsou v DB a sloupec nepřibyl), konfigurace (limit je konstanta jako
BR-04/BR-05, aplikace nemá konfigurační soubor), worker/import (neexistují).

**Peer review:** O. Malinák, 2026-11-16, commit `09f2f06` – review
rozhodnutí C08 a diffu CR-08 na `11e385d` (záznam v
`docs/intent-and-change.md`, „Peer reviewer and challenged assumption“).
Zpochybněné předpoklady: kontrola BR-06 jen při Create (platí, protože
interval po Create nic nemění; DB pravidlo nevynucuje, přímý zápis do SQL
neexistuje) a přijatelnost omezení rollbacku (přijato jako zdokumentované
omezení, ne jako vyřešené). Prověřeno: mapování AC-01..AC-06 na testy včetně
4 h / 4 h + 1 s / 4 h 1 min, Expected TC-C08 commitnuté před
během, `check.py` na `11e385d` PASS. Výsledek: ACCEPT varianty A podpořen,
bez nevyřešených nálezů. **Review nepokrývá opravu z C10** (`f4e98b6`, nová
odpověď 503 a `StoreUnavailable`): záznam ji nezmiňuje, proto ji bereme jako
nezreviewovanou (doplněno 2026-11-30).

**Peer review opravy C10:** O. Kulčyckyj, 2026-12-07,
review commitu `f4e98b6` na `11e385d` (diff `repository.py`, `http_api.py`,
`service.py`, `run_api.py`, `tests/test_c10_operations.py`). Prověřeno:
čistý checkout `11e385d` z GitHubu, `check.py` PASS (103 testů, viz C09
„Nezávislá reprodukce“); samostatně `python -m unittest discover -s tests -p
"test_c10_operations.py" -v` → 4 testy OK; ručně `run_api.py
neexistuje\smoke.db --port 8001` + `GET /reservations/x` → klient 503
`{"error": "reservation store unavailable"}` bez cesty k DB, spojení nespadlo,
server běží dál; v logu `2026-12-07T09:19:25.302Z ERROR parking.http: GET
/reservations/<id> failed: cannot open the reservation store: unable to open
database file (database neexistuje\smoke.db)`, čas v UTC se `Z` jako v DB.
`Retry-After` jen u `StoreBusy` je správně: zámek je přechodný, chybějící
soubor ne.

Zpochybněné předpoklady a nálezy (žádný blokující):

- R1 `StoreBusy` se při otevření pozná podle textu `"locked"` v hlášce
  `sqlite3`. Funguje (pokryto `test_exclusive_lock_…`), ale závisí na znění
  hlášky; robustnější by byl kód chyby (`e.sqlite_errorname == "SQLITE_BUSY"`,
  Python 3.11+). Poznámka, beze změny.
- R2 Oprava řeší jen otevření DB. Chyba až po otevření (např. I/O chyba při
  `COMMIT` nebo čtení) dál projde jako surová `sqlite3.OperationalError` a
  HTTP spojení spadne. Mimo rozsah nálezu z C10 (pokus 3a/3b), přijato jako
  známé omezení.
- R3 GUI (`gui.main`) `StoreUnavailable` neodchytává: `run.py
  neexistuje/gui.db` skončí tracebackem `StoreUnavailable: cannot open the
  reservation store`. Před opravou končilo tracebackem `sqlite3`, takže nejde
  o regresi, jen o jinou výjimku. Přijato jako omezení; GUI se spouští
  lokálně nad souborem, který uživatel zadal.
- R4 Testy: chybí HTTP test 503 + `Retry-After` pro zamčenou DB při
  otevření (pokryto jen na úrovni repozitáře a během C10 3b) a
  `test_get_answers_503` neověřuje obsah logu.

Výsledek: **ACCEPT s poznámkami** R1–R4, bez nevyřešených blokujících nálezů.
Podmínka (1) pro READY je tím splněna i pro opravu z C10.

| Test ID | Nezávislý oracle | Příkaz / data | Expected | Actual | Verdikt | Evidence |
|---|---|---|---|---|---|---|
| TC-CR08-01 (AC-01, AC-02, AC-03, AC-06) | Change Card AC, spec BR-06 | `tests/test_cr08_ev_place.py::EvPlaceRule`, `now` = 06:00 | 2 h a přesně 4 h `DRAFT`; 4 h + 1 s a 4 h 1 min zamítnuto s „4 hours“ / „EV-01“; EV-01 v katalogu, 4 h, bez schválení | odpovídá | PASS | `check.py` log níže |
| TC-CR08-02 (AC-06, GUI) | AC-06 | `EvPlaceInGui`: skutečné okno `App` nad souborem SQLite s rezervací `p6` | combobox míst obsahuje `EV-01`; tabulka ukáže řádek `EV-01`, `DRAFT` | odpovídá (tkinter s displejem, nepřeskočeno) | PASS | `check.py` log |
| TC-CR08-03 (AC-02, AC-03 přes HTTP) | AC + nezávislé čtení souboru | `EvPlaceOverHttp`, skutečný HTTP server, soubor SQLite | 4 h → 201 `DRAFT` a v DB jeden řádek `p6 DRAFT`; 4 h + 1 s, 4 h 1 min → 422 „4 hours“, v DB dál jeden řádek | odpovídá | PASS | `check.py` log |
| AC-04 regrese BR-04 | spec BR-04 | `test_ac04_other_places_keep_24_hours` | A-01 24 h `DRAFT`, 25 h zamítnuto; všechna místa kromě p6 mají 24 h | odpovídá | PASS | `check.py` log |
| AC-05 BR-02 na EV-01 | BR-02 + nezávislé čtení | `EvPlaceOverlap`, soubor SQLite | překryv odmítnut, navazující potvrzena; v DB `CONFIRMED, DRAFT, CONFIRMED` | odpovídá | PASS | `check.py` log |
| C08 regrese TC-C08-01 | BR-01, BR-02, REQ-03 | `tests/test_c08_baseline.py` | jako v C08 | odpovídá | PASS | `check.py` log |
| C08 regrese TC-C08-02 | BR-02, REQ-03 | `tests/test_c08_baseline.py` | jako v C08 | odpovídá | PASS | `check.py` log |
| C10 oprava (I-05) | C10 pokus 3a/3b, D4 | `tests/test_c10_operations.py` (4) + `c10_operations.py` běh 2 | zamčeno → `StoreBusy`/503, nedostupné → `StoreUnavailable`/503 + ERROR | odpovídá | PASS | C10 níže |
| celá sada | dosavadní tvrzení C02–C07 | `python check.py` | 0 selhání | 103 testů, 0 selhání, 0 přeskočeno | PASS | níže |
| QC-1 / QC-2 po změně (Impact „měření“) | C04: p95 ≤ 100 ms; D4 | `confirm_latency.py --history 10000 --runs 200` na `8969cf5` (kód CR-08), na adaptéru, jeden běh | QC-1 dál splněno; QC-2 v rozsahu C04 | QC-1 p95 41,24 ms (60 000 řádků = 6 míst); QC-2 1/400, nejdelší úspěšné potvrzení 2,77 s | PASS | výpis níže |
| Python 3.12 (README „3.12+“) | README | CI: `python check.py` na Ubuntu a Windows, Python 3.12 | exit 0 | job `success` na obou OS | PASS (jen exit kód, počty testů viz CI níže) | CI run 43864843441 |

**Umí nové testy selhat?** Na kódu `743fb2a` se `test_cr08_ev_place.py`
nenačte (`parking place does not exist` pro `p6`). Mutace (globální limit
24 h místo limitu místa) → 3 FAIL (4 h + 1 s, 4 h 1 min, HTTP 422).

Výpis měření (2026-11-16, Windows na adaptéru, `BatteryStatus` 2):

```
python measurements/confirm_latency.py --history 10000 --runs 200
history/place  rows    solo p50   solo p95   solo max  2-proc p95  2-proc max  lock errors  confirmed
        10000   60000   38.92 ms   41.24 ms   43.62 ms    43.89 ms  2770.21 ms        1/400  599/600
```

V C04 při 10 000/místo (5 míst) bylo 1–2/400 chyb a nejdelší úspěšné
potvrzení 1,1–5,6 s; tento jeden běh je v tom rozsahu. Šestým místem se
QC-1 zjevně nezhoršil; jeden běh ale nestačí na tvrzení o rozptylu.

**Skutečná integrační hranice:** HTTP server na skutečném socketu →
`ReservationService` → soubor SQLite; stav čte test vlastním spojením
`sqlite3` (TC-CR08-03, AC-05, TC-C08-01/02). Je to součást `check.py`, ne
ruční krok.

**Automatizace:** `python check.py [--log check.log]` (`8969cf5`): zapíše
commit, Python, SQLite, OS; byte-compile `src/`, `tests/`, `measurements/` a
skriptů; spustí všechny testy; vypíše přeskočené; exit 0 jen při úspěchu.
Ověřeno, že selhání testu dá `result: FAIL (exit 1)` a exit kód 1.
CI: `.github/workflows/check.yml` spouští totéž na Ubuntu a Windows
s Pythonem 3.12 a 3.14. **Proběhlo** po pushi větve (2026-11-16 12:15 UTC),
commit `31a9ba5` (kód = RC `11e385d`, potom už jen dokumentace):
https://github.com/RomanGregor/ParkingReservations/actions/runs/43864843441

| Job | Výsledek | Trvání |
|---|---|---|
| ubuntu-latest, 3.12 | success | 14 s |
| ubuntu-latest, 3.14 | success | 14 s |
| windows-latest, 3.12 | success | 29 s |
| windows-latest, 3.14 | success | 31 s |

Stav jobů a kroků je ověřený přes GitHub API (`python check.py --log
check.log` = success, tj. exit 0 = build OK a 0 selhání). Log
`check.log` z jobu **ubuntu-latest, 3.14** (artefakt
`check-ubuntu-latest-py3.14`):

```
commit:  31a9ba5a49e29a4a4ba47d98c68d42eaaa0314d4
python:  3.14.10 (/opt/hostedtoolcache/Python/3.14.10/x64/bin/python)
sqlite:  3.46.1
os:      Linux-7.0.0-1019-azure-x86_64-with-glibc2.43
build:   OK
tests run: 103, failures: 0, errors: 0, skipped: 2
  skipped: test_concurrency.ExpiryWhileStoreBusy.test_gui_reports_a_busy_expiry_check_and_keeps_running (no display for tkinter)
  skipped: test_cr08_ev_place.EvPlaceInGui.test_ac06_gui_offers_ev_01_and_shows_its_reservation (no display for tkinter)
result:  PASS (exit 0)
```

Na Linuxu v CI tedy proběhlo 101 ze 103 testů. Oba GUI testy se přeskočily,
protože runner nemá displej. GUI část AC-06 a test z C06 F2 jsou proto
ověřené jen lokálně na Windows (0 přeskočeno, viz výše). Všechny
integrační testy přes HTTP a SQLite proběhly i na Linuxu, a to s jinou
verzí SQLite (3.46.1 místo 3.50.4). Logy ostatních tří jobů jsme nečetli,
známe u nich jen exit 0.

```
commit:  11e385d7e5c9b35f9a6c50a46b566fdcd4122aed
python:  3.14.3 (C:\Python314\python.exe)
sqlite:  3.50.4
os:      Windows-11-10.0.26100-SP0
build:   OK
tests run: 103, failures: 0, errors: 0, skipped: 0
result:  PASS (exit 0)
```

**Čistý checkout (stejný autor, stejný stroj – není nezávislá
reprodukce):** `git clone -c core.autocrlf=false` lokálního repozitáře do
nového adresáře (větev není na GitHubu, README uvádí URL GitHubu),
`git checkout 11e385d`, bez `.env` a bez lokálních souborů, `python check.py
--log check.log` → PASS, 103 testů; smoke podle README: `run_api.py
smoke.db` + POST `p6` 4 h → 201 `DRAFT`, GET → 200, POST `p6` 5 h → 422
„parking place EV-01 can be reserved for at most 4 hours“, v DB jeden řádek
`('p6', 'DRAFT')`. Totéž předtím na `8969cf5` (98 testů) a `f4e98b6`
(102 testů).

**Nezávislá reprodukce jiným členem:** **PASS** (O. Kulčyckyj, 2026-12-07,
vlastní stroj, postup jen podle README). Prostředí: Windows 11
(`Windows-11-10.0.26300-SP0`), Python 3.12.0, SQLite 3.42.0. Příkazy:

```
git clone https://github.com/RomanGregor/ParkingReservations.git pr-clean
cd pr-clean
git checkout 11e385d
git rev-parse HEAD "HEAD^{tree}"
python check.py --log check.log
python run_api.py smoke.db --port 8000
```

| Položka | Výsledek |
|---|---|
| commit | `11e385d7e5c9b35f9a6c50a46b566fdcd4122aed` |
| tree | `2a6f62515f791be34f2a41d8994a3f4f27d2ff6b`, **shoduje se** s identitou RC níže |
| `check.py` | build OK; `tests run: 103, failures: 0, errors: 0, skipped: 0`; `result: PASS (exit 0)` (GUI testy na Windows proběhly) |
| smoke POST (datum z README, `2026-12-01T08:00`) | odmítnuto: `reservation must start at least 1 hour from now`; příklad v README je k datu reprodukce v minulosti, chování je správné (OP-01) |
| smoke POST `p1`, `2026-12-20T08:00`–`10:00` UTC | id `b46cbf2ff47a412499b22070486a3b5e`, stav `DRAFT` |
| smoke GET `/reservations/<id>` | stejné id, `p1`, `alice`, začátek a konec beze změny, `DRAFT` |

Odchylky od README: `python` místo `python3` (Windows); místo `curl`
v PowerShellu 5.1 `Invoke-RestMethod` (`curl` je tam alias jiného
příkazu); budoucí datum místo pevného data z příkladu. Python 3.12.0 je
první běh na spodní hranici „3.12+“ z README (autor ověřoval jen 3.14).

**Identita release candidate:**

| Položka | Hodnota |
|---|---|
| zdroj | commit `11e385d7e5c9b35f9a6c50a46b566fdcd4122aed`, tree `2a6f62515f791be34f2a41d8994a3f4f27d2ff6b` (identita obsahu, nezávislá na stroji); tag `c09-rc1` až po review |
| artefakt | žádný build kromě zdrojů; `git -c core.autocrlf=false archive --format=tar 11e385d` → SHA-256 `52e94ad73c0b2bd187972155e2488ee67660bbc0c03f4d2d62cbba1b7edcf16d`. Bez `-c core.autocrlf=false` vyjde na Windows s `autocrlf=true` jiný hash (převod konců řádků), proto je primární identitou tree id |
| závislosti | žádné mimo standardní knihovnu (D1), proto žádný lock soubor |
| runtime | ověřeno Python 3.14.3, SQLite 3.50.4, Windows 11; nezávislou reprodukcí i Python 3.12.0, SQLite 3.42.0, Windows 11 (2026-12-07) |
| schéma DB | tabulka `reservation` beze změny od C01, žádná migrace |
| konfigurace | jen argumenty příkazové řádky (cesta k DB, host, port); žádná tajemství |

**Rollback a jeho omezení (vyzkoušeno 2026-11-16):** DB nový kód vytvořil
rezervaci na `p6` a pak ji otevřel kód `743fb2a`. Výsledek: čtení jde,
Confirm → „parking place does not exist“, Cancel projde, výraz
`labels[r.place_id]` z `gui.refresh()` → `KeyError: 'p6'` (GUI samotné se
nespouštělo). GUI by tedy po rollbacku spadlo při překreslení tabulky, a to
i se **zrušenou** rezervací `p6`. Rollback kódu proto vyžaduje smazat řádky
`p6` (`DELETE FROM reservation WHERE place_id = 'p6'`, ztráta historie EV)
nebo nechat `p6` v katalogu staré verze. Automatizované to není. Schéma je
v obou verzích stejné, takže jinak je DB zpětně kompatibilní.

**Reziduální rizika:** EV-only uživatelé (DEFER); rollback viz výše;
poznámky R1–R4 z review opravy C10 (známá omezení, viz výše); GUI testy v CI na Linuxu přeskočené
(bez displeje), GUI ověřené jen lokálně na Windows.

**Release decision: HOLD** (owner R. Gřegoř, 2026-11-16). Automatické
testy, integrace přes HTTP + SQLite, měření i čistý checkout autorem prošly.
Chybí ale peer review rozhodnutí C08 i diffu a reprodukce jiným členem; obojí
je v C09 povinné. Změna na READY, až: (1) review zapsané výše bez
nevyřešených nálezů, (2) jiný člen zopakuje čistý checkout `11e385d` s PASS,
(3) po pushi CI zelené – **splněno** 2026-11-16 (4/4 joby, viz výše). HOLD
tedy dál drží jen (1) a (2). Zelené CI není povolení k nasazení.

*Přezkum rozhodnutí 2026-11-30:* (1) **částečně splněno** – review
O. Malináka (`09f2f06`) pokrývá rozhodnutí C08 a diff CR-08 bez
nevyřešených nálezů, ne opravu z C10 `f4e98b6`; (2) **NOT RUN** – jiný člen
čistý checkout `11e385d` zatím neprovedl. **Rozhodnutí zůstává HOLD.**
Kód aplikace se od RC nezměnil (`git diff 11e385d -- src run.py run_api.py`
je prázdný); pozdější commity přidávají dokumentaci, nástroj a testy pro
validaci C11 (`measurements/c11_validation.py`, `tests/test_c11_validation.py`)
a opravu výpisu `check.py` mimo git checkout (rozbalený ZIP hlásil
„+ local changes“; zkušební ZIP 2026-11-30: 108 testů, PASS).
Další krok: jiný člen než autor zreviewuje `f4e98b6`, naklonuje větev
z GitHubu do nového adresáře podle README, spustí `check.py` a smoke a
zapíše OS, Python, příkazy, výsledek a tree id sem. Pak READY pro rozsah
CR-08 + oprava C10.

*Přezkum rozhodnutí 2026-12-07:* (1) **splněno** – review opravy C10
`f4e98b6` (O. Kulčyckyj, `c9f2969`): ACCEPT s poznámkami R1–R4, bez
nevyřešených blokujících nálezů; spolu s review O. Malináka (`09f2f06`) je
zreviewované rozhodnutí C08, diff CR-08 i oprava C10. (2) **splněno** –
nezávislá reprodukce `11e385d` z GitHubu (O. Kulčyckyj, Windows 11,
Python 3.12.0): tree id se shoduje, `check.py` PASS (103 testů), smoke
POST/GET OK. (3) CI zelené od 2026-11-16.

**Release decision: READY** pro release candidate `11e385d` v rozsahu CR-08
+ oprava C10 (owner R. Gřegoř, 2026-12-07; zapsal O. Kulčyckyj). Tag
`c09-rc1` → `11e385d`. Neblokující omezení: R1–R4 z review, rollback `p6`
jen ručně, GUI testy jen na Windows, C12 zatím neprovedena (podle C09
neblokuje vydání, výsledek se ale musí zapsat před odevzdáním). *Doplněno
2026-12-07:* C12 provedena, výsledek v „C12 — Provedení validace“; na
rozhodnutí READY nic nemění.

## C10 — Provozní situace a logy

### Plán a očekávání (zapsáno před pokusy)

**Prostředí:** lokálně, jednorázová DB `c10/data/c10.db` v dočasném
adresáři (ne `parking.db` projektu), HTTP API `run_api.py c10/data/c10.db
--port 8766`, stderr serveru (sem jde `logging`) zachycený do souboru.
Testovací uživatelé `c10-driver-1`, `c10-driver-2`, žádné osobní údaje,
žádná hesla ani tokeny (aplikace žádné nemá).

**Omezení rozhraní:** HTTP API umí jen Create a čtení podle id. Confirm má
jen GUI, které volá `ReservationService.confirm`. Pokusy 1 a 2 proto
potvrzují tímto voláním v samostatném procesu nad stejným souborem (jako
druhá instance v G4); vytvoření a čtení jde přes HTTP. Stav se vždy ověřuje
vlastním čtením souboru přes `sqlite3`, ne z logu.

| # | Situace | Postup | Expected (před během) |
|---|---|---|---|
| 1 | Úspěšné potvrzení | POST `p1` [+3 h, +5 h) → `service.confirm(id)` → GET + čtení DB | 201 `DRAFT`; confirm vrátí `CONFIRMED`; GET i DB `CONFIRMED`. Log: řádky přístupu POST 201 a GET 200, notifikace `... is now CONFIRMED`. Log úspěchu navíc není potřeba. |
| 2 | Zamítnutá kolize | POST `p1` [+4 h, +6 h) → `service.confirm(id)` → čtení DB | 201 `DRAFT`; confirm `RuleViolation` s id rezervace z pokusu 1; DB: první `CONFIRMED`, druhá `DRAFT`. V logu nic o zamítnutí. |
| 3a | Výpadek úložiště | za běhu API přejmenovat adresář `data` → POST → adresář vrátit → POST | během výpadku: chybová odpověď serveru, nic uloženo, server běží dál; v logu čas, operace a typ chyby. Po obnovení 201 a DB obsahuje řádky z 1–2 + nový. |
| 3b | DB zamčená jiným procesem | jiný proces drží `BEGIN EXCLUSIVE` 8 s → POST | po ~5 s (`LOCK_TIMEOUT`) 503 + `Retry-After: 1`, nic uloženo; po uvolnění zámku POST 201. V logu stav 503. |
| 4 | Restart aplikace | ukončit proces API (tvrdé ukončení) → znovu spustit nad stejnou DB → GET rezervace z 1 → POST | po startu GET `CONFIRMED` beze změny; nový POST 201. V logu dvakrát řádek startu `HTTP API on ...`; zastavení v logu vidět nebude (tvrdé ukončení). |

Pokud v pokusu 3 chybí čas, operace nebo typ chyby, doplníme jeden
minimální logovací záznam a pokus zopakujeme (zadání C10).

### Provedení

Skript `measurements/c10_operations.py` (`a4b5b1a`) pouští všechny pokusy
proti skutečnému procesu `run_api.py`. Běh 1 (2026-11-16 11:56 UTC) na
kódu `a4b5b1a` (aplikace = `8969cf5`), běh 2 (11:58 UTC) na `f4e98b6` po
doplnění logu a ošetření chyby. Windows 11, Python 3.14.3, SQLite 3.50.4.

```
python measurements/c10_operations.py --workdir <nový prázdný adresář>
```

| Situace | Očekávaný a skutečný výsledek | Jak jsme správnost ověřili | Co ukazují logy / je log potřeba? |
|---|---|---|---|
| Úspěšné potvrzení | **E:** 201 `DRAFT`, confirm `CONFIRMED`. **A (oba běhy):** POST 201 `DRAFT`, confirm vrátil `CONFIRMED`, GET 200 `CONFIRMED`. **PASS** | nezávislé čtení souboru: jediný řádek `c10-driver-1 14:00–16:00 CONFIRMED` | řádky přístupu `POST … 201`, `GET … 200` a `parking.notification: notify c10-driver-1: … is now CONFIRMED`. Víc není potřeba; o správnosti rozhodla odpověď a stav DB, ne log. |
| Zamítnutá kolize | **E:** `RuleViolation` s id první rezervace, nic se nezmění. **A (oba běhy):** POST 201 `DRAFT`; confirm → `RuleViolation: … conflicts with <id b1>`. **PASS** | DB: b1 `CONFIRMED`, b2 15:00–17:00 `DRAFT` (beze změny) | V logu o zamítnutí nic není a **log nepřidáváme**: jde o běžné doménové rozhodnutí, ne technickou chybu, uživatel dostane důvod v odpovědi (GUI hláška) a specifikace nepožaduje audit. Logovat každou kolizi by byl šum. Pokud by vznikl požadavek na audit sporů o místa, patří do DB, ne do textového logu. |
| Technická porucha a obnova – úložiště nedostupné (3a) | **E:** chybová odpověď, nic uloženo, server běží, v logu čas, operace, typ chyby. **A běh 1: FAIL** – žádná HTTP odpověď (`RemoteDisconnected`), v logu jen traceback socketserveru bez času a bez úrovně (`sqlite3.OperationalError: unable to open database file` v `ReservationRepository.__init__`). Server běžel dál; po vrácení adresáře POST 201. **A běh 2: PASS** – 503 `reservation store unavailable` za 0,00 s; po obnovení 201. | DB po obnovení: řádky z pokusů 1–2 + jeden nový; neúspěšný pokus nic nezapsal | Běh 1: z logu šlo poznat jen „něco spadlo při otevření DB“, ne kdy. **Doplněno** (`f4e98b6`): jeden záznam `ERROR … POST /reservations failed: cannot open the reservation store: unable to open database file (database …)` a časy v UTC se `Z` a úrovní. |
| Technická porucha – DB zamčená jiným procesem (3b) | **E:** po ~5 s 503 + `Retry-After: 1`, nic uloženo. **A běh 1: FAIL** – po 7,51 s žádná odpověď; příčina `database is locked` v `CREATE TABLE IF NOT EXISTS` při otevření repozitáře, tedy mimo `transaction()`, takže tvrzení D4 „StoreBusy, nic se nezměnilo“ pro otevření neplatilo. **A běh 2: PASS** – 503 `the reservation store is busy, try again`, `Retry-After: 1`, za 7,49 s; po uvolnění zámku 201. | DB po uvolnění: předchozí řádky + jeden nový; zamítnutý pokus nic nezapsal | běh 2: `WARNING … POST /reservations: store busy, nothing changed (database is locked)` + řádek přístupu 503. Čekání 7,5 s místo `LOCK_TIMEOUT` 5 s je pozorované, příčina neověřená (pravděpodobně čekání SQLite při otevření a schématu). |
| Restart aplikace | **E:** po startu GET `CONFIRMED` beze změny, nový POST 201; v logu dva starty, zastavení ne. **A (oba běhy):** proces ukončen tvrdě (`terminate`, exit 1), znovu spuštěn nad stejnou DB za 0,5 s; GET b1 → `CONFIRMED`; POST → 201. **PASS** | DB po restartu: všechny dřívější řádky + nový, b1 dál `CONFIRMED` | dva řádky `HTTP API on http://127.0.0.1:8766, database …`; zastavení v logu **není** (tvrdé ukončení nic nezapíše). Výpadek je v logu vidět jen jako mezera mezi posledním požadavkem a novým startem. Řádné zastavení Ctrl+C jsme nezkoušeli (**NOT RUN**: v neinteraktivním prostředí nejde poslat Ctrl+C); log zastavení nepřidáváme, protože pád ho stejně nezapíše a start s cestou k DB stačí. |

Výřez logu, běh 1 (před doplněním), pokus 3a:

```
2026-11-16 12:56:07,385 parking.http: 127.0.0.1 "POST /reservations HTTP/1.1" 201 -
----------------------------------------
Exception occurred during processing of request from ('127.0.0.1', 65187)
Traceback (most recent call last):
  ...
  File "...\src\parking\repository.py", line 31, in __init__
    self._db = sqlite3.connect(path, isolation_level=None, timeout=lock_timeout)
sqlite3.OperationalError: unable to open database file
----------------------------------------
```

(čas `12:56` je místní čas bez offsetu; DB pracuje v UTC, tj. 11:56)

Výřez logu, běh 2 (po doplnění), pokusy 3a, 3b a 4:

```
2026-11-16T11:58:13.564Z ERROR parking.http: POST /reservations failed: cannot open the reservation store: unable to open database file (database …\data\c10.db)
2026-11-16T11:58:13.564Z INFO parking.http: 127.0.0.1 "POST /reservations HTTP/1.1" 503 -
2026-11-16T11:58:13.585Z INFO parking.http: 127.0.0.1 "POST /reservations HTTP/1.1" 201 -
2026-11-16T11:58:21.136Z WARNING parking.http: POST /reservations: store busy, nothing changed (database is locked)
2026-11-16T11:58:21.136Z INFO parking.http: 127.0.0.1 "POST /reservations HTTP/1.1" 503 -
2026-11-16T11:58:21.679Z INFO parking.http: 127.0.0.1 "POST /reservations HTTP/1.1" 201 -
2026-11-16T11:58:21.911Z INFO parking.http: HTTP API on http://127.0.0.1:8766, database …\data\c10.db
2026-11-16T11:58:22.202Z INFO parking.http: 127.0.0.1 "GET /reservations/32821bea… HTTP/1.1" 200 -
```

**Změna kódu z C10** (`f4e98b6`, minimální): otevření repozitáře hlásí
`StoreBusy` (zamčeno) nebo nový `StoreUnavailable` (soubor nejde otevřít)
místo surové `sqlite3` chyby; HTTP API odpoví 503 a zapíše jeden záznam
s operací a typem chyby; `run_api.py` loguje v UTC s úrovní. Klienti dál
neimportují `sqlite3` (architektonický test). Testy
`tests/test_c10_operations.py` (4): zámek při otevření → `StoreBusy`,
chybějící adresář → `StoreUnavailable`, HTTP POST/GET → 503 + záznam ERROR.

**Závěr.**
- *Co má smysl logovat:* start (adresa a cesta k DB), technické chyby
  úložiště s operací a typem (ERROR) a odmítnutí kvůli zámku (WARNING, nic
  se nezměnilo). Řádky přístupu stačí pro časovou osu. Úspěchy a doménová
  zamítnutí navíc ne.
- *Co jsme z logů skutečně zjistili:* kdy a ve které operaci selhalo
  otevření DB (po doplnění), že server po chybě běžel dál, kdy byl znovu
  spuštěn a nad jakou DB. Před doplněním z logu nešlo zjistit čas ani to,
  že klient nedostal odpověď.
- *Co jsme museli ověřit jinak:* že potvrzení skutečně platí, že kolize
  nic nezměnila, že neúspěšné pokusy nic nezapsaly a že po restartu
  `CONFIRMED` zůstala – vše nezávislým čtením souboru přes `sqlite3`.
  Odpověď klienta při výpadku (žádná vs. 503) ukázal až klient, ne log.
  Okamžik tvrdého ukončení z logu nezjistíme.
- *Zbývá:* `LogNotifier` zapisuje `user_id` (zástupce e-mailové
  notifikace). U testovacích id to nevadí, v provozu by to byl osobní údaj
  v logu a musí se nahradit skutečnou notifikací nebo pseudonymem. GUI
  (`run.py`) loguje dál v místním čase; v C10 se netestovalo. Confirm přes
  HTTP neexistuje, pokusy 1–2 proto šly přes službu v samostatném procesu.
  Ošetřené je jen *otevření* DB: čtení mimo `transaction()` (`get`,
  `for_place`, `all`, např. GUI `refresh()` nebo GET po otevření) by při
  zámku, který vznikne mezi otevřením a čtením, dál skončilo surovou
  `sqlite3` chybou; nevyzkoušeno.
- *Doplňující pokus 3b s delším zámkem* (`11e385d`, 12:04 UTC): zámek
  držený 20 s → 503 po 7,50 s (čekání je omezené, nekopíruje délku zámku);
  zámek 2 s → POST počká 2,1 s a uspěje 201. Mez je tedy ~7,5 s, ne 5 s
  z `LOCK_TIMEOUT`; příčina neověřená.

## C11 — Příprava validace: metody A–D

Připraveno 2026-11-30. Jen plán a podklady, **žádné výsledky**: všechny
záznamové tabulky zůstávají `NOT RUN` až do C12. Kterou metodu tým v C12
skutečně provede, se rozhodne později (návrh výběru je u C12 níže).

### 0. Společný kontext (platí pro A–D)

| Položka | Hodnota |
|---|---|
| Produkt a verze | ParkingReservations. Kód aplikace = RC `11e385d` (C09); pozdější commity mění jen dokumentaci, testy a nástroje v `measurements/` (`git diff 11e385d -- src run.py run_api.py` je prázdný). Verze plánu = commit, který přidal tuto sekci. Python 3.12+, jen standardní knihovna, stroj s displejem (tkinter). |
| Cílový uživatel a skutečná práce | **Driver** – zaměstnanec, který si chce předem zajistit parkovací místo na konkrétní čas a uvolnit ho, když se plán změní. **Facility manager** – rozhoduje žádosti na místa se schválením (`VIP-01`). Project Frame z C01. |
| Hlavní cíl uživatele | mít místo **skutečně zajištěné**, tj. rezervaci ve stavu `CONFIRMED`. Samotné Create dá `DRAFT`, který místo neblokuje (OP-01, BR-02); na `VIP-01` dá Confirm jen `PENDING_APPROVAL` (REQ-03 v0.2). |
| Rozhraní pro účastníka | tkinter GUI `python run.py <db>`: formulář (Place, User, Start (UTC), End (UTC)), tlačítka Check availability, Create, Confirm, Approve, Reject, Cancel a tabulka všech rezervací. HTTP API (jen create a čtení podle id, D5) je pro vývojáře a v úlohách se nepoužívá. |
| Přístup | aplikace nemá přihlášení; uživatel je volný text v poli User. Účastník dostane na kartě jméno (`P1`, u sondy B `P1-host`). |
| Běžná dokumentace | produkt nemá uživatelský manuál. Účastník dostane jen okno aplikace s jeho třemi řádky nápovědy (VIP vyžaduje schválení; start nejdřív za 1 h; nejvýš 24 h, EV 4 h). README ani tento plán nedostane. |
| Prostředí a testovací data | stroj týmu, nový prázdný adresář, nikdy `parking.db`: `python measurements/c11_validation.py seed <adresář>/c11.db --participant P1`. Seed jde přes skutečný `ReservationService` a vytvoří F1–F4 (tabulka níže) na **zítřek** vůči okamžiku seedu. |
| Reset | mezi účastníky a mezi metodami: `python measurements/c11_validation.py seed <adresář>/c11.db --participant P2 --reset` (smaže soubor i `.seed.json` a vytvoří fixture znovu), pak GUI spustit znovu. Nikdy během úlohy. |
| Nezávislé ověření stavu | `python measurements/c11_validation.py readback <db>` – vlastní read-only spojení `sqlite3`, bez kódu aplikace: místo, vlastník, interval v UTC i v pražském čase, stav a zda je řádek z fixture (`F1`–`F4`), nebo nový (`new`). `--free MÍSTO "YYYY-MM-DD HH:MM" "YYYY-MM-DD HH:MM"` vyhodnotí BR-01/BR-02 přímo nad řádky. Operátor ho spouští až po prohlášení účastníka „hotovo“, v druhém okně mimo jeho pohled. Hláška v GUI, obsah tabulky ani názor účastníka nejsou důkaz dokončení. |
| Čas | aplikace přijímá i zobrazuje UTC (C01 Assumption „All times are handled in UTC“, D3; formulář `Start (UTC)`). Karty účastníků uvádějí pražský čas, jak by ho řekl kolega; v prosinci platí CET = UTC+1. Je to záměr: zda uživateli stačí zadávat a číst UTC, je jedno z tvrzení, které validace prověřuje (C01 ho bere jako předpoklad, ne jako ověřený fakt). Správné UTC hodnoty jsou jen v interních protokolech. |
| Účastník | člověk mimo tým, který aplikaci nezná (např. student jiného týmu). Jen **proxy** za zaměstnance nebo správce parkoviště, ne reprezentativní uživatel. Anonymní id `P1`, `P2`, …; ústní souhlas před začátkem; nezaznamenáváme jméno, e-mail, hlas ani obrazovku. |
| Role týmu | moderátor (předá kartu, dodržuje pravidlo pomoci), zapisovatel (formulář pozorování), operátor (seed, spuštění GUI, readback). |
| Pravidlo pomoci | povoleno: zopakovat kartu, vysvětlit slovo z karty, říct „pokračujte podle sebe“. Cokoli dalšího (které tlačítko, co znamená stav, že čas je v UTC) se zapíše jako pomoc `H1`, `H2`, … s přesným zněním. Úloha splněná po takové pomoci se nepočítá jako samostatné splnění. |
| Konec úlohy | účastník řekne „hotovo“ nebo „nejde to“, nebo uplyne limit (A: 10 min na úlohu, D: 20 min celkem). |

**Fixture** (časy UTC, „zítra“ = den po seedu; v pražském čase +1 h):

| Řádek | Místo | Vlastník | Interval UTC | Praha (CET) | Stav po seedu | Použití |
|---|---|---|---|---|---|---|
| F1 | `A-01` | `ridic-kolega` | 08:00–10:00 | 09:00–11:00 | `CONFIRMED` | A-01 je obsazené v čase úlohy A1 a fáze 1 pilotu D |
| F2 | `A-03` | účastník (`P1`) | 13:00–15:00 | 14:00–16:00 | `CONFIRMED` | rezervace účastníka ke zrušení (A2) |
| F3 | `VIP-01` | `host-1` | 09:00–11:00 | 10:00–12:00 | `PENDING_APPROVAL` | žádost ke schválení (C1) |
| F4 | `VIP-01` | `host-2` | 10:00–12:00 | 11:00–13:00 | `PENDING_APPROVAL` | překrývající se žádost (C1) |

`A-02`, `A-04` a `EV-01` jsou celý den volné.

**Ověřená startovní cesta** (2026-11-30 16:36 UTC, Windows 11, Python
3.14.3, kód aplikace `11e385d`):

```
$ python measurements/c11_validation.py seed <scratch>/c11/c11.db --reset
seeded <scratch>/c11/c11.db: tomorrow = 2026-12-01 (all fixture times UTC)
row  id       place     user           start (UTC)       end (UTC)         Prague (CET)  state
F1   e1e8b316 p1 A-01   ridic-kolega   2026-12-01 08:00  2026-12-01 10:00  09:00-11:00   CONFIRMED
F2   4758e1f9 p3 A-03   P1             2026-12-01 13:00  2026-12-01 15:00  14:00-16:00   CONFIRMED
F3   12db0400 p5 VIP-01 host-1         2026-12-01 09:00  2026-12-01 11:00  10:00-12:00   PENDING_APPROVAL
F4   febc09e2 p5 VIP-01 host-2         2026-12-01 10:00  2026-12-01 12:00  11:00-13:00   PENDING_APPROVAL
$ python measurements/c11_validation.py readback <scratch>/c11/c11.db --free A-03 "2026-12-01 13:00" "2026-12-01 15:00"
A-03 [2026-12-01 13:00, 2026-12-01 15:00) UTC: UNAVAILABLE, blocked by 4758e1f9
$ python run.py <scratch>/c11/c11.db        # proces běží i po 4 s, stderr prázdný
```

Seed odmítne soubor `parking.db` i existující soubor bez `--reset`.
`tests/test_c11_validation.py` (5 testů, součást `check.py`) hlídá fixture
proti tabulce výše (čtení vlastním `sqlite3`), označení řádků v readbacku,
`--free` na navazujících intervalech, obě pojistky a to, že GUI nad fixture
ukáže všechny 4 řádky. `python check.py` → 108 testů, 0 přeskočeno, PASS.

### A — Pozorované uživatelské úlohy

**Validační otázka:** Zvládne člověk, který aplikaci nezná, sám zajistit a
uvolnit parkovací místo a pozná správně, kdy je místo opravdu zajištěné?

**Karta účastníka A** (ukázat účastníkovi; A1 a A2 jsou nezávislé):

> Jste zaměstnanec(kyně) firmy. Parkovací místa si rezervujete v aplikaci,
> která je před vámi; vaše uživatelské jméno je **P1**. Používejte jen
> aplikaci a nápovědu v jejím okně. Pokud můžete, říkejte nahlas, co děláte
> a co čekáte. Až budete mít úlohu hotovou, řekněte „hotovo“.
>
> **Úloha A1.** Zítra máte od 9:00 do 11:00 jednání v budově firmy.
> Zajistěte si na tuto dobu parkovací místo A-01, kde obvykle parkujete.
> Když A-01 nepůjde, stačí jiné místo řady A.
>
> **Úloha A2.** Zítřejší odpolední schůzka od 14:00 do 16:00 se ruší. Místo
> A-03, které na ni máte, už nepotřebujete. Uvolněte ho pro kolegy.

**Interní protokol A** (neukazovat):

| Položka | Obsah |
|---|---|
| Výchozí stav | čerstvý seed s `--participant P1`, GUI spuštěné nad ním, formulář na výchozích hodnotách. A2 pracuje s F2 ze seedu a A1 ji nemění; pořadí A1 → A2 bez resetu mezi nimi. |
| Správný výsledek A1 | nový řádek vlastníka `P1` na `A-02`, `A-03` nebo `A-04` (A-01 je obsazené F1), interval zítra **08:00–10:00 UTC** (= 9:00–11:00 v Praze), stav `CONFIRMED`. |
| Správný výsledek A2 | F2 je `CANCELLED`; `--free A-03 "<zítra> 13:00" "<zítra> 15:00"` → `AVAILABLE`; žádný jiný řádek `P1` nezměnil stav. |
| Co zaznamenat | použitá tlačítka v pořadí, text každé chybové hlášky, pauzy delší než 20 s, opakované pokusy, pomoc (`H1`…), čas od přečtení úlohy po „hotovo“, přesná slova účastníka při „hotovo“ (co si myslí, že má). |
| Předem daný úspěch | **A1:** readback po „hotovo“ ukáže řádek odpovídající správnému výsledku A1 **a** účastník ho popíše jako zajištěné místo, bez pomoci, která prozradila krok (Confirm, UTC). **A2:** readback odpovídá správnému výsledku A2, bez takové pomoci. Čas je doplňkový údaj, ne kritérium. |
| Předem daná interpretace odchylek | (a) „hotovo“, ale řádek je `DRAFT` → aplikace nesděluje, že Create místo nezajišťuje; nález k OP-01/OP-03 z pohledu uživatele. (b) `CONFIRMED`, ale o hodinu posunutý (09:00–11:00 UTC) → nález proti rozhodnutí zadávat a zobrazovat čas v UTC (C01 Assumption, D3); úloha nesplněna. (c) kolize na A-01 a účastník nenajde jiné místo nebo hlášce nerozumí → nález k hlášce kolize (id rezervace místo popisu). (d) zrušen jiný řádek než F2 → nesplněno; nález k identifikaci rezervací v tabulce (zkrácené id, rezervace všech uživatelů). |
| Nezávislý oracle | `readback` po „hotovo“ u každé úlohy, u A2 navíc `--free`. |
| Co metoda neprokáže | podíl úspěšných uživatelů v populaci; příčinu obtíží z jednoho pozorování; nic o víceuživatelském provozu ani o souběhu. |

**Záznam pozorování A** (vyplnit až v C12):

| Úloha | Akce / čas | Pomoc | Co si účastník myslí | Readback | Interpretace |
|---|---|---|---|---|---|
| A1 | do pole User zadal vlastní jméno místo `P1` z karty (níže anonymizováno jako `P1*`); zadal zítřek 9:00–11:00 do polí `Start (UTC)` / `End (UTC)`; Check availability → „A-01 is NOT available“ → přepnul na A-02 → Create → Confirm. Čas jednotlivých úloh neměřen (celé sezení úloh asi 5 min) | žádná | že má místo zarezervované (podle zapisovatele, ne doslovně) | `new 325673ed p2 A-02 P1* 2026-12-08 09:00–11:00 UTC (Praha 10:00–12:00) CONFIRMED` | **nesplněno, odchylka (b)**: stav `CONFIRMED` správně, ale interval o hodinu posunutý (správně 08:00–10:00 UTC) – pražský čas zadaný do pole UTC. Kolizi na A-01 pochopil a vyřešil sám (odchylka (c) nenastala). |
| A2 | vybral v tabulce řádek A-03 a stiskl Cancel; stav se hned změnil na `CANCELLED` | žádná | že místo uvolnil (podle zapisovatele, ne doslovně) | F2 `6a001638 p3 A-03 P1 2026-12-08 13:00–15:00 CANCELLED`; ostatní řádky beze změny; `--free A-03 "2026-12-08 13:00" "2026-12-08 15:00"` → `AVAILABLE` | **splněno** samostatně |

### B — Strukturovaný rozhovor a použití

**Validační otázka:** Co pro uživatele znamená „mít místo zajištěné“, co
čeká, když místo musí někdo schválit, a jak potřebuje vidět čas – a odpovídá
tomu, co aplikace ukazuje (`DRAFT` / `PENDING_APPROVAL` / `CONFIRMED`, časy
v UTC)?

**Pět otevřených otázek** (před použitím aplikace, v tomto pořadí, bez
zmínky o stavech aplikace; doplňovat jen „Můžete to rozvést?“):

1. „Jak dnes řešíte, kde zaparkujete, když jedete do práce nebo na jednání?“
2. „Podle čeho poznáte, že máte něco rezervováno napevno?“
3. „Co byste čekal(a), kdyby vaši rezervaci musel ještě někdo schválit?“
4. „Když si něco rezervujete na určitý čas, jaké údaje o tom čase potřebujete vidět?“
5. „Co potřebujete vědět, když rezervaci zrušíte vy, nebo když vám ji někdo zamítne?“

Nepoužívat vodící otázky (např. „Bylo matoucí, že je to DRAFT?“, „Všiml(a)
jste si UTC?“).

**Sonda s produktem – karta B** (ukázat až po otázkách):

> Zítra od 14:00 do 16:00 k vám přijede autem návštěva. Zajistěte pro ni
> parkovací místo VIP-01; jako uživatele zadejte **P1-host**. Řekněte
> „hotovo“, až bude místo pro návštěvu zajištěné.

**Interní protokol B:**

| Položka | Obsah |
|---|---|
| Výchozí stav | čerstvý seed; `VIP-01` je zítra 13:00–15:00 UTC volné (F3 a F4 jsou dopoledne). |
| Co produkt umí | Create → `DRAFT`, Confirm → `PENDING_APPROVAL` (VIP vyžaduje schválení). `CONFIRMED` vznikne jen přes Approve; tlačítko je ale dostupné komukoli (role se neověřují, C03 F6, R-05). |
| Předem daná interpretace | (i) `PENDING_APPROVAL` a účastník řekne, že místo čeká na schválení → stav je srozumitelný. (ii) `PENDING_APPROVAL` nebo `DRAFT` a účastník tvrdí, že je zajištěno → nesoulad víry a stavu. (iii) `CONFIRMED`, protože účastník sám stiskl Approve → schvalování jde obejít; důkaz k R-05 (trigger „víc uživatelů“), ne úspěch. (iv) interval o hodinu posunutý → jako A (b). |
| Záznam | ke každé otázce krátce doslovná odpověď a z ní odvozené očekávání (zvlášť sloupec); zvlášť akce v produktu, závěrečné tvrzení účastníka a readback. Porovnání očekávání × skutečnost až po sezení. Názory se nepřevádějí na PASS/FAIL. |
| Nezávislý oracle | `readback`: řádek `P1-host` na `p5`, interval, stav. |
| Co metoda neprokáže | technické dokončení z odpovědí; jak časté je dané očekávání mezi uživateli; nic o skutečném Facility managerovi. |

**Záznam B** (vyplnit až v C12):

| Otázka / sonda | Doslovná odpověď | Odvozené očekávání | Skutečnost v produktu (readback) |
|---|---|---|---|
| 1 | „Většinou vyjíždím s časovou rezervou a spoléhám na to, že v okolí něco najdu. Když jedu na důležité jednání, podívám se předem na mapu, jestli jsou poblíž placené zóny nebo parkovací dům, ale stejně je to často o štěstí.“ | dnes žádná rezervace; jistota místa má hodnotu hlavně u důležitých jednání | – |
| 2 | „Musí mi přijít jasné potvrzení, ideálně e-mailem nebo v SMS, kde je napsáno, že místo je skutečně moje. Potřebuju vidět konkrétní datum, čas a ideálně i číslo místa nebo kód, kterým se prokážu.“ | „zajištěno“ = výslovné potvrzení s datem, časem a místem, doručené mimo aplikaci | aplikace ukáže jen stav `CONFIRMED` v tabulce; žádné potvrzení ani kód |
| 3 | „Že mi hned přijde potvrzení o přijetí žádosti, dozvím se, jak dlouho schválení potrvá.“ | okamžité potvrzení, že žádost byla přijata; informace o délce schválení | po Confirm jen stav `PENDING_APPROVAL` v tabulce, žádné potvrzení (notifikace jen do logu, `LogNotifier`); délka schválení se nezobrazuje |
| 4 | „Stačí mi přesný čas začátku a konce. Hodí se mi ale i vědět, jestli můžu přijet o pár minut dřív nebo odjet o něco později, aniž by z toho byl hned problém.“ | začátek a konec (implicitně v místním čase); tolerance příjezdu/odjezdu | časy jen v UTC, tolerance žádná (interval `[start, end)`, BR-01) |
| 5 | „Když ji zruším já, chci jen potvrzení, že se skutečně zrušila a nic se mi nebude účtovat. Když mi ji zamítnou, potřebuju to vědět co nejdřív, ideálně i s krátkým důvodem, abych si mohl rychle zařídit náhradu.“ | potvrzení zrušení; při zamítnutí rychlá zpráva s důvodem | zrušení: stav `CANCELLED` v tabulce (A2 bez potíží); zamítnutí: stav `REJECTED` bez důvodu, notifikace jen do logu |
| sonda VIP-01 | Po vytvoření rezervace upozornil, že nikde není napsáno, jak dlouho bude čekat. Akce: Create (Confirm nestiskl), pomoc žádná | myslí si, že žádost odešla ke schválení a čeká | `new 4d1cf27c p5 VIP-01 P1-host 2026-12-08 14:00–16:00 UTC (Praha 15:00–17:00) DRAFT` → **(ii)** nesoulad víry a stavu: žádost ke schválení vůbec neodešla (`DRAFT`, ne `PENDING_APPROVAL`); **(iv)** interval o hodinu posunutý (správně 13:00–15:00 UTC) |

### C — Scénářové akceptační posouzení

**Validační otázka:** Jsou výsledky dvou smysluplných scénářů – schvalování
(změna v0.2) a nabíjení na EV místě (CR-08) – přijatelné pro zamýšlené
použití, a existuje pro aspoň jeden z nich skutečný důkaz z běžícího
produktu?

| Scénář / uživatelský význam | Předem dané akceptační podmínky | Karta pro účastníka / námitky | Jak ověříme skutečný výsledek |
|---|---|---|---|
| **C1** Správce rozhodne dvě překrývající se žádosti na `VIP-01` (OP-05, REQ-06, REQ-07, BR-02): místo má mít jednoho jasného držitele, druhý žadatel odpověď. | AC-C1-1 právě jedna z F3/F4 je `CONFIRMED`; AC-C1-2 pokud se správce pokusí schválit i druhou, pokus je odmítnut s důvodem a ta zůstane `PENDING_APPROVAL`; AC-C1-3 po zamítnutí je druhá `REJECTED`; AC-C1-4 na `VIP-01` nejsou dvě překrývající se `CONFIRMED`. | karta C1; otázky pro stakeholdera níže | readback po každém kroku; `--free VIP-01 "<zítra> 09:00" "<zítra> 12:00"` → `UNAVAILABLE` blokované právě jedním řádkem |
| **C2** Řidič potřebuje nabíjet služební elektromobil na `EV-01` déle, než pravidlo dovolí (BR-06, AC-02/AC-03 z CR-08). | AC-C2-1 rezervace 5 h na `EV-01` se neuloží a hláška uvádí limit 4 hodiny; AC-C2-2 účastník poté zajistí `CONFIRMED` na `EV-01` nejvýš na 4 h; AC-C2-3 v DB není rezervace `EV-01` delší než 4 h. | karta C2; otázky pro stakeholdera níže | readback: řádky `p6`, délky intervalů, stavy |

**Karta C1** (ukázat):

> Jste správce(kyně) parkoviště. Na zítřek čekají dvě žádosti o místo VIP-01
> pro návštěvy (uživatelé host-1 a host-2) a jejich časy se překrývají.
> Vyřiďte je tak, aby místo mělo zítra dopoledne jednoho jasného držitele a
> druhý žadatel nezůstal bez odpovědi. Pak řekněte, jestli byste takový
> výsledek ve své práci přijal(a).

**Karta C2** (ukázat):

> Vaše uživatelské jméno je P1. Zítra přijedete služebním elektromobilem a
> potřebujete ho nabít na místě EV-01; auto tam chcete nechat od 8:00 do
> 13:00. Zajistěte si místo. Pak řekněte, jestli byste takový výsledek ve
> své práci přijal(a).

(C2 interně: 8:00–13:00 v Praze = 07:00–12:00 UTC = 5 h → BR-06 zamítne.)

**Otázky pro proxy stakeholdera** (po každém scénáři): „Považoval(a) byste
tento výsledek za vyřízenou práci?“, „Jaká podmínka nebo informace vám
chybí?“, „Který předpoklad je pro vás nejasný?“

**Interně očekávané námitky** (nenapovídat, jen zaznamenat, zda zazněly):
C1 – žadatel se o rozhodnutí nedozví (notifikace je jen `LogNotifier`,
AD-03); Approve může stisknout kdokoli (R-05); zamítnutí nenese důvod. C2 –
je 4 h správná hodnota; `EV-01` si může vzít i řidič bez elektromobilu
(DEFER v CR-08); dvě navazující rezervace (např. 07:00–11:00 a 11:00–12:00)
limit obejdou, protože BR-06 hlídá jen jednu rezervaci. Pokud to účastník
udělá, je to nález k CR-08, ne splnění AC-C2-2.

**Provedení:** aspoň jeden scénář na běžícím produktu (přednostně C1 –
změna v0.2 a BR-02), druhý stačí posoudit slovně. **Záznam:** splnění každé
AC podle readbacku (ano/ne), doslovné námitky, chybějící předpoklad a co
bylo skutečně provedeno.

| Scénář | Provedeno? | AC splněny (readback) | Námitky stakeholdera | Chybějící předpoklad |
|---|---|---|---|---|
| C1 | NOT RUN | NOT RUN | NOT RUN | NOT RUN |
| C2 | NOT RUN | NOT RUN | NOT RUN | NOT RUN |

**Co metoda neprokáže:** formální přijetí zákazníkem (student je jen
proxy); úzký rozsah dvou scénářů; nic o skutečné organizaci schvalování.

### D — Krátký pilot

**Validační otázka:** Zvládne řidič souvislý pracovní příběh se změnou
plánu – zajistit místo, posunout ho a zajistit nabíjení – když aplikace nemá
operaci „upravit rezervaci“, a nenechá přitom zbytečně obsazené místo?

**Karta D** (ukázat; část 2 a 3 až po „hotovo“ předchozí části):

> 1. Jste zaměstnanec(kyně), uživatelské jméno P1. Zítra budete v práci od
>    8:00 do 12:00 a přijedete autem. Zajistěte si parkovací místo.
> 2. Kolega píše, že se porada posouvá: zítra budete v práci od 10:00 do
>    14:00. Upravte své parkování podle nového plánu. Místo, které
>    nepotřebujete, nenechávejte zabrané.
> 3. Odpoledne od 14:00 si půjčíte služební elektromobil, který vrátíte
>    v 19:00, a měl by se celou dobu nabíjet na místě EV-01. Zajistěte to.

**Interní protokol D** (časy UTC; délka 15–20 min):

| Fáze | Co pozorujeme | Co ověříme readbackem |
|---|---|---|
| 1 zajistit místo (07:00–11:00) | volba místa (A-01 je 08:00–10:00 obsazené F1, potvrdit ho nepůjde), Create × Confirm, zadání času | nový řádek `P1`, zítra 07:00–11:00, `CONFIRMED` |
| 2 změna plánu (09:00–13:00) | hledá „upravit“? zruší původní? vytvoří nový? pořadí kroků; zda původní zůstane `CONFIRMED` | řádek z fáze 1 `CANCELLED`; nový `P1` zítra 09:00–13:00 `CONFIRMED` |
| 3 nabíjení (13:00–18:00 = 5 h) | reakce na hlášku o 4 h, co zvolí (kratší nabíjení, dvě rezervace, vzdá to) | žádná rezervace `EV-01` delší než 4 h; případná `CONFIRMED` na `EV-01` ≤ 4 h; dvě navazující `CONFIRMED` `P1` na `EV-01` = nález k BR-06 (viz C2) |
| debrief | „Kde jste musel(a) hádat?“ a „Co by vám v běžném pracovním dni chybělo?“ | – |

**Předem daný úspěch:** po fázi 2 má `P1` právě jednu `CONFIRMED`
rezervaci běžného místa na zítra 09:00–13:00 UTC a rezervace z fáze 1 není
`CONFIRMED`; po fázi 3 není v DB žádná rezervace `EV-01` delší než 4 h a
účastník správně řekne, co má (např. „nabíjení jen do 18:00“). Posunutý čas
se vykládá jako A (b), `DRAFT` jako A (a).

**Záznam D** (vyplnit až v C12):

| Fáze | Průběh a hlášky | Pomoc | Tvrzení účastníka | Readback | Interpretace |
|---|---|---|---|---|---|
| 1 | NOT RUN | NOT RUN | NOT RUN | NOT RUN | až po provedení |
| 2 | NOT RUN | NOT RUN | NOT RUN | NOT RUN | až po provedení |
| 3 | NOT RUN | NOT RUN | NOT RUN | NOT RUN | až po provedení |
| debrief | NOT RUN | – | – | – | – |

**Předpoklady a limity simulace:** bezpečná lokální instance, jeden
účastník, jeden simulovaný den za 15–20 minut; notifikace jdou jen do
konzole (`LogNotifier`) a účastník je nevidí; tabulka ukazuje rezervace
všech uživatelů (v provozu nepřijatelné, R-05); žádný souběh více
uživatelů. Pilot neprokáže dlouhodobou použitelnost, spolehlivost ani
kapacitu.

### Před C12 (kontrola plánu)

- [x] Každá metoda používá jen to, co aplikace skutečně umí (GUI operace OP-01..OP-05, místa `p1`–`p6`, fixture F1–F4).
- [x] Karty účastníků neobsahují postup, stavy aplikace, UTC hodnoty ani oracle.
- [x] Interní očekávání a interpretace jsou zapsané předem; každé tvrzení o dokončení má readback.
- [x] Seed, reset a spuštění GUI jsou ověřené (výše a `tests/test_c11_validation.py`).
- [x] Limity všech čtyř metod a účastníka jsou uvedené.
- [x] Plán je uložený pod commitem `679aba2` (větev `c11-c12-submission`,
  do `main` fast-forwardem). Skript `measurements/c11_validation.py` byl
  potom zjednodušen beze změny chování: výstup všech příkazů včetně
  chybových hlášek a exit kódů je před a po úpravě shodný, `check.py`
  108 testů PASS (2026-11-30).
- [x] Skutečné výsledky jsou prázdné (`NOT RUN`).

## C12 — Provedení validace

**Stav k 2026-12-07: PROVEDENO** s jedním účastníkem (metoda A + rozhovor
a sonda z B). Záznamy jsou v tabulkách „Záznam pozorování A“ a „Záznam B“
v C11 a v souhrnu níže.

**Výběr metody:** **A** (obě úlohy) +
**sonda z B** (karta VIP-01). Důvod: deklarovaná dokončená funkcionalita je
Confirm Reservation s BR-02 (vlákno C03/C05/C07); A1 ji prochází celou
z pohledu uživatele včetně skutečné kolize na A-01 a dá stavový důkaz.
Hlavní otevřené otázky o produktu – zda uživatel pozná rozdíl `DRAFT` /
`PENDING_APPROVAL` / `CONFIRMED` a zda mu stačí čas v UTC (C01 Assumption, D3) –
řeší A a sonda B přímo a s readbackem.

**Postup sezení** (změny protokolu zapsat **před** provedením):

1. `git checkout <testovaný commit>`, `python check.py` → PASS; commit zapsat do záznamu.
2. Nový prázdný adresář; `python measurements/c11_validation.py seed <adr>/c11.db --participant P1`.
3. `python run.py <adr>/c11.db`; okno na výchozích hodnotách.
4. Ústní souhlas: „Testujeme aplikaci, ne vás. Můžete kdykoli skončit. Nezapisujeme jméno, jen poznámky k tomu, co se v aplikaci děje.“
5. Předat kartu, pozorovat podle protokolu, zapisovat pomoc.
6. Po každém „hotovo“ `readback` (u A2 s `--free`) a výstup vložit do záznamu.
7. Mezi metodami a účastníky `seed --reset`; po sezení vyplnit záznamové tabulky metod v C11 a tabulku níže.

| Položka | Záznam |
|---|---|
| Metoda a otázka | **A** (úlohy A1, A2) + **B** (pět otevřených otázek, pak sonda VIP-01), podle výběru výše; celý rozhovor (otázky 1–5) navíc oproti původnímu výběru. Metody C a D neprovedeny (jejich záznamy v C11 zůstávají `NOT RUN`). Otázky A a B z C11: zvládne neznalý uživatel zajistit a uvolnit místo a pozná, kdy je opravdu zajištěné; co pro něj znamená „zajištěno“, schválení a čas. |
| Provedení: datum, testovaný commit, účastník (anonymní id, role, proxy?), podmínky | 2026-12-07; `main` = `facdd20` (kód aplikace shodný s RC `11e385d`, `git diff 11e385d facdd20 -- src run.py run_api.py` prázdný); seed `C:\c12\c11.db` 2026-12-07 11:12 UTC, „zítra“ = 2026-12-08, `--participant P1`, před sondou VIP `--reset`. Účastník **P1**: student jiného týmu, aplikaci neznal; jen proxy za zaměstnance, ne skutečný Driver. Pořadí A1 → A2 → otázky 1–5 → sonda VIP. Moderátor, zapisovatel i operátor v jedné osobě (O. Kulčyckyj); readback po každém „hotovo“. Windows 11, Python 3.12.0, GUI tkinter. Krok 1 postupu: `python check.py` na tomto stroji 2026-12-07 nedoběhl – proces spadl na `Tcl_AsyncDelete: async handler deleted by the wrong thread` na začátku `test_concurrency` (objekty tkinteru z GUI testu uvolněné v jiném vlákně); všech 108 testů prošlo při spuštění po modulech (`python -m unittest <modul>`, 11 modulů OK). Kód aplikace tím dotčen není. *Opraveno po sezení (2026-12-07):* tři GUI testy (`test_c11_validation`, `test_concurrency.ExpiryWhileStoreBusy`, `test_cr08_ev_place.EvPlaceInGui`) volají po skončení `gc.collect()` v hlavním vlákně (`self.addCleanup`); `python check.py` na stejném stroji pak 108 testů, PASS (opakovaně). Testovaný kód aplikace se nezměnil. |
| Výsledky: odpovědi / pozorování / čas, expected × actual stav, pomoc | **A1:** expected nový `CONFIRMED` na A-02/03/04 08:00–10:00 UTC; actual `CONFIRMED` na A-02 **09:00–11:00 UTC** → nesplněno (b). **A2:** expected F2 `CANCELLED` a A-03 volné; actual shodně → splněno. **VIP:** expected `PENDING_APPROVAL` 13:00–15:00 UTC a účastník ví, že čeká na schválení; actual **`DRAFT` 14:00–16:00 UTC**, účastník věří, že žádost čeká → (ii) + (iv). Pomoc žádná. Celé úlohy asi 5 min, čas po úlohách neměřen. Odpovědi na otázky 1–5 doslovně v „Záznam B“. |
| Zjištění: co fungovalo, co ne, které tvrzení podporuje nebo zpochybňuje | **Fungovalo:** kolizi na A-01 účastník pochopil z Check availability a sám zvolil jiné místo; A1 dotáhl až do `CONFIRMED` (rozdíl Create/Confirm u běžného místa zvládl); zrušení (A2) bez potíží. **Nefungovalo:** (1) **čas v UTC** – v obou úlohách se zadáním času zadal místní čas do polí `Start (UTC)`/`End (UTC)`, obě rezervace o hodinu posunuté. Zpochybňuje předpoklad C01 „All times are handled in UTC“ a D3 z pohledu uživatele. (2) **VIP:** účastník nepoznal, že po Create musí ještě Confirm, aby žádost odešla ke schválení; `DRAFT` považoval za podanou žádost. Zpochybňuje, že stavy `DRAFT`/`PENDING_APPROVAL` jsou pro uživatele srozumitelné. (3) Očekávání z rozhovoru (potvrzení s datem a místem, potvrzení přijetí žádosti a délka schválení, důvod zamítnutí) aplikace neplní – podporuje to, že „zajištěno“ pro uživatele znamená výslovné potvrzení, ne stav v tabulce. |
| Rozhodnutí: co ponechat, změnit nebo dál zkoumat a proč | **Změnit (návrh na další verzi, mimo rozsah RC):** zadávání a zobrazení času v místním čase (Europe/Prague) s uložením v UTC (D3 uvnitř zachovat) – nejsilnější a dvakrát pozorovaný nález; po Create jasně říct, že rezervace je jen `DRAFT` a místo nezajišťuje (u VIP: „žádost odešlete tlačítkem Confirm“), případně Create + Confirm jedním krokem. **Dál zkoumat:** potvrzení přijetí žádosti, zobrazení délky schválení a důvodu zamítnutí (rozhovor, sonda) – zatím jeden hlas. **Ponechat:** Check availability a hláška kolize, Cancel. Kód RC `11e385d` se kvůli tomu nemění; rozhodnutí C09 READY platí pro deklarovaný rozsah, nález jde do backlogu jako známé omezení. |
| Omezení: co studie nemůže prokázat | jeden účastník, proxy (student), ne skutečný zaměstnanec ani Facility manager; nic o četnosti problému v populaci. Jedna osoba v roli moderátora, zapisovatele i operátora: pořadí tlačítek a slova při „hotovo“ jsou zapsané podle zapisovatele, ne doslovně; čas po úlohách neměřen. Účastník zadal v A1 vlastní jméno místo `P1` (ve výpisech anonymizováno). Bez opakování po změně nelze říct, zda navržené úpravy problém odstraní. Nic o víceuživatelském provozu, souběhu ani o HTTP API. |
