# VERBA — Quiz de flexion minimaliste suisse

[English](README.md) | [Polski](README.pl.md) | [Deutsch](README.de.md) | [Čeština](README.cs.md) | [Español](README.es.md) | **Français** | [Hrvatski](README.hr.md) | [Bosanski](README.bs.md)

Une Progressive Web App multiplateforme pour pratiquer la conjugaison et la déclinaison en contexte, conçue dans le style typographique international suisse et composée avec la police variable **[Allo](https://allo.joshpuckett.me/)**.

## Démarrage rapide

```bash
git clone https://github.com/adofai07/langquiz.git && cd langquiz && npm install && npm run dev
```

## Fonctionnalités

- **Quiz de flexion ciblé** : Exercices à trous pour la conjugaison et la déclinaison avec filtres grammaticaux propres à chaque langue (`Verbs` / verbes, `Participles` / participes, `Gerunds` / gérondifs en espagnol, `Articles` / articles en allemand, espagnol et français, `Transgressives` / gérondifs en tchèque, `Nouns` / noms, `Adjectives` / adjectifs, `Pronouns` / pronoms), inclusion optionnelle des formes de base, gloses en ligne, indices grammaticaux concis (`m.`, `f.`, `m.pl.`, `formal`, etc.), contexte de chapitre dépliable (`Show context`), filtrage strict de l'alphabet, ajustement automatique de la casse (y compris avec Verr. Maj. activé) et raccourcis à une seule touche pour les signes diacritiques.
- **Onglets Study & Words intégrés** : Basculez entre **Quiz**, **Study** et **Words** dans la barre supérieure sans perdre la question en cours — avec des tableaux de référence complets et un dictionnaire morphologique hors ligne (recherche inverse par forme fléchie, couleurs d'accent selon le genre du nom et accès direct depuis les étiquettes de lemmes après vérification) pour les cinq langues.
- **Interface typographique suisse** : Grille asymétrique, modes clair et sombre, badges compacts `Archaic` / `Dated` pour les textes historiques et réglages en direct de la police variable **Allo** (`wght`, `ROND`, `opsz`, `Kerning`).
- **65 corpus intégrés du domaine public (polonais, allemand, tchèque, espagnol, français, croate et bosnien)** :
  - **Polonais (11)** : *Bible (UBG)*, *20 000 mil podmorskiej żeglugi* (Verne), *W osiemdziesiąt dni dookoła świata* (Verne), *Pies Baskerville'ów* (Doyle), *Studium w szkarłacie* (Doyle), *Wyspa skarbów* (Stevenson), *Trzej muszkieterowie* (Dumas), *Przygody Tomka Sawyera* (Twain), *Alicja w Krainie Czarów* (Carroll), *Robinson Crusoe* (Defoe), *Król Maciuś Pierwszy* (Korczak).
  - **Allemand (10)** : *Bible (Schlachter 1951)*, *Zwanzigtausend Meilen unter'm Meer* (Verne), *Reise um die Erde in 80 Tagen* (Verne), *Späte Rache* (Doyle), *Die Schatzinsel* (Stevenson), *Die Abenteuer Tom Sawyers* (Twain), *Alice im Wunderland* (Carroll), *Robinson Crusoe* (Defoe), *Die Verwandlung* (Kafka), *Siddhartha* (Hesse).
  - **Tchèque (7)** : *Bible (Kralická)*, *Pes baskervillský* (Doyle), *Dva roky prázdnin* (Verne), *Robinson Crusoe* (Defoe), *Kniha džunglí* (Kipling), *Povídky z jedné kapsy* (Čapek), *Válka s mloky* (Čapek).
  - **Espagnol (10)** : *Bible (Reina-Valera 1909)*, *Veinte mil leguas de viaje submarino* (Verne), *La vuelta al mundo en ochenta días* (Verne), *El sabueso de los Baskerville* (Doyle), *La isla del tesoro* (Stevenson), *Las aventuras de Tom Sawyer* (Twain), *Don Quijote de la Mancha* (Cervantes), *Cuentos de amor, de locura y de muerte* (Quiroga), *Lazarillo de Tormes*, *Niebla* (Unamuno).
  - **Français (10)** : *Bible (Louis Segond 1910)*, *Vingt mille lieues sous les mers* (Verne), *Le Tour du monde en quatre-vingts jours* (Verne), *Voyage au centre de la Terre* (Verne), *Les Trois Mousquetaires* (Dumas), *Madame Bovary* (Flaubert), *Arsène Lupin, gentleman-cambrioleur* (Leblanc), *Le Fantôme de l'Opéra* (Leroux), *Candide, ou l'optimisme* (Voltaire), *Aventures d'Alice au pays des merveilles* (Carroll).
  - **Croate (10)** : *Biblija (Hrvatski)*, *Čudnovate zgode šegrta Hlapića* (Brlić-Mažuranić), *Priče iz davnine* (Brlić-Mažuranić), *Zlatarevo zlato* (Šenoa), *Seljačka buna* (Šenoa), *Prijan Lovro* (Šenoa), *U registraturi* (Kovačić), *Posljednji Stipančići* (Novak), *Tena i Mrtvi kapitali* (Kozarac), *Alkar* (Šimunović).
  - **Bosnien (7)** : *Biblija (Daničić–Karadžić, ijekavski)*, *Bez nade* (Osman-Aziz), *Đul-begova Zejna i priče iz Mostara* (Ćorović), *Hercegovačke pripovijetke* (Ćorović), *Mahmut-beg i priče iz mahale* (Ćorović), *S planine i ispod planine* (Kočić), *Jazavac pred sudom i Simeun Đak* (Kočić).
- **Importateur de livres personnalisés** : Importez n'importe quel livre `.txt` ou `.epub` via `scripts/build_book_corpus.py` et `scripts/build_corpus_fr.py`.
- **PWA hors ligne** : Installable sur ordinateurs et mobiles avec chargement différé par livre et par chapitre.
