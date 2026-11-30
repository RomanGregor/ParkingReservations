# Poznámky k prezentaci C07–C08 (ParkingCrew)

Baseline pro A i C: **`main` = `743fb2a`** (2026-11-02). C06 se hodnotilo na `a238f54`.
Časy: **A – Technical Design Review 8–10 min**, **C – Status Report 5–7 min**, pak dotazy.
B (rizika) je podklad pro C – projít rychle, detail jen na dotaz.

---

## Před prezentací (checklist)

- [ ] `git push origin main` → na GitHubu musí být `743fb2a` (jinak baseline v prezentaci neplatí).
- [ ] Notebook **na adaptéru** (R-03: měříme a obhajujeme jen na síti).
- [ ] PDF zkompilované (Overleaf, pdfLaTeX), projít hustší slidy: C06 findings, R-04/R-05, C03, C05.
- [ ] Otevřený repozitář na `743fb2a`, terminál v kořeni projektu.
- [ ] S týmem potvrdit vlastníky akcí P3–P5 (K. Kupka, O. Maliňák, O. Kulčyckyj) – jsou to návrhy.
- [ ] Mít připravenou odpověď na termín CP2 – to je jediný důvod AMBER.

Záložní příkazy (PowerShell):

```
$env:PYTHONPATH = "src"
python -m unittest discover -s tests          # 88 testů, ~6 s
python run.py                                 # GUI
python run_api.py                             # HTTP API na 127.0.0.1:8000
python measurements/confirm_latency.py --history 1000 --runs 50   # krátké měření (~1 min), plné trvá minuty
```

---

## Hlavní linie jednou větou

> Dvě potvrzené rezervace téhož místa se nesmí překrývat (BR-02) ani při souběhu (REQ-04).
> Proto o každém přechodu stavu rozhoduje jen `ReservationService` v jedné transakci
> `BEGIN IMMEDIATE` (ADR-04), návrh jednotky to rozkládá na stav → čas → schválení → kolize,
> testy a mutace ukazují, že to opravdu platí, a nálezy C06 jsme ověřili, opravili a nechali zreviewovat.

---

## Slidy – záchytné body

### 1–2 · Titul, Obsah a baseline (~30 s)
- Řekni baseline nahlas: **`743fb2a`, čistý checkout 88 testů OK**.
- C06 hodnotilo starší `a238f54` – vše, co od té doby přibylo, je v commitech na slidech.

### 3 · Dnes: C06 findings (~1 min)
- Hodnotil VoltBook. **F1 a F2 = VERIFIED, ACCEPT, CLOSED. F3 = zamítnutý kandidát.**
- F1: měření QC-2 běželo s poloviční zátěží ve vláknech místo procesů → opraveno, přeměřeno.
- F2: chyba zámku při kontrole vypršení „utekla“ z GUI → opraveno + test, který na starém kódu padá.
- **Důležité:** oprava F1 nezměnila závěr – QC-2 je dál nesplněné, jen čísla jsou teď poctivá.
- Review oprav udělal O. Maliňák 2. 11. (jiný člen než autor opravy).

### 4 · A – argumentační linie (~30 s)
- Pět kroků zleva doprava: Scope → Architecture → DD → Evidence → C06. Tohle je osnova celé části A.

### 5 · A1 Scope & accepted behavior (~1,5 min)
- Doména: parkovací místa, interval `[start, end)`, role Driver a Facility manager.
- Vybraná operace **OP-03 Confirm**. Změna v0.2: místo `VIP-01` jde přes `PENDING_APPROVAL`, kolize se řeší až při Approve.
- **Do `CONFIRMED` vedou jen 2 přechody (červeně) a oba mají stráž BR-02.** To je jádro.
- Navazující rezervace (10–11 po 08–10) jsou povolené – BR-01 `[start, end)`.
- Hranice `now == start` → už pozdě.

### 6 · A2 Architecture AS-IS → TO-BE (~1,5 min)
- AS-IS: use-casy skládalo GUI, atomičnost jen „když ji klient použije správně“.
- Driver AD-04 = druhý klient. **Ten teď opravdu existuje: HTTP API (C07).**
- ADR-04 = varianta B: jediný vstup pro přechody je `ReservationService`.
- Přijaté negativa říct nahlas: zámek celé SQLite, vypršení jen s běžící instancí, notifikace bez opakování.
- Důkaz: architektonický test (AST) – TO-BE 0 porušení, AS-IS 7; hlídá oba klienty.

