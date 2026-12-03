# VERBA — Minimalistički švicarski kviz fleksije

[English](README.md) | [Polski](README.pl.md) | [Deutsch](README.de.md) | [Čeština](README.cs.md) | [Español](README.es.md) | [Français](README.fr.md) | [Hrvatski](README.hr.md) | **Bosanski**

Višeplatformska Progressive Web App za vježbanje konjugacije glagola i promjene riječi u kontekstu, dizajnirana u švicarskom međunarodnom tipografskom stilu i složena varijabilnim pismom **[Allo](https://allo.joshpuckett.me/)**.

## Brzi početak

```bash
git clone https://github.com/adofai07/langquiz.git && cd langquiz && npm install && npm run dev
```

## Mogućnosti

- **Fokusirani kviz fleksije**: Vježbe dopunjavanja za konjugaciju i deklinaciju sa filterima vrsta riječi po jeziku (`Verbs` / glagoli, `Participles` / glagolski pridjevi, `Gerunds` / gerundiji u španskom, `Articles` / članovi u njemačkom, španskom i francuskom, `Transgressives` / glagolski prilozi u češkom, hrvatskom i bosanskom, `Nouns` / imenice, `Adjectives` / pridjevi, `Pronouns` / zamjenice), uključivanjem osnovnih oblika, direktnim značenjima lema, kratkim gramatičkim smjernicama (`m.`, `f.`, `m.pl.`, `formal` itd.), proširivim kontekstom poglavlja (`Show context`), strogim filtriranjem abecede, automatskim usklađivanjem velikih/malih slova (uključujući Caps Lock) i prečicama jednom tipkom za dijakritičke znakove.
- **Ugrađene kartice Study i Words**: Prebacivanje između prikaza **Quiz**, **Study** i **Words** u gornjoj traci bez gubitka trenutnog pitanja — sa kompletnim gramatičkim tabelama i offline morfološkim rječnikom (obrnuta pretraga promijenjenih oblika i akcentne boje prema rodu i živosti imenica) za svih sedam jezika.
- **Švicarski tipografski interfejs**: Asimetrična mreža, svijetli i tamni režim, kompaktne oznake `Archaic` / `Dated` za starije tekstove i podešavanje osa varijabilnog fonta **Allo** uživo (`wght`, `ROND`, `opsz`, `Kerning`).
- **65 ugrađenih korpusa iz javnog domena (poljski, njemački, češki, španski, francuski, hrvatski i bosanski)**:
  - **Poljski (11)**: *Bible (UBG)*, *20 000 mil podmorskiej żeglugi* (Verne), *W osiemdziesiąt dni dookoła świata* (Verne), *Pies Baskerville'ów* (Doyle), *Studium w szkarłacie* (Doyle), *Wyspa skarbów* (Stevenson), *Trzej muszkieterowie* (Dumas), *Przygody Tomka Sawyera* (Twain), *Alicja w Krainie Czarów* (Carroll), *Robinson Crusoe* (Defoe), *Król Maciuś Pierwszy* (Korczak).
  - **Njemački (10)**: *Bible (Schlachter 1951)*, *Zwanzigtausend Meilen unter'm Meer* (Verne), *Reise um die Erde in 80 Tagen* (Verne), *Späte Rache* (Doyle), *Die Schatzinsel* (Stevenson), *Die Abenteuer Tom Sawyers* (Twain), *Alice im Wunderland* (Carroll), *Robinson Crusoe* (Defoe), *Die Verwandlung* (Kafka), *Siddhartha* (Hesse).
  - **Češki (7)**: *Bible (Kralická)*, *Pes baskervillský* (Doyle), *Dva roky prázdnin* (Verne), *Robinson Crusoe* (Defoe), *Kniha džunglí* (Kipling), *Povídky z jedné kapsy* (Čapek), *Válka s mloky* (Čapek).
  - **Španski (10)**: *Bible (Reina-Valera 1909)*, *Veinte mil leguas de viaje submarino* (Verne), *La vuelta al mundo en ochenta días* (Verne), *El sabueso de los Baskerville* (Doyle), *La isla del tesoro* (Stevenson), *Las aventuras de Tom Sawyer* (Twain), *Don Quijote de la Mancha* (Cervantes), *Cuentos de amor, de locura y de muerte* (Quiroga), *Lazarillo de Tormes*, *Niebla* (Unamuno).
  - **Francuski (10)**: *Bible (Louis Segond 1910)*, *Vingt mille lieues sous les mers* (Verne), *Le Tour du monde en quatre-vingts jours* (Verne), *Voyage au centre de la Terre* (Verne), *Les Trois Mousquetaires* (Dumas), *Madame Bovary* (Flaubert), *Arsène Lupin, gentleman-cambrioleur* (Leblanc), *Le Fantôme de l'Opéra* (Leroux), *Candide, ou l'optimisme* (Voltaire), *Aventures d'Alice au pays des merveilles* (Carroll).
  - **Hrvatski (10)**: *Biblija (Hrvatski)*, *Čudnovate zgode šegrta Hlapića* (Brlić-Mažuranić), *Priče iz davnine* (Brlić-Mažuranić), *Zlatarevo zlato* (Šenoa), *Seljačka buna* (Šenoa), *Prijan Lovro* (Šenoa), *U registraturi* (Kovačić), *Posljednji Stipančići* (Novak), *Tena i Mrtvi kapitali* (Kozarac), *Alkar* (Šimunović).
  - **Bosanski (7)**: *Biblija (Daničić–Karadžić, ijekavski)*, *Bez nade* (Osman-Aziz), *Đul-begova Zejna i priče iz Mostara* (Ćorović), *Hercegovačke pripovijetke* (Ćorović), *Mahmut-beg i priče iz mahale* (Ćorović), *S planine i ispod planine* (Kočić), *Jazavac pred sudom i Simeun Đak* (Kočić).
- **Uvoz vlastitih knjiga**: Uvezite bilo koju `.txt` ili `.epub` knjigu pomoću skripti `scripts/build_book_corpus.py`, `scripts/build_corpus_fr.py` i `scripts/build_corpus_bhs.py`.
- **Offline PWA**: Mogućnost instalacije na računarima i mobilnim uređajima uz postepeno učitavanje pojedinih knjiga i poglavlja.
