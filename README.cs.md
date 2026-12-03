# VERBA — Minimalistický švýcarský kvíz tvarosloví

[English](README.md) | [Polski](README.pl.md) | [Deutsch](README.de.md) | **Čeština** | [Español](README.es.md) | [Français](README.fr.md) | [Hrvatski](README.hr.md) | [Bosanski](README.bs.md)

Multiplatformní progresivní webová aplikace (PWA) pro procvičování časování a skloňování v kontextu, navržená ve švýcarském mezinárodním typografickém stylu a vysázená variabilním písmem **[Allo](https://allo.joshpuckett.me/)**.

## Rychlý start

```bash
git clone https://github.com/adofai07/langquiz.git && cd langquiz && npm install && npm run dev
```

## Funkce

- **Soustředěný kvíz ohýbání slov**: Doplňování slovesných i jmenných tvarů s výběrem slovních druhů pro jednotlivé jazyky (`Verbs` / slovesa, `Participles` / příčestí, `Gerunds` / gerundia ve španělštině, `Articles` / členy v němčině, španělštině a francouzštině, `Transgressives` / přechodníky v češtině, `Nouns` / podstatná jména, `Adjectives` / přídavná jména, `Pronouns` / zájmena), přepínání základních tvarů, průběžné významy lemmat, stručné gramatické nápovědy (`m.`, `f.`, `m.pl.`, `formal` aj.), rozbalitelný kontext kapitoly (`Show context`), přísné filtrování abecedy, automatické přizpůsobení velikosti písmen (včetně opravy zapnutého Caps Locku) a jednoklávesové zkratky pro diakritiku.
- **Vestavěné záložky Study a Words**: Přepínání mezi režimy **Quiz**, **Study** a **Words** v horní liště bez ztráty rozpracované otázky — s přehlednými gramatickými tabulkami a offline tvaroslovným slovníkem (zpětné vyhledávání ohýbaných tvarů a barevné odlišení rodů podstatných jmen) pro všech pět jazyků.
- **Švýcarské typografické rozhraní**: Asymetrická mřížka, světlý i tmavý režim, stručné štítky `Archaic` / `Dated` u starších textů a živé ovládání os variabilního písma **Allo** (`wght`, `ROND`, `opsz`, `Kerning`).
- **65 vestavěných volně dostupných korpusů (polština, němčina, čeština, španělština, francouzština, chorvatština a bosenština)**:
  - **Polština (11)**: *Bible (UBG)*, *20 000 mil podmorskiej żeglugi* (Verne), *W osiemdziesiąt dni dookoła świata* (Verne), *Pies Baskerville'ów* (Doyle), *Studium w szkarłacie* (Doyle), *Wyspa skarbów* (Stevenson), *Trzej muszkieterowie* (Dumas), *Przygody Tomka Sawyera* (Twain), *Alicja w Krainie Czarów* (Carroll), *Robinson Crusoe* (Defoe), *Król Maciuś Pierwszy* (Korczak).
  - **Němčina (10)**: *Bible (Schlachter 1951)*, *Zwanzigtausend Meilen unter'm Meer* (Verne), *Reise um die Erde in 80 Tagen* (Verne), *Späte Rache* (Doyle), *Die Schatzinsel* (Stevenson), *Die Abenteuer Tom Sawyers* (Twain), *Alice im Wunderland* (Carroll), *Robinson Crusoe* (Defoe), *Die Verwandlung* (Kafka), *Siddhartha* (Hesse).
  - **Čeština (7)**: *Bible (Kralická)*, *Pes baskervillský* (Doyle), *Dva roky prázdnin* (Verne), *Robinson Crusoe* (Defoe), *Kniha džunglí* (Kipling), *Povídky z jedné kapsy* (Čapek), *Válka s mloky* (Čapek).
  - **Španělština (10)**: *Bible (Reina-Valera 1909)*, *Veinte mil leguas de viaje submarino* (Verne), *La vuelta al mundo en ochenta días* (Verne), *El sabueso de los Baskerville* (Doyle), *La isla del tesoro* (Stevenson), *Las aventuras de Tom Sawyer* (Twain), *Don Quijote de la Mancha* (Cervantes), *Cuentos de amor, de locura y de muerte* (Quiroga), *Lazarillo de Tormes*, *Niebla* (Unamuno).
  - **Francouzština (10)**: *Bible (Louis Segond 1910)*, *Vingt mille lieues sous les mers* (Verne), *Le Tour du monde en quatre-vingts jours* (Verne), *Voyage au centre de la Terre* (Verne), *Les Trois Mousquetaires* (Dumas), *Madame Bovary* (Flaubert), *Arsène Lupin, gentleman-cambrioleur* (Leblanc), *Le Fantôme de l'Opéra* (Leroux), *Candide, ou l'optimisme* (Voltaire), *Aventures d'Alice au pays des merveilles* (Carroll).
  - **Chorvatština (10)**: *Biblija (Hrvatski)*, *Čudnovate zgode šegrta Hlapića* (Brlić-Mažuranić), *Priče iz davnine* (Brlić-Mažuranić), *Zlatarevo zlato* (Šenoa), *Seljačka buna* (Šenoa), *Prijan Lovro* (Šenoa), *U registraturi* (Kovačić), *Posljednji Stipančići* (Novak), *Tena i Mrtvi kapitali* (Kozarac), *Alkar* (Šimunović).
  - **Bosenština (7)**: *Biblija (Daničić–Karadžić, ijekavski)*, *Bez nade* (Osman-Aziz), *Đul-begova Zejna i priče iz Mostara* (Ćorović), *Hercegovačke pripovijetke* (Ćorović), *Mahmut-beg i priče iz mahale* (Ćorović), *S planine i ispod planine* (Kočić), *Jazavac pred sudom i Simeun Đak* (Kočić).
- **Import vlastních knih**: Import libovolných knih ve formátu `.txt` nebo `.epub` v polštině, němčině, češtině, španělštině nebo francouzštině pomocí `scripts/build_book_corpus.py` a `scripts/build_corpus_fr.py`.
- **Offline PWA**: Instalovatelná v desktopových i mobilních prohlížečích s postupným načítáním jednotlivých knih a kapitol.