### 7 · A2 Dynamic view (~1 min)
- Projít sekvenci: `BEGIN IMMEDIATE` → get + for_place → pravidlo → save → `COMMIT` → notifikace až po commitu.
- Větev `alt [kolize]`: `RuleViolation` → `ROLLBACK`, žádná notifikace.
- Ukázat 10 řádků `_transition` v kódu (`service.py:88`).

### 8 · A3 Detailed Design (~1,5 min)
- Jednotka: rozhodnutí o dostupnosti a potvrzení (`domain.py`).
- Kontrakt DD-4: výsledek nese důvod (`AVAILABLE` / `UNAVAILABLE` / `INVALID_INTERVAL` + id kolizí), ne jen `bool`.
- **Pořadí kontrol určuje, která chyba se ohlásí:** stav → čas → schválení → kolize (DT-C1..C6).
- Datetime musí být timezone-aware – proto HTTP API odmítá čas bez offsetu (400).

### 9 · A4 Verification & Evidence (~1,5 min)
- Pozitivní: navazující interval je `AVAILABLE`. Negativní: dvě souběžná potvrzení → přesně 1 `CONFIRMED`.
- **Nezávislý oracle:** mřížka 100 dvojic intervalů, očekávání „sdílí hodinový slot“, ne vzorec z kódu.
- Mutace M1–M9: každou chytí aspoň 1 test z DD; M3, M4, M6, M9 by bez C05 testů prošly.
- C04: QC-1 splněno ve 23 z 24 běhů; QC-2 nesplněno (1–2/400), vědomě přijato.

### 10 · A5 C06 Findings & Engineering Decision (~1 min)
- Pro každý nález: technické ověření → rozhodnutí → akce → closure evidence (commit + test/měření).
- Připomínka z review (zablokování měřicího skriptu) taky opravena – `322bc58`.
- **Co přiznáváme:** QC-2 neplatí při 10 000 rez./místo; rozdíl QC-1 na Linuxu je nevysvětlený.

### 11–16 · B – Risk Assessment (~1–2 min dohromady, detail na dotaz)
- 5 rizik, 5 kategorií. Princip: **actual residual snižujeme jen s doloženým opatřením.**
- R-01 (lidé): HIGH → LOW, oprava a review udělali různí členové. Přijato (rozhodnuto 30. 10. s podmínkou review, splněno 2. 11.).
- R-02 (zámek SQLite): MEDIUM, **vědomě přijato** – jediné riziko, které zůstává MEDIUM.
- R-03 (Windows / reprodukovatelnost): LOW s podmínkou měřit na adaptéru.
- R-04 (HTTP pozdě): tým rozhodl HTTP v CP2 → walking skeleton hotový, LOW.
- R-05 (role): trigger „přibyl HTTP klient“ nastal → přehodnoceno, API jen localhost a jen create/read → LOW.
- Issue ≠ riziko: I-01..I-04 už nastaly a jsou uzavřené.

### 17 · C01 Executive Status (~1 min)
- **AMBER – jen kvůli chybějícímu termínu CP2.** Technicky je C07 uzavřené.
- **Rozhodnutí, které potřebujeme dnes:** (1) termín CP2 a rozsah HTTP API (jen create + read, nebo i confirm/approve → pak otevřít R-05), (2) potvrdit přijetí nesplněného QC-2.

### 18 · C02 Scope & Delivery (~1 min)
- Dokument ≠ kód ≠ ověřené chování. Vše YES kromě: Cancel Designed PARTLY (není v jednotce DD) a C04 Verified PARTLY (QC-2).

### 19 · C03 Schedule & Resources (~1 min)
- Vše GREEN kromě CP2 = **RED planning gap**.
- Poctivě: review proběhlo o den později, než bylo v plánu.
- Kapacita: K. Kupka a O. Kulčyckyj mají první úkoly až teď (P3, P5).

### 20 · C04 Top Risks (~30 s)
- R-02 MEDIUM přijato, R-03 a R-04 LOW. Žádný otevřený confirmed defect.

### 21 · C05 Next Action Plan (~1 min)
- P1 termín CP2 + rozsah HTTP (dnes) · P2 push baseline (dnes) · P3 review HTTP API (Kupka) · P4 rozdíl QC-1 na Linuxu (Maliňák) · P5 R-05 při rozšíření HTTP (Kulčyckyj).
- „Co skutečně vznikne do příštího týdne“ = P3 a P4 se zapsaným výsledkem v repu.

