# VERBA — Minimalist Swiss Inflection Quiz

**English** | [Polski](README.pl.md) | [Deutsch](README.de.md) | [Čeština](README.cs.md) | [Español](README.es.md) | [Français](README.fr.md) | [Hrvatski](README.hr.md) | [Bosanski](README.bs.md)

A cross-platform Progressive Web App for practicing verb conjugation and word declension in context, designed in Swiss International Typographic Style and set in **[Allo](https://allo.joshpuckett.me/)**.

## Quick Start

```bash
git clone https://github.com/adofai07/langquiz.git && cd langquiz && npm install && npm run dev
```

## Features

- **Focused inflection quiz**: Fill-in-the-blank conjugation and declension with language-specific word-form checkboxes (`Verbs`, `Participles`, `Gerunds` in Spanish, `Articles` in German, Spanish & French, `Transgressives` in Czech, Croatian & Bosnian, `Nouns`, `Adjectives`, `Pronouns`), toggleable base/infinitive forms, inline lemma meanings, grammatical disambiguation cues (`m.`, `f.`, `m.pl.`, `formal`, etc.), expandable chapter context (`Show context`), strict alphabet filtering, automatic case matching (including Caps Lock correction), and single-key diacritic shortcuts.
- **Built-in Study & Words tabs**: Toggle between **Quiz**, **Study**, and **Words** in the top bar without losing your current question—featuring full grammar reference tables and an offline morphological dictionary (reverse inflected-form lookup, gender-coded noun accents, and direct lemma-chip lookup after checking) across all seven languages.
- **Swiss typographic UI**: Asymmetric grid, light & dark modes, compact `Archaic` / `Dated` corpus tags, and live **Allo** variable font controls (`wght`, `ROND`, `opsz`, `Kerning`).
- **65 built-in public-domain corpora (Polish, German, Czech, Spanish, French, Croatian & Bosnian)**:
  - **Polish (11)**: *Bible (UBG)*, *20 000 mil podmorskiej żeglugi* (Verne), *W osiemdziesiąt dni dookoła świata* (Verne), *Pies Baskerville'ów* (Doyle), *Studium w szkarłacie* (Doyle), *Wyspa skarbów* (Stevenson), *Trzej muszkieterowie* (Dumas), *Przygody Tomka Sawyera* (Twain), *Alicja w Krainie Czarów* (Carroll), *Robinson Crusoe* (Defoe), *Król Maciuś Pierwszy* (Korczak).
  - **German (10)**: *Bible (Schlachter 1951)*, *Zwanzigtausend Meilen unter'm Meer* (Verne), *Reise um die Erde in 80 Tagen* (Verne), *Späte Rache* (Doyle), *Die Schatzinsel* (Stevenson), *Die Abenteuer Tom Sawyers* (Twain), *Alice im Wunderland* (Carroll), *Robinson Crusoe* (Defoe), *Die Verwandlung* (Kafka), *Siddhartha* (Hesse).
  - **Czech (7)**: *Bible (Kralická)*, *Pes baskervillský* (Doyle), *Dva roky prázdnin* (Verne), *Robinson Crusoe* (Defoe), *Kniha džunglí* (Kipling), *Povídky z jedné kapsy* (Čapek), *Válka s mloky* (Čapek).
  - **Spanish (10)**: *Bible (Reina-Valera 1909)*, *Veinte mil leguas de viaje submarino* (Verne), *La vuelta al mundo en ochenta días* (Verne), *El sabueso de los Baskerville* (Doyle), *La isla del tesoro* (Stevenson), *Las aventuras de Tom Sawyer* (Twain), *Don Quijote de la Mancha* (Cervantes), *Cuentos de amor, de locura y de muerte* (Quiroga), *Lazarillo de Tormes*, *Niebla* (Unamuno).
  - **French (10)**: *Bible (Louis Segond 1910)*, *Vingt mille lieues sous les mers* (Verne), *Le Tour du monde en quatre-vingts jours* (Verne), *Voyage au centre de la Terre* (Verne), *Les Trois Mousquetaires* (Dumas), *Madame Bovary* (Flaubert), *Arsène Lupin, gentleman-cambrioleur* (Leblanc), *Le Fantôme de l'Opéra* (Leroux), *Candide, ou l'optimisme* (Voltaire), *Aventures d'Alice au pays des merveilles* (Carroll).
  - **Croatian (10)**: *Biblija (Hrvatski)*, *Čudnovate zgode šegrta Hlapića* (Brlić-Mažuranić), *Priče iz davnine* (Brlić-Mažuranić), *Zlatarevo zlato* (Šenoa), *Seljačka buna* (Šenoa), *Prijan Lovro* (Šenoa), *U registraturi* (Kovačić), *Posljednji Stipančići* (Novak), *Tena i Mrtvi kapitali* (Kozarac), *Alkar* (Šimunović).
  - **Bosnian (7)**: *Biblija (Daničić–Karadžić, ijekavski)*, *Bez nade* (Osman-Aziz), *Đul-begova Zejna i priče iz Mostara* (Ćorović), *Hercegovačke pripovijetke* (Ćorović), *Mahmut-beg i priče iz mahale* (Ćorović), *S planine i ispod planine* (Kočić), *Jazavac pred sudom i Simeun Đak* (Kočić).
- **Custom book importer**: Import any `.txt` or `.epub` book across all seven languages via `scripts/build_book_corpus.py`, `scripts/build_corpus_fr.py`, and `scripts/build_corpus_bhs.py`.
- **Offline PWA**: Installable across desktop and mobile browsers with lazy-loaded per-book/chapter chunks.
