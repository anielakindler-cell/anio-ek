# Aniołek 😇

Automatyczna strategia, która co 10 minut szuka najgorętszych memecoinów na Solanie (tych samych, za którymi gonią użytkownicy Fomo) i wysyła Ci na Telegram alerty **KUP** i **SPRZEDAJ**. Kupujesz i sprzedajesz ręcznie w aplikacji Fomo. Program nie ma dostępu do Twoich pieniędzy.

> ⚠️ Żadna strategia nie gwarantuje zysku. Większość memecoinów traci prawie całą wartość. Wkładaj tylko pieniądze, których utratę zniesiesz.

## Strategia w skrócie

Oparta na tym, co robią najlepsi traderzy Fomo: niemal cały ich zysk pochodzi z 1–3 tokenów, które urosły wielokrotnie, a nie z wysokiego odsetka trafień. Dlatego: **dużo małych zakładów po $2, szybko ucinamy złe, zwycięzcom pozwalamy rosnąć.**

**Kiedy KUP** (wszystkie warunki naraz):
- jest wśród 60 najgorętszych tokenów na Solanie (GeckoTerminal), ma co najmniej 150 różnych kupujących w ostatniej godzinie i 25 w ostatnich 15 minutach (zainteresowanie trwa),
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
Codziennie ok. 20:00 dostajesz podsumowanie: ile strategia zarobiła lub straciła.

Wszystkie progi są na górze pliku `fomo_scout.py` w sekcji `CONFIG`.

## Instalacja krok po kroku (ok. 15 minut)

Repozytorium na Twoim GitHubie jest już przygotowane. Musisz tylko dodać 2 klucze do Telegrama.

### Krok 1: bot na Telegramie (powiadomienia)
1. Zainstaluj Telegram i wyszukaj **@BotFather**.
2. Napisz do niego `/newbot`, podaj dowolną nazwę i nazwę kończącą się na `bot` (np. `aniolek_fomo_bot`, a jako nazwę wyświetlaną wpisz „Aniołek”).
3. BotFather poda **token** (długi ciąg znaków). Skopiuj go.
4. Wyszukaj swojego nowego bota i napisz do niego cokolwiek, np. `hej`.
5. Wyszukaj **@userinfobot** i napisz do niego. Odpowie Twoim **Id** (liczba). To jest `TELEGRAM_CHAT_ID`.

### Krok 2: wklej klucze na GitHubie
1. Otwórz swoje repozytorium z Aniołkiem na GitHubie → **Settings** → **Secrets and variables** → **Actions**.
2. Kliknij **New repository secret** dwa razy i dodaj:
   - `TELEGRAM_BOT_TOKEN` – token z kroku 1.3,
   - `TELEGRAM_CHAT_ID` – liczba z kroku 1.5.

### Krok 3: uruchom
1. W repozytorium wejdź w zakładkę **Actions**. Jeśli GitHub zapyta, kliknij **I understand… enable them**.
2. Wybierz **Aniołek** → **Run workflow**. Od teraz działa samo co 10 minut, przez całą dobę.

## Co robić z alertem
- **🟢 KUP**: otwórz Fomo, wyszukaj token po adresie z alertu, kup za $2.
- **💰 SPRZEDAJ**: otwórz Fomo i sprzedaj tyle, ile mówi alert (połowę albo wszystko).
- Jeśli nie zdążysz z zakupem w ciągu ok. 10 minut, a cena mocno skoczyła, odpuść.

## Ważne
- Opłata Fomo przy małych zakupach na Solanie to ok. $0.10 lub 2% za transakcję, więc każdy zakup i sprzedaż kosztuje Cię kilka procent.
- Jeśli przez dzień nie ma żadnych alertów, filtry mogą być za ostre. Progi zmienisz w `CONFIG`.
- Nie wpisuj nigdzie klucza prywatnego ani frazy seed. Ten program ich nie potrzebuje.