### 22 · C06 Conclusion (~30 s)
- AMBER → GREEN, jakmile bude termín CP2 zapsaný a plán s vlastníky realistický. Ne podle slibu, podle záznamu.

### 23 · Definition of Done (záloha)
- Stejný commit v A i C, stejné findings, žádné „Verified“ bez spustitelného důkazu, registr v prezentaci = registr v repu.

---

## Objasnění pojmů a zkratek

### Doména a pravidla
- **BR-01 (interval):** rezervace zabírá `[start, end)` – začátek patří, konec ne. Proto 08–10 a 10–11 se **nepřekrývají**.
- **BR-02 (exkluzivní místo):** dvě `CONFIRMED` rezervace téhož místa se nikdy nepřekrývají. Blokuje **jen** `CONFIRMED`.
- **BR-03 / BR-04 / BR-05:** rušit jen před startem · max. 24 h · start aspoň 1 h dopředu.
- **REQ-04:** BR-02 musí platit i při souběhu – dvě instance potvrzují současně → nejvýš jedna `CONFIRMED`.
- **REQ-06 / REQ-08:** schválení (Approve) dělá stejnou kontrolu kolize · nerozhodnutá žádost po startu vyprší (`EXPIRED`).
- **Stavy:** `DRAFT` (záměr, nic neblokuje) → `CONFIRMED` (alokace) nebo `PENDING_APPROVAL` (VIP místo, čeká na manažera) → `REJECTED` / `EXPIRED` / `CANCELLED` (koncové).
- **OP-01..OP-05:** Create, Check Availability, Confirm, Cancel, Approve/Reject.
- **v0.1 → v0.2:** změna „schvalovací proces“ z C02 – přibyly stavy `PENDING_APPROVAL`, `REJECTED`, `EXPIRED` a OP-05.

### Architektura a návrh
- **AS-IS → TO-BE:** stav kódu před C03 (`bb72a77`, use-casy v GUI) → cílová architektura (vše přes službu).
- **AD-01..AD-04:** architektonické drivery – atomické potvrzení, odložené schválení, selhání notifikace, druhý klient (HTTP).
- **ADR-04:** rozhodnutí, že přechody stavu a hranici transakce vlastní jen `ReservationService` (Reservation Management).
- **G2 / G3 / G4 / H1 / H2:** pohledy z C03 – statická architektura, vlastnictví přechodů, runtime (víc instancí nad jedním SQLite souborem), sekvence Confirm→Approve, třídní diagram.
- **D1–D5:** menší rozhodnutí – D1 jen standardní knihovna, D2 SQLite, D3 časy v UTC, D4 timeout zámku + bez indexu, D5 HTTP přes `http.server`.
- **DD-1..DD-9:** detailní návrh z C05 (jednotka, odpovědnosti, kontrakty, pseudokód…). **DT-A/C/P:** řádky rozhodovacích tabulek pro Availability / Confirm / Approve; testy jsou pojmenované podle nich.
- **Walking skeleton:** nejtenčí funkční průchod systémem od vstupu po databázi a zpět (zde `POST` → `DRAFT` v SQLite → `GET` podle id).

### Souběh a databáze
- **Lost update / race:** dvě instance si obě přečtou „místo volné“ a obě zapíšou `CONFIRMED`. Tomu brání zámek.
- **`BEGIN IMMEDIATE`:** transakce SQLite, která si **hned na začátku** vezme zámek pro zápis; ostatní zapisující čekají. Obyčejný (deferred) `BEGIN` by zámek bral až při prvním zápisu – pozdě.
- **`LOCK_TIMEOUT` 5 s / busy handler:** jak dlouho čekající instance zkouší získat zámek; pak vzdá.
- **`StoreBusy`:** naše výjimka pro „zámek se nepodařilo získat“ – nic se nezměnilo, uživatel dostane „Busy / try again“, HTTP vrátí 503.
- **Instance:** samostatně běžící proces aplikace (GUI nebo HTTP API) nad stejným souborem `parking.db`.

### Kvalita a měření (C04)
- **QC-1:** p95 doby Confirm ≤ 100 ms (1 instance, 10 000 rezervací/místo). 100 ms = hranice „okamžité“ odezvy (Nielsen).
- **QC-2:** 0 chyb zámku ze 400 souběžných potvrzení (2 procesy × 200).
- **p95:** 95 % potvrzení je rychlejších než tato hodnota; odolnější vůči jednotlivým výkyvům než maximum.
- **Solo / 2-proc:** měření s jednou instancí (QC-1) / se dvěma procesy současně (QC-2).
- **10 000 rezervací/místo:** předpoklad (≈ 10 let historie bez úklidu), ne reálná data – Unknown z C01.

