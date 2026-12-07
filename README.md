# Aniołek 😇

Automatyczna strategia, która co 10 minut szuka memecoinów kupowanych przez użytkowników Fomo i wysyła Ci na Telegram alerty **KUP** i **SPRZEDAJ**. Kupujesz i sprzedajesz ręcznie w aplikacji Fomo. Program nie ma dostępu do Twoich pieniędzy.

> ⚠️ Żadna strategia nie gwarantuje zysku. Większość memecoinów traci prawie całą wartość. Wkładaj tylko pieniądze, których utratę zniesiesz.

## Strategia w skrócie

Oparta na tym, co robią najlepsi traderzy Fomo: niemal cały ich zysk pochodzi z 1–3 tokenów, które urosły wielokrotnie, a nie z wysokiego odsetka trafień. Dlatego: **dużo małych zakładów po $2, szybko ucinamy złe, zwycięzcom pozwalamy rosnąć.**

**Kiedy KUP** (wszystkie warunki naraz):
- co najmniej 8 różnych kupujących z Fomo w ostatniej godzinie i co najmniej 3 w ostatnich 15 minutach (zainteresowanie trwa),
- wycena od $100 tys. do $15 mln, płynność od $20 tys., para istnieje od 30 min,
- wolumen od $15 tys. na godzinę, więcej transakcji kupna niż sprzedaży,
- nie urósł już ponad 300% w godzinę (za późno) i nie spada ponad 15%,
- RugCheck: brak dodruku i zamrażania, 10 największych portfeli ma maks. 35%.

**Kiedy SPRZEDAJ:**
1. Przy **2x** sprzedaj **połowę**. Odzyskujesz swoje $2, reszta „gra za darmo”.
2. Resztę sprzedaj, gdy spadnie **50% od najwyższego punktu**.
3. Jeśli zanim dojdzie do 2x spadnie do **40% wartości**, sprzedaj wszystko.
4. Jeśli po **48 godzinach** nie urósł nawet o 20%, sprzedaj wszystko.

**Limity:** maks. 10 alertów kupna dziennie (czyli maks. $20 dziennie).
Codziennie o 20:00 dostajesz podsumowanie: ile strategia zarobiła lub straciła.

Wszystkie progi są na górze pliku `fomo_scout.py` w sekcji `CONFIG`.

## Instalacja krok po kroku (ok. 15 minut)

Repozytorium na Twoim GitHubie jest już przygotowane. Musisz tylko dodać 3 klucze.

### Krok 1: klucz Bitquery (dane z blockchainu)
1. Wejdź na https://account.bitquery.io i załóż darmowe konto.
2. Znajdź zakładkę **API Keys / Access Tokens** i kliknij **Generate**.
3. Skopiuj token. Za chwilę go wkleisz. **Nie wysyłaj go nikomu na czacie.**

### Krok 2: bot na Telegramie (powiadomienia)
1. Zainstaluj Telegram i wyszukaj **@BotFather**.
2. Napisz do niego `/newbot`, podaj dowolną nazwę i nazwę kończącą się na `bot` (np. `aniolek_fomo_bot`, a jako nazwę wyświetlaną wpisz „Aniołek”).
3. BotFather poda **token** (długi ciąg znaków). Skopiuj go.
4. Wyszukaj swojego nowego bota i napisz do niego cokolwiek, np. `hej`.
5. Wyszukaj **@userinfobot** i napisz do niego. Odpowie Twoim **Id** (liczba). To jest `TELEGRAM_CHAT_ID`.

### Krok 3: wklej klucze na GitHubie
1. Otwórz swoje repozytorium z Aniołkiem na GitHubie → **Settings** → **Secrets and variables** → **Actions**.
2. Kliknij **New repository secret** trzy razy i dodaj:
   - `BITQUERY_TOKEN` – token z kroku 1,
   - `TELEGRAM_BOT_TOKEN` – token z kroku 2.3,
   - `TELEGRAM_CHAT_ID` – liczba z kroku 2.5.

### Krok 4: uruchom
1. W repozytorium wejdź w zakładkę **Actions**. Jeśli GitHub zapyta, kliknij **I understand… enable them**.
2. Wybierz **Aniołek** → **Run workflow**. Od teraz działa samo co 10 minut.

## Co robić z alertem
- **🟢 KUP**: otwórz Fomo, wyszukaj token po adresie z alertu, kup za $2.
- **💰 SPRZEDAJ**: otwórz Fomo i sprzedaj tyle, ile mówi alert (połowę albo wszystko).
- Jeśli nie zdążysz z zakupem w ciągu ok. 10 minut, a cena mocno skoczyła, odpuść.

## Smart money (opcjonalnie)
Do pliku `smart_wallets.txt` możesz wpisać adresy portfeli Solana traderów, którzy dobrze sobie radzą. Gdy któryś z nich kupi token przez Fomo, sygnał liczy się jak 4 zwykłych kupujących.

## Ważne
- Opłata Fomo przy małych zakupach na Solanie to ok. $0.10 lub 2% za transakcję, więc każdy zakup i sprzedaż kosztuje Cię kilka procent.
- Adres Fomo w blockchainie pochodzi z dokumentacji Bitquery i nie jest potwierdzony przez Fomo. Jeśli przez dzień nie ma żadnych alertów, daj znać.
- Nie wpisuj nigdzie klucza prywatnego ani frazy seed. Ten program ich nie potrzebuje.
