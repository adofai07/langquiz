# VERBA — Cuestionario minimalista suizo de flexión

[English](README.md) | [Polski](README.pl.md) | [Deutsch](README.de.md) | [Čeština](README.cs.md) | **Español** | [Français](README.fr.md) | [Hrvatski](README.hr.md) | [Bosanski](README.bs.md)

Aplicación web progresiva (PWA) multiplataforma para practicar conjugación verbal y declinación en contexto, diseñada en Estilo Tipográfico Internacional suizo y compuesta con la fuente variable **[Allo](https://allo.joshpuckett.me/)**.

## Inicio rápido

```bash
git clone https://github.com/adofai07/langquiz.git && cd langquiz && npm install && npm run dev
```

## Características

- **Cuestionario de flexión enfocado**: Ejercicios de completar huecos para conjugación y declinación con filtros gramaticales propios de cada idioma (`Verbs` / verbos, `Participles` / participios, `Gerunds` / gerundios en español, `Articles` / artículos en alemán, español y francés, `Transgressives` / transgresivos en checo, `Nouns` / sustantivos, `Adjectives` / adjetivos, `Pronouns` / pronombres), opción de incluir formas base, significados de lemas en línea, pistas gramaticales concisas (`m.`, `f.`, `m.pl.`, `formal`, etc.), contexto desplegable del capítulo (`Show context`), filtrado estricto de alfabeto, ajuste automático de mayúsculas y minúsculas (incluso con Bloq Mayús activado) y atajos de una sola tecla para signos diacríticos.
- **Pestañas Study y Words integradas**: Alterna entre **Quiz**, **Study** y **Words** desde la barra superior sin perder la pregunta actual — con tablas gramaticales completas y un diccionario morfológico sin conexión (búsqueda inversa por forma flexionada y acentos de color según el género del sustantivo) para los cinco idiomas.
- **Interfaz tipográfica suiza**: Retícula asimétrica, modo claro y oscuro, etiquetas compactas `Archaic` / `Dated` para textos históricos y controles en vivo de los ejes variables de **Allo** (`wght`, `ROND`, `opsz`, `Kerning`).
- **65 corpus integrados de dominio público (polaco, alemán, checo, español, francés, croata y bosnio)**:
  - **Polaco (11)**: *Bible (UBG)*, *20 000 mil podmorskiej żeglugi* (Verne), *W osiemdziesiąt dni dookoła świata* (Verne), *Pies Baskerville'ów* (Doyle), *Studium w szkarłacie* (Doyle), *Wyspa skarbów* (Stevenson), *Trzej muszkieterowie* (Dumas), *Przygody Tomka Sawyera* (Twain), *Alicja w Krainie Czarów* (Carroll), *Robinson Crusoe* (Defoe), *Król Maciuś Pierwszy* (Korczak).
  - **Alemán (10)**: *Bible (Schlachter 1951)*, *Zwanzigtausend Meilen unter'm Meer* (Verne), *Reise um die Erde in 80 Tagen* (Verne), *Späte Rache* (Doyle), *Die Schatzinsel* (Stevenson), *Die Abenteuer Tom Sawyers* (Twain), *Alice im Wunderland* (Carroll), *Robinson Crusoe* (Defoe), *Die Verwandlung* (Kafka), *Siddhartha* (Hesse).
  - **Checo (7)**: *Bible (Kralická)*, *Pes baskervillský* (Doyle), *Dva roky prázdnin* (Verne), *Robinson Crusoe* (Defoe), *Kniha džunglí* (Kipling), *Povídky z jedné kapsy* (Čapek), *Válka s mloky* (Čapek).
  - **Español (10)**: *Biblia (Reina-Valera 1909)*, *Veinte mil leguas de viaje submarino* (Verne), *La vuelta al mundo en ochenta días* (Verne), *El sabueso de los Baskerville* (Doyle), *La isla del tesoro* (Stevenson), *Las aventuras de Tom Sawyer* (Twain), *Don Quijote de la Mancha* (Cervantes), *Cuentos de amor, de locura y de muerte* (Quiroga), *Lazarillo de Tormes*, *Niebla* (Unamuno).
  - **Francés (10)**: *Bible (Louis Segond 1910)*, *Vingt mille lieues sous les mers* (Verne), *Le Tour du monde en quatre-vingts jours* (Verne), *Voyage au centre de la Terre* (Verne), *Les Trois Mousquetaires* (Dumas), *Madame Bovary* (Flaubert), *Arsène Lupin, gentleman-cambrioleur* (Leblanc), *Le Fantôme de l'Opéra* (Leroux), *Candide, ou l'optimisme* (Voltaire), *Aventures d'Alice au pays des merveilles* (Carroll).
  - **Croata (10)**: *Biblija (Hrvatski)*, *Čudnovate zgode šegrta Hlapića* (Brlić-Mažuranić), *Priče iz davnine* (Brlić-Mažuranić), *Zlatarevo zlato* (Šenoa), *Seljačka buna* (Šenoa), *Prijan Lovro* (Šenoa), *U registraturi* (Kovačić), *Posljednji Stipančići* (Novak), *Tena i Mrtvi kapitali* (Kozarac), *Alkar* (Šimunović).
  - **Bosnio (7)**: *Biblija (Daničić–Karadžić, ijekavski)*, *Bez nade* (Osman-Aziz), *Đul-begova Zejna i priče iz Mostara* (Ćorović), *Hercegovačke pripovijetke* (Ćorović), *Mahmut-beg i priče iz mahale* (Ćorović), *S planine i ispod planine* (Kočić), *Jazavac pred sudom i Simeun Đak* (Kočić).
- **Importador de libros propios**: Importa cualquier libro `.txt` o `.epub` en polaco, alemán, checo, español o francés mediante `scripts/build_book_corpus.py` y `scripts/build_corpus_fr.py`.
- **PWA sin conexión**: Instalable en navegadores de escritorio y móviles con carga diferida por libro y capítulo.