### Testy a evidence
- **Unit / component / integration:** čistá funkce v `domain.py` / služba se skutečnou SQLite / souběh dvou spojení nad jedním souborem.
- **Oracle:** to, z čeho test bere *očekávaný* výsledek. Dobrý oracle je nezávislý na kódu (např. „sdílí hodinový slot“, ne stejný vzorec jako implementace).
- **Mutace (M1–M9):** úmyslně rozbijeme jedno rozhodnutí v kódu a ověříme, že aspoň jeden test spadne. Když nespadne nic, testy to rozhodnutí neověřují.
- **Architektonický test:** čte zdrojáky (AST) a hlídá pravidlo ADR-04 – stav mění jen `domain.py`, klienti neimportují repozitář.
- **Čistý checkout:** nový `git clone` a spuštění přesně podle README – dokazuje, že projekt jde zprovoznit bez „magie“ na autorově stroji.
- **Baseline:** konkrétní commit, ke kterému platí všechna tvrzení v prezentaci (`743fb2a`).

### C06 assessment
- **Candidate finding → VERIFIED FINDING / REJECTED CANDIDATE:** podezření hodnotitele, které se buď potvrdí na baseline, nebo vyvrátí.
- **Disposition ACCEPT / REJECT / DEFER:** co s ověřeným nálezem uděláme – opravíme / nesouhlasíme s důvodem / odložíme.
- **Closure evidence:** důkaz uzavření – commit + test nebo měření, ne jen „opraveno“.
- **F1 / F2 / F3:** měření QC-2 se špatnou zátěží / GUI neošetřilo zámek při vypršení / testy souběhu (zamítnuto, testy fungují).

### Řízení rizik a status (B, C)
- **Risk × Issue × Finding × Assumption:** nejistá budoucí událost / problém, který už nastal / prokázaná neshoda / předpoklad bez jistoty.
- **L × I:** pravděpodobnost × dopad (1–3); 1–2 LOW, 3–4 MEDIUM, 6–9 HIGH. Jen třídí pozornost, není to předpověď.
- **AVOID / MITIGATE / TRANSFER / ACCEPT:** změnit plán, aby riziko nevzniklo / snížit ho opatřením / přenést část následků / vědomě přijmout.
- **Initial / expected / actual residual:** riziko před opatřením / očekávané po plánovaném opatření / skutečné **až po ověření** opatření (jinak NOT VERIFIED).
- **Trigger:** pozorovatelný signál, kdy se riziko musí znovu řešit (např. R-05: přibyl HTTP klient → přehodnoceno).
- **Acceptance owner:** kdo za tým rozhodnutí přijímá a zdůvodňuje (R-01: R. Gřegoř).
- **RAG:** GREEN (on track) / AMBER (at risk, potřeba rozhodnutí) / RED (off track bez zásahu).
- **Specified / Designed / Implemented / Verified:** je ve specifikaci / má návrh a vlastníka / existuje v commitu a jde spustit / má spustitelný důkaz s oraclem.
- **Planning gap:** chybí plán nebo termín – samo o sobě je to stav k nahlášení, ne riziko.
- **CP1 / CP2:** kontrolní body předmětu (CP1 = tato obhajoba, 20 bodů; CP2 = další checkpoint, termín zatím neznáme).

---

## Čísla, která je dobré mít v hlavě

| Co | Hodnota |
|---|---|
| Testy | 88 OK (78 baseline C06 + 2 F2 + 8 HTTP API) |
| Čistý checkout | Windows 88 OK (`743fb2a`), Linux 80 OK (`0c263f0`) |
| QC-1 (p95 ≤ 100 ms, 10 000/místo) | 23 z 24 běhů OK; Windows na adaptéru 40–57 ms (10/10); Linux 30–80 ms; 1 běh 150 ms (asi baterie) |
| QC-2 (0 chyb ze 400 souběžných) | **nesplněno**: Windows 1–2/400 (16 běhů), Linux 1/400 (4); při 1 000/místo 0/400, max. čekání 2,6 s |
| Hodnotitelé C06 | QC-1 94,7 ms (jejich Windows), QC-2 2–3/400 |
| Původní chybné číslo | „1 ze 400“ = 1 chyba z 200 souběžných (poloviční zátěž, F1) |
| Spouštěč ADR-04 | > 1 000 rezervací/místo nebo první chyba zámku v měření 2 × 200 |
| Architektonický test | TO-BE 0 porušení, AS-IS `bb72a77` 7 porušení |
| Mutace | M1–M9 všechny chycené; F3: deferred `BEGIN` → 4/5 testů souběhu FAIL |
| Commity C07 | F2 `3021f97`, F1 `ffb9c70`, docs `da3d858`, review `63cbc0e`, skript `322bc58`, HTTP `1670c5c`, open items `a65df2a`, merge `743fb2a` |

