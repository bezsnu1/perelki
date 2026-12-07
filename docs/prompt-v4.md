# Prompt v4: więcej trafnych alertów przy progach użytkownika

Progi użytkownika zostają bez zmian:
- ubrania ≤200 zł, zysk ≥50 zł;
- buty ≤200 zł, tylko popularne modele, zysk ≥150 zł.

Problem: przy szacowanej odsprzedaży koszt wysyłki z UE (~45 zł) zjada zysk, więc alertów jest za mało.

Zadania:
1. **Kilka sztuk w paczce.** Przy mega okazji (rabat ≥70%) albo błędzie cenowym licz zysk dla 3 sztuk z dzieloną wysyłką i pokaż to w alercie.
2. **Polskie sklepy mają pierwszeństwo** w odkrywaniu. Wysyłka z nich to ~15 zł. Do `candidates.txt` dochodzą nowe polskie sklepy.
3. **„Prawie okazje” z linkami** w dziennym raporcie (top 5 tuż pod progiem).

Ograniczenia:
- wszystko darmowe;
- testy bez sieci;
- małe commity po polsku;
- nowe progi w config.json i README;
- bez obchodzenia zabezpieczeń antybotowych.
