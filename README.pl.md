# VERBA — Minimalistyczny szwajcarski quiz fleksyjny

[English](README.md) | **Polski** | [Deutsch](README.de.md) | [Čeština](README.cs.md) | [Español](README.es.md) | [Français](README.fr.md)

Wieloplatformowa aplikacja Progressive Web App do ćwiczenia koniugacji i deklinacji w kontekście, zaprojektowana w szwajcarskim stylu typograficznym i złożona zmiennym krojem **[Allo](https://allo.joshpuckett.me/)**.

## Szybki start

```bash
git clone https://github.com/adofai07/langquiz.git && cd langquiz && npm install && npm run dev
```

## Funkcje

- **Skupiony quiz fleksyjny**: Ćwiczenie odmiany z uzupełnianiem luk i wyborem części mowy dla danego języka (`Verbs` / czasowniki, `Participles` / imiesłowy, `Gerunds` / gerundia w hiszpańskim, `Articles` / rodzajniki w niemieckim, hiszpańskim i francuskim, `Transgressives` / imiesłowy przysłówkowe w czeskim, `Nouns` / rzeczowniki, `Adjectives` / przymiotniki, `Pronouns` / zaimki), przełączanie form podstawowych, znaczenia haseł w locie, zwięzłe wskazówki gramatyczne (`m.`, `f.`, `m.pl.`, `formal` itd.), rozwijany kontekst rozdziału (`Show context`), ścisłe filtrowanie alfabetu, automatyczne dopasowanie wielkości liter (również przy włączonym Caps Locku) oraz jednoklawiszowe skróty dla znaków diakrytycznych.
- **Wbudowane zakładki Study i Words**: Przełączanie między trybami **Quiz**, **Study** i **Words** na górnym pasku bez utraty bieżącego pytania — z pełnymi tabelami gramatycznymi oraz słownikiem fleksyjnym offline (wyszukiwanie po formach odmienionych i kolory akcentu zależne od rodzaju rzeczownika) dla wszystkich pięciu języków.
- **Szwajcarski interfejs typograficzny**: Asymetryczna siatka, tryb jasny i ciemny, zwięzłe oznaczenia `Archaic` / `Dated` dla starszych tekstów oraz sterowanie osiami zmiennego fontu **Allo** na żywo (`wght`, `ROND`, `opsz`, `Kerning`).
- **48 wbudowanych korpusów z domeny publicznej (polski, niemiecki, czeski, hiszpański i francuski)**:
  - **Polski (11)**: *Biblia (UBG)*, *20 000 mil podmorskiej żeglugi* (Verne), *W osiemdziesiąt dni dookoła świata* (Verne), *Pies Baskerville'ów* (Doyle), *Studium w szkarłacie* (Doyle), *Wyspa skarbów* (Stevenson), *Trzej muszkieterowie* (Dumas), *Przygody Tomka Sawyera* (Twain), *Alicja w Krainie Czarów* (Carroll), *Robinson Crusoe* (Defoe), *Król Maciuś Pierwszy* (Korczak).
  - **Niemiecki (10)**: *Bible (Schlachter 1951)*, *Zwanzigtausend Meilen unter'm Meer* (Verne), *Reise um die Erde in 80 Tagen* (Verne), *Späte Rache* (Doyle), *Die Schatzinsel* (Stevenson), *Die Abenteuer Tom Sawyers* (Twain), *Alice im Wunderland* (Carroll), *Robinson Crusoe* (Defoe), *Die Verwandlung* (Kafka), *Siddhartha* (Hesse).
  - **Czeski (7)**: *Bible (Kralická)*, *Pes baskervillský* (Doyle), *Dva roky prázdnin* (Verne), *Robinson Crusoe* (Defoe), *Kniha džunglí* (Kipling), *Povídky z jedné kapsy* (Čapek), *Válka s mloky* (Čapek).
  - **Hiszpański (10)**: *Bible (Reina-Valera 1909)*, *Veinte mil leguas de viaje submarino* (Verne), *La vuelta al mundo en ochenta días* (Verne), *El sabueso de los Baskerville* (Doyle), *La isla del tesoro* (Stevenson), *Las aventuras de Tom Sawyer* (Twain), *Don Quijote de la Mancha* (Cervantes), *Cuentos de amor, de locura y de muerte* (Quiroga), *Lazarillo de Tormes*, *Niebla* (Unamuno).
  - **Francuski (10)**: *Bible (Louis Segond 1910)*, *Vingt mille lieues sous les mers* (Verne), *Le Tour du monde en quatre-vingts jours* (Verne), *Voyage au centre de la Terre* (Verne), *Les Trois Mousquetaires* (Dumas), *Madame Bovary* (Flaubert), *Arsène Lupin, gentleman-cambrioleur* (Leblanc), *Le Fantôme de l'Opéra* (Leroux), *Candide, ou l'optimisme* (Voltaire), *Aventures d'Alice au pays des merveilles* (Carroll).
- **Importer własnych książek**: Importowanie dowolnych książek `.txt` lub `.epub` w języku polskim, niemieckim, czeskim, hiszpańskim lub francuskim przez `scripts/build_book_corpus.py` i `scripts/build_corpus_fr.py`.
- **PWA działające offline**: Możliwość instalacji w przeglądarkach desktopowych i mobilnych z leniwym ładowaniem poszczególnych ksiąg i rozdziałów.
