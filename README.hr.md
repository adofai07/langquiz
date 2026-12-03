# VERBA — Minimalistički švicarski kviz fleksije

[English](README.md) | [Polski](README.pl.md) | [Deutsch](README.de.md) | [Čeština](README.cs.md) | [Español](README.es.md) | [Français](README.fr.md) | **Hrvatski** | [Bosanski](README.bs.md)

Višeplatformska Progressive Web App za vježbanje konjugacije glagola i sklonidbe riječi u kontekstu, oblikovana u švicarskom međunarodnom tipografskom stilu i složena varijabilnim pismom **[Allo](https://allo.joshpuckett.me/)**.

## Brzi početak

```bash
git clone https://github.com/adofai07/langquiz.git && cd langquiz && npm install && npm run dev
```

## Značajke

- **Fokusirani kviz fleksije**: Vježbe dopunjavanja za konjugaciju i sklonidbu s filtrima vrsta riječi po jeziku (`Verbs` / glagoli, `Participles` / glagolski pridjevi, `Gerunds` / gerundiji u španjolskom, `Articles` / članovi u njemačkom, španjolskom i francuskom, `Transgressives` / glagolski prilozi u češkom, hrvatskom i bosanskom, `Nouns` / imenice, `Adjectives` / pridjevi, `Pronouns` / zamjenice), uključivanjem osnovnih oblika, izravnim značenjima lema, sažetim gramatičkim oznakama (`m.`, `f.`, `m.pl.`, `formal` itd.), proširivim kontekstom poglavlja (`Show context`), strogim filtriranjem abecede, automatskim usklađivanjem velikih/malih slova (uključujući Caps Lock) i tipkovničkim prečacima za dijakritičke znakove.
- **Ugrađene kartice Study i Words**: Prelazak između prikaza **Quiz**, **Study** i **Words** u gornjoj traci bez gubitka trenutnog pitanja — uz cjelovite gramatičke tablice i izvanmrežni morfološki rječnik (obrnuto pretraživanje sklonjenih oblika i boje naglaska prema rodu i živosti imenica) za svih sedam jezika.
- **Švicarsko tipografsko sučelje**: Asimetrična mreža, svijetli i tamni način rada, kompaktne oznake `Archaic` / `Dated` za starije tekstove i upravljanje osima varijabilnog fonta **Allo** uživo (`wght`, `ROND`, `opsz`, `Kerning`).
- **65 ugrađenih korpusa u javnoj domeni (poljski, njemački, češki, španjolski, francuski, hrvatski i bosanski)**:
  - **Poljski (11)**: *Bible (UBG)*, *20 000 mil podmorskiej żeglugi* (Verne), *W osiemdziesiąt dni dookoła świata* (Verne), *Pies Baskerville'ów* (Doyle), *Studium w szkarłacie* (Doyle), *Wyspa skarbów* (Stevenson), *Trzej muszkieterowie* (Dumas), *Przygody Tomka Sawyera* (Twain), *Alicja w Krainie Czarów* (Carroll), *Robinson Crusoe* (Defoe), *Król Maciuś Pierwszy* (Korczak).
  - **Njemački (10)**: *Bible (Schlachter 1951)*, *Zwanzigtausend Meilen unter'm Meer* (Verne), *Reise um die Erde in 80 Tagen* (Verne), *Späte Rache* (Doyle), *Die Schatzinsel* (Stevenson), *Die Abenteuer Tom Sawyers* (Twain), *Alice im Wunderland* (Carroll), *Robinson Crusoe* (Defoe), *Die Verwandlung* (Kafka), *Siddhartha* (Hesse).
  - **Češki (7)**: *Bible (Kralická)*, *Pes baskervillský* (Doyle), *Dva roky prázdnin* (Verne), *Robinson Crusoe* (Defoe), *Kniha džunglí* (Kipling), *Povídky z jedné kapsy* (Čapek), *Válka s mloky* (Čapek).
  - **Španjolski (10)**: *Bible (Reina-Valera 1909)*, *Veinte mil leguas de viaje submarino* (Verne), *La vuelta al mundo en ochenta días* (Verne), *El sabueso de los Baskerville* (Doyle), *La isla del tesoro* (Stevenson), *Las aventuras de Tom Sawyer* (Twain), *Don Quijote de la Mancha* (Cervantes), *Cuentos de amor, de locura y de muerte* (Quiroga), *Lazarillo de Tormes*, *Niebla* (Unamuno).
  - **Francuski (10)**: *Bible (Louis Segond 1910)*, *Vingt mille lieues sous les mers* (Verne), *Le Tour du monde en quatre-vingts jours* (Verne), *Voyage au centre de la Terre* (Verne), *Les Trois Mousquetaires* (Dumas), *Madame Bovary* (Flaubert), *Arsène Lupin, gentleman-cambrioleur* (Leblanc), *Le Fantôme de l'Opéra* (Leroux), *Candide, ou l'optimisme* (Voltaire), *Aventures d'Alice au pays des merveilles* (Carroll).
  - **Hrvatski (10)**: *Biblija (Hrvatski)*, *Čudnovate zgode šegrta Hlapića* (Brlić-Mažuranić), *Priče iz davnine* (Brlić-Mažuranić), *Zlatarevo zlato* (Šenoa), *Seljačka buna* (Šenoa), *Prijan Lovro* (Šenoa), *U registraturi* (Kovačić), *Posljednji Stipančići* (Novak), *Tena i Mrtvi kapitali* (Kozarac), *Alkar* (Šimunović).
  - **Bosanski (7)**: *Biblija (Daničić–Karadžić, ijekavski)*, *Bez nade* (Osman-Aziz), *Đul-begova Zejna i priče iz Mostara* (Ćorović), *Hercegovačke pripovijetke* (Ćorović), *Mahmut-beg i priče iz mahale* (Ćorović), *S planine i ispod planine* (Kočić), *Jazavac pred sudom i Simeun Đak* (Kočić).
- **Uvoz vlastitih knjiga**: Uvezite bilo koju `.txt` ili `.epub` knjigu pomoću skripti `scripts/build_book_corpus.py`, `scripts/build_corpus_fr.py` i `scripts/build_corpus_bhs.py`.
- **Izvanmrežna PWA**: Mogućnost instalacije u stolnim i mobilnim preglednicima s lijenim učitavanjem pojedinih knjiga i poglavlja.