---

## Pravděpodobné dotazy a krátké odpovědi

**Proč `BEGIN IMMEDIATE`, a ne obyčejný `BEGIN`?**
Zámek pro zápis se vezme ještě před čtením, takže druhá instance nemůže vložit svůj zápis mezi naši kontrolu kolize a náš zápis. S deferred `BEGIN` testy souběhu padají (C06 F3: 4 z 5).

**Proč nevadí zámek celé databáze?**
Vadí – měřili jsme to (C04). Do 1 000 rezervací na místo platí obě kritéria; QC-2 padá až při horním odhadu 10 000 (≈ 10 let historie). Je to vědomé rozhodnutí D4 se spouštěčem pro znovuotevření ADR-04.

**Proč nepřidáte index?**
Index zlepší p95 jen o 10–25 % a chyby zámku nezmění. Čas stojí převod řádků na objekty v Pythonu, ne SQL dotaz.

**Proč `PENDING_APPROVAL` neblokuje místo?**
BR-02: blokuje jen `CONFIRMED`. Žádost ještě není alokace; kolize se kontroluje při Approve, kdy alokace vzniká (REQ-06).

**Co když selže notifikace?**
Posílá se až po commitu, best-effort: chyba se zaloguje, potvrzení zůstává. Bez opakování – přijatý negativní důsledek ADR-04 (outbox je spouštěč pro znovuotevření).

**Jak víte, že testy opravdu ověřují tvrzení?**
Mutace: rozbijeme jedno rozhodnutí v kódu a aspoň jeden test musí spadnout. M1–M9 všechny chycené; test F2 padá na původním `gui.py`; hodnotitelé to nezávisle ověřili u souběhu (F3).

**Odkud je 150 ms u QC-1?**
Nevíme jistě. Na adaptéru je 10 z 10 běhů 40–57 ms, notebook předtím běžel na baterii, ale u běhu z 26. 10. stav napájení zapsaný nemáme. Proto „pravděpodobně baterie, neověřeno“ a nové pravidlo: měřit na adaptéru.

**Proč se liší QC-1 na Linuxu (77–80 vs. 30–50 ms)?**
Nevysvětlené. Kód ani skript se nezměnily; je to akce P4 (O. Maliňák, jeho stroj).

**Proč HTTP bez Flasku / FastAPI?**
D5: dva endpointy nepotřebují framework a D1 (nic se neinstaluje, čistý checkout jedním příkazem) zůstává. Při větším API rozhodnutí otevřeme znovu.

**Nepřidali jste HTTP API jako novou povinnost navíc?**
Ne – walking skeleton `POST /reservations` je v README od CP1 (AD-04) a tým rozhodl, že HTTP je v rozsahu CP2. Je to opatření rizika R-04, ne nový požadavek.

**Proč je R-01 přijaté k 30. 10., když review bylo 2. 11.?**
Rozhodnutí padlo 30. 10. s podmínkou review; podmínka se splnila 2. 11. Obojí je v registru.

**Proč je status AMBER, když je všechno hotové?**
Protože bez termínu CP2 neumíme říct, že je dodávka realistická. To je přesně definice AMBER: dodání možné, ale potřebujeme rozhodnutí.

**Kdo může schválit žádost na VIP místo?**
Kdokoli v GUI – role se neověřují (R-05, LOW, přijato). Přes HTTP schválit nejde; pokud CP2 přidá HTTP operace měnící stav, R-05 se otevře znovu (P5).

---

## Co říct otevřeně (nezamlčovat)

- QC-2 **nesplněno** – jen jsme ho teď změřili správně a vědomě přijali.
- Původní evidence C04 měla chybné číslo (poloviční zátěž) – našli to hodnotitelé, ne my.
- Příčina 150 ms je jen pravděpodobná; rozdíl na Linuxu nevysvětlený.
- Review proběhlo o den později, než bylo v plánu.
- Termín CP2 v plánu týmu chybí – proto AMBER.
