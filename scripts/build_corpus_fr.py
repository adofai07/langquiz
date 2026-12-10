"""
Build French inflected word-form quiz corpora for VERBA:
  1. La Bible (Louis Segond 1910) -> public/data/fr-bible-lsg1910/
  2. Public-domain French classic books (.txt and .epub) -> public/data/fr-*/

Extracts all 6 French word-form categories via spaCy (`fr_core_news_lg`) cross-verified
against UniMorph (`raw_data/unimorph/fra.tsv`) and Kaikki French Wiktionary (`raw_data/lexicons/fr.json`):
  - 'v': finite conjugated verbs + infinitives (isBase=True)
  - 'p': verbal past & present participles (VerbForm=Part)
  - 'd': definite & indefinite articles (le/la/les -> le; un/une/des -> un)
  - 'n': nouns (plural inflected; singular isBase=True)
  - 'a': adjectives (feminine/plural normalized to masculine singular lemma)
  - 'r': pronouns & possessive/demonstrative determiners

Translates book sentences (and any verse-count-mismatched Bible chapters) locally on
GPU using Helsinki-NLP/opus-mt-fr-en, caching translations in raw_data/translations_*.json.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

# Prevent broken optional torchao import from blocking transformers MarianMT
sys.modules["torchao"] = None

import spacy

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "raw_data"
DATA_DIR = ROOT / "public" / "data"
LS1910_PATH = RAW_DIR / "fr_ls1910.json"
BSB_PATH = RAW_DIR / "en_bsb.json"

FR_WORD_RE = re.compile(r"^[A-Za-zÀÂÆÇÉÈÊËÎÏÔŒÙÛÜŸàâæçéèêëîïôœùûüÿ]+$")

ARTICLE_LEMMAS: Dict[str, str] = {
    "le": "le", "la": "le", "les": "le",
    "un": "un", "une": "un", "des": "un",
}

PRONOUN_LEMMAS: Dict[str, str] = {
    # Personal & tonic
    "je": "je", "me": "je", "moi": "je",
    "tu": "tu", "te": "tu", "toi": "tu",
    "il": "il", "elle": "il", "ils": "il", "elles": "il",
    "lui": "il", "leur": "il", "eux": "il",
    "nous": "nous", "vous": "vous",
    "se": "se", "soi": "se",
    "on": "on",
    # Possessive determiners & pronouns
    "mon": "mon", "ma": "mon", "mes": "mon",
    "ton": "ton", "ta": "ton", "tes": "ton",
    "son": "son", "sa": "son", "ses": "son",
    "notre": "notre", "nos": "notre",
    "votre": "votre", "vos": "votre",
    "leurs": "leur",
    "mien": "mien", "mienne": "mien", "miens": "mien", "miennes": "mien",
    "tien": "tien", "tienne": "tien", "tiens": "tien", "tiennes": "tien",
    "sien": "sien", "sienne": "sien", "siens": "sien", "siennes": "sien",
    # Demonstratives
    "ce": "ce", "cet": "ce", "cette": "ce", "ces": "ce",
    "celui": "celui", "celle": "celui", "ceux": "celui", "celles": "celui",
    # Relatives / Interrogatives / Indefinites
    "lequel": "lequel", "laquelle": "lequel", "lesquels": "lequel", "lesquelles": "lequel",
    "auquel": "lequel", "auxquels": "lequel", "auxquelles": "lequel",
    "duquel": "lequel", "desquels": "lequel", "desquelles": "lequel",
    "tout": "tout", "toute": "tout", "tous": "tout", "toutes": "tout",
    "quel": "quel", "quelle": "quel", "quels": "quel", "quelles": "quel",
    "aucun": "aucun", "aucune": "aucun", "aucuns": "aucun", "aucunes": "aucun",
    "chacun": "chacun", "chacune": "chacun",
    "certain": "certain", "certaine": "certain", "certains": "certain", "certaines": "certain",
    "autre": "autre", "autres": "autre",
    "même": "même", "mêmes": "même",
    "tel": "tel", "telle": "tel", "tels": "tel", "telles": "tel",
    "nul": "nul", "nulle": "nul", "nuls": "nul", "nulles": "nul",
}

# High-frequency irregular French forms (guarantees zero spaCy lemma ambiguity)
HIGH_FREQ_VERB_LEMMAS: Dict[str, str] = {
    "suis": "être", "es": "être", "est": "être", "sommes": "être", "êtes": "être", "sont": "être",
    "étais": "être", "était": "être", "étions": "être", "étiez": "être", "étaient": "être",
    "fus": "être", "fut": "être", "fûmes": "être", "fûtes": "être", "furent": "être",
    "serai": "être", "seras": "être", "sera": "être", "serons": "être", "serez": "être", "seront": "être",
    "serais": "être", "serait": "être", "serions": "être", "seriez": "être", "seraient": "être",
    "sois": "être", "soit": "être", "soyons": "être", "soyez": "être", "soient": "être",
    "fusse": "être", "fusses": "être", "fût": "être", "fussions": "être", "fussiez": "être", "fussent": "être",
    "été": "être", "étant": "être",
    "ai": "avoir", "as": "avoir", "a": "avoir", "avons": "avoir", "avez": "avoir", "ont": "avoir",
    "avais": "avoir", "avait": "avoir", "avions": "avoir", "aviez": "avoir", "avaient": "avoir",
    "eus": "avoir", "eut": "avoir", "eûmes": "avoir", "eûtes": "avoir", "eurent": "avoir",
    "aurai": "avoir", "auras": "avoir", "aura": "avoir", "aurons": "avoir", "aurez": "avoir", "auront": "avoir",
    "aurais": "avoir", "aurait": "avoir", "aurions": "avoir", "auriez": "avoir", "auraient": "avoir",
    "aie": "avoir", "aies": "avoir", "ait": "avoir", "ayons": "avoir", "ayez": "avoir", "aient": "avoir",
    "eusse": "avoir", "eusses": "avoir", "eût": "avoir", "eussions": "avoir", "eussiez": "avoir", "eussent": "avoir",
    "eu": "avoir", "eue": "avoir", "eus": "avoir", "eues": "avoir", "ayant": "avoir",
    "vais": "aller", "vas": "aller", "va": "aller", "allons": "aller", "allez": "aller", "vont": "aller",
    "irai": "aller", "iras": "aller", "ira": "aller", "irons": "aller", "irez": "aller", "iront": "aller",
    "irais": "aller", "irait": "aller", "irions": "aller", "iriez": "aller", "iraient": "aller",
    "aille": "aller", "ailles": "aller", "aillent": "aller",
    "fais": "faire", "fait": "faire", "faite": "faire", "faits": "faire", "faites": "faire",
    "faisons": "faire", "font": "faire", "fis": "faire", "fit": "faire", "firent": "faire",
    "ferai": "faire", "feras": "faire", "fera": "faire", "ferons": "faire", "ferez": "faire", "feront": "faire",
    "fasse": "faire", "fasses": "faire", "fassions": "faire", "fassiez": "faire", "fassent": "faire",
    "dis": "dire", "dit": "dire", "dite": "dire", "dits": "dire", "dites": "dire", "disons": "dire", "disent": "dire", "dirent": "dire",
    "peux": "pouvoir", "puis": "pouvoir", "peut": "pouvoir", "pouvons": "pouvoir", "pouvez": "pouvoir", "peuvent": "pouvoir",
    "pus": "pouvoir", "put": "pouvoir", "purent": "pouvoir", "pu": "pouvoir", "puisse": "pouvoir", "puissent": "pouvoir",
    "veux": "vouloir", "veut": "vouloir", "voulons": "vouloir", "voulez": "vouloir", "veulent": "vouloir",
    "voulus": "vouloir", "voulut": "vouloir", "voulurent": "vouloir", "veuille": "vouloir", "veuillez": "vouloir",
    "dois": "devoir", "doit": "devoir", "devons": "devoir", "devez": "devoir", "doivent": "devoir",
    "dus": "devoir", "dut": "devoir", "durent": "devoir", "dû": "devoir", "due": "devoir",
    "sais": "savoir", "sait": "savoir", "savons": "savoir", "savez": "savoir", "savent": "savoir",
    "sus": "savoir", "sut": "savoir", "surent": "savoir", "su": "savoir", "sache": "savoir", "sachez": "savoir",
    "vois": "voir", "voit": "voir", "voyons": "voir", "voyez": "voir", "voient": "voir",
    "vis": "voir", "vit": "voir", "virent": "voir", "vu": "voir", "vue": "voir", "vus": "voir", "vues": "voir",
    "viens": "venir", "vient": "venir", "venons": "venir", "venez": "venir", "viennent": "venir",
    "vins": "venir", "vint": "venir", "vinrent": "venir", "venu": "venir", "venue": "venir", "venus": "venir", "venues": "venir",
    "prends": "prendre", "prend": "prendre", "prenons": "prendre", "prenez": "prendre", "prennent": "prendre",
    "pris": "prendre", "prit": "prendre", "prirent": "prendre", "prise": "prendre", "prises": "prendre",
    "mets": "mettre", "met": "mettre", "mettons": "mettre", "mettez": "mettre", "mettent": "mettre",
    "mis": "mettre", "mit": "mettre", "mirent": "mettre", "mise": "mettre", "mises": "mettre",
    "prendrai": "prendre", "prendras": "prendre", "prendra": "prendre", "prendrons": "prendre", "prendrez": "prendre", "prendront": "prendre",
    "prendrais": "prendre", "prendrait": "prendre", "prendrions": "prendre", "prendriez": "prendre", "prendraient": "prendre",
    "mangerai": "manger", "mangeras": "manger", "mangera": "manger", "mangerons": "manger", "mangerez": "manger", "mangeront": "manger",
    "lut": "lire", "lurent": "lire", "lis": "lire", "lit": "lire", "lisons": "lire", "lisez": "lire", "lisent": "lire", "lu": "lire", "lue": "lire",
    "faut": "falloir", "fallait": "falloir", "fallut": "falloir", "faudra": "falloir", "faudrait": "falloir", "faille": "falloir", "fallu": "falloir",
    "fesais": "faire", "fesait": "faire", "fesaient": "faire", "fesons": "faire", "fesez": "faire",
    "ote": "ôter", "otes": "ôter", "otez": "ôter", "otent": "ôter", "ota": "ôter", "otai": "ôter",
    "tient": "tenir", "tiennent": "tenir", "tenez": "tenir",
}

FR_NON_VERBS: Set[str] = {"voici", "voilà", "pas", "point", "ci", "là", "toi", "moi", "lui", "eux", "en", "y", "ne", "plus", "très", "bien"}
FR_PROPER_SKIP: Set[str] = {
    "nautilus", "fix", "bonacieux", "mme", "mmes", "mlle", "israël", "fogg", "phileas",
    "aouda", "passepartout", "nemo", "aronnax", "candide", "cunégonde", "pangloss",
    "athos", "porthos", "aramis", "milady", "bovary", "emma", "homais", "lupin",
    "ganimard", "raoul", "christine", "erik", "alice",
    "élisée", "sisera", "daroga", "juda", "sédécias", "babylone", "amoréens", "amoréen",
}

# Canonical 66 books matching Protestant order (same IDs as pl/de/cs/es)
BOOKS_META: List[Tuple[str, str, str]] = [
    ("gn", "Genèse", "Genesis"),
    ("ex", "Exode", "Exodus"),
    ("lv", "Lévitique", "Leviticus"),
    ("nm", "Nombres", "Numbers"),
    ("dt", "Deutéronome", "Deuteronomy"),
    ("js", "Josué", "Joshua"),
    ("jz", "Juges", "Judges"),
    ("rt", "Ruth", "Ruth"),
    ("1sm", "1 Samuel", "1 Samuel"),
    ("2sm", "2 Samuel", "2 Samuel"),
    ("1rs", "1 Rois", "1 Kings"),
    ("2rs", "2 Rois", "2 Kings"),
    ("1cr", "1 Chroniques", "1 Chronicles"),
    ("2cr", "2 Chroniques", "2 Chronicles"),
    ("ed", "Esdras", "Ezra"),
    ("ne", "Néhémie", "Nehemiah"),
    ("et", "Esther", "Esther"),
    ("job", "Job", "Job"),
    ("sl", "Psaumes", "Psalms"),
    ("pv", "Proverbes", "Proverbs"),
    ("ec", "Ecclésiaste", "Ecclesiastes"),
    ("ct", "Cantique des Cantiques", "Song of Solomon"),
    ("is", "Ésaïe", "Isaiah"),
    ("jr", "Jérémie", "Jeremiah"),
    ("lm", "Lamentations", "Lamentations"),
    ("ez", "Ézéchiel", "Ezekiel"),
    ("dn", "Daniel", "Daniel"),
    ("os", "Osée", "Hosea"),
    ("jl", "Joël", "Joel"),
    ("am", "Amos", "Amos"),
    ("ob", "Abdias", "Obadiah"),
    ("jn", "Jonas", "Jonah"),
    ("mq", "Michée", "Micah"),
    ("na", "Nahum", "Nahum"),
    ("hc", "Habakuk", "Habakkuk"),
    ("sf", "Sophonie", "Zephaniah"),
    ("ag", "Aggée", "Haggai"),
    ("zc", "Zacharie", "Zechariah"),
    ("ml", "Malachie", "Malachi"),
    ("mt", "Matthieu", "Matthew"),
    ("mc", "Marc", "Mark"),
    ("lc", "Luc", "Luke"),
    ("jo", "Jean", "John"),
    ("atos", "Actes", "Acts"),
    ("rm", "Romains", "Romans"),
    ("1co", "1 Corinthiens", "1 Corinthians"),
    ("2co", "2 Corinthiens", "2 Corinthians"),
    ("gl", "Galates", "Galatians"),
    ("ef", "Éphésiens", "Ephesians"),
    ("fp", "Philippiens", "Philippians"),
    ("cl", "Colossiens", "Colossians"),
    ("1ts", "1 Thessaloniciens", "1 Thessalonians"),
    ("2ts", "2 Thessaloniciens", "2 Thessalonians"),
    ("1tm", "1 Timothée", "1 Timothy"),
    ("2tm", "2 Timothée", "2 Timothy"),
    ("tt", "Tite", "Titus"),
    ("fm", "Philémon", "Philemon"),
    ("hb", "Hébreux", "Hebrews"),
    ("tg", "Jacques", "James"),
    ("1pe", "1 Pierre", "1 Peter"),
    ("2pe", "2 Pierre", "2 Peter"),
    ("1jo", "1 Jean", "1 John"),
    ("2jo", "2 Jean", "2 John"),
    ("3jo", "3 Jean", "3 John"),
    ("jd", "Jude", "Jude"),
    ("ap", "Apocalypse", "Revelation"),
]


def normalize_french_text(text: str) -> str:
    """Clean French whitespace & narrow non-breaking spaces into crisp readable text."""
    s = text.replace("\u202f", " ").replace("\u00a0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


# ─── Morphological Verification Tables (UniMorph fra + Kaikki fr.json) ────────

_FR_RESOURCES = None


def _fix_unbalanced_parens(g: str) -> str:
    g = re.sub(r"\s*\([^)]*$", "", g).strip()
    g = re.sub(r"\s*\([^)]{16,}\)", "", g).strip(" ;,:-")
    # Drop stray unmatched ')' left when Wiktionary glosses are split mid-parenthetical
    out_chars: List[str] = []
    depth = 0
    for ch in g:
        if ch == "(":
            depth += 1
            out_chars.append(ch)
        elif ch == ")":
            if depth > 0:
                depth -= 1
                out_chars.append(ch)
        else:
            out_chars.append(ch)
    return "".join(out_chars).strip(" ;,:-")


def get_fr_resources():
    global _FR_RESOURCES
    if _FR_RESOURCES is not None:
        return _FR_RESOURCES

    nlp = spacy.load("fr_core_news_lg", disable=["ner", "parser"])

    # Frequency map for disambiguating homograph verb forms
    freq_map: Dict[str, int] = {}
    fp = RAW_DIR / "freq" / "fr_50k.txt"
    if fp.exists():
        for line in fp.read_text(encoding="utf-8", errors="ignore").splitlines():
            p = line.split()
            if len(p) >= 2 and p[1].isdigit():
                freq_map[p[0].lower()] = max(freq_map.get(p[0].lower(), 0), int(p[1]))

    # Load Kaikki fr.json FIRST so we know modern French verbs & singular nouns (purges Old French verbs in UniMorph fra.tsv!)
    adj_to_masc: Dict[str, str] = {}
    noun_to_sg: Dict[str, str] = {}
    gloss_map: Dict[str, str] = {}
    valid_verbs: Set[str] = set(HIGH_FREQ_VERB_LEMMAS.values())
    singular_nouns: Set[str] = set()
    modern_fr_verbs: Set[str] = set(HIGH_FREQ_VERB_LEMMAS.values())
    lex_path = RAW_DIR / "lexicons" / "fr.json"
    if lex_path.exists():
        raw_lex: Dict[str, list] = json.loads(lex_path.read_text(encoding="utf-8"))
        singular_nouns = {
            k_str.split("|", 1)[0] for k_str in raw_lex if k_str.endswith("|n")
        }
        pos_prio = {"v": 0, "a": 1, "d": 2, "r": 3, "n": 4}
        gloss_prio: Dict[str, int] = {}
        for key_str, val in raw_lex.items():
            if "|" not in key_str:
                continue
            lem, k = key_str.split("|", 1)
            gloss = str(val[0]) if val else ""
            if gloss:
                g = _fix_unbalanced_parens(gloss)
                seen_p: Set[str] = set()
                parts_g: List[str] = []
                for p_g in g.split(";"):
                    pc = _fix_unbalanced_parens(p_g)
                    if pc and pc.lower() not in seen_p:
                        seen_p.add(pc.lower())
                        parts_g.append(pc)
                g = "; ".join(parts_g)
                pr = pos_prio.get(k, 9)
                if g:
                    gloss_map[f"{lem}|{k}"] = g
                    if lem not in gloss_map or pr < gloss_prio.get(lem, 99):
                        gloss_map[lem] = g
                        gloss_prio[lem] = pr
            if k == "v":
                valid_verbs.add(lem)
                modern_fr_verbs.add(lem)
            if len(val) >= 5 and isinstance(val[4], dict):
                infl = val[4]
                if k == "a":
                    for f_val in infl.values():
                        fl = f_val.lower()
                        if fl != lem and fl not in adj_to_masc:
                            adj_to_masc[fl] = lem
                elif k == "n" and "pl" in infl:
                    pl_low = infl["pl"].lower()
                    if pl_low != lem and pl_low not in singular_nouns and pl_low not in noun_to_sg:
                        noun_to_sg[pl_low] = lem

    # Crisp French pronoun, article & homograph gloss overrides (replaces verbose Wiktionary boilerplate)
    for k_ov, g_ov in [
        ("je", "I, me"), ("tu", "you (sg.)"), ("il", "he, it"), ("elle", "she, it"),
        ("on", "one, people, we"), ("nous", "we, us"), ("vous", "you (pl./formal)"),
        ("se", "oneself, each other"), ("moi", "me"), ("toi", "you (sg.)"),
        ("lui", "him, her, to him/her"), ("eux", "them (m.)"),
        ("le", "the"), ("un", "a, an; some"), ("du", "some, of the"),
        ("ce", "this, that"), ("celui", "the one, that"), ("lequel", "which one"),
        ("mon", "my"), ("ton", "your (sg.)"), ("son", "his, her, its"),
        ("notre", "our"), ("votre", "your (pl./formal)"), ("leur", "their; to them"),
        ("quel", "which, what"), ("tout", "all, every, whole"), ("aucun", "no, none, any"),
        ("chacun", "each one, everyone"), ("même", "same; self"), ("autre", "other, another"),
        ("tel", "such"), ("nul", "no, none, null"), ("ténèbres", "darkness, gloom"),
        ("ténèbre", "darkness, gloom"), ("éternel", "the LORD; eternal"),
        ("cœur", "heart"), ("coeur", "heart"), ("israël", "Israel"),
        ("cri", "cry, shout, scream"), ("cri|n", "cry, shout, scream"),
        ("insigne|n", "badge, insignia"), ("insigne|a", "distinguished, remarkable"),
        ("désert|n", "desert, wilderness"), ("désert|a", "deserted, desolate"),
        ("moindre", "least, slightest, lesser"), ("moindre|a", "least, slightest, lesser"),
        ("avenir", "future"), ("avenir|n", "future"),
        ("pâque", "Passover; Easter"), ("pâques", "Easter; Passover"),
        ("gésir", "to lie (reclining/buried)"), ("gésir|v", "to lie (reclining/buried)"),
        ("médire", "to speak ill of, slander"), ("médire|v", "to speak ill of, slander"),
        ("ôter", "to remove, take off, take away"), ("ôter|v", "to remove, take off, take away"),
        ("stupéfait", "astonished, stunned, amazed"), ("stupéfait|a", "astonished, stunned, amazed"),
        ("œil", "eye"), ("œil|n", "eye"),
        ("œuvre", "work, deed, artwork"), ("œuvre|n", "work, deed, artwork"),
        ("sœur", "sister"), ("sœur|n", "sister"),
        ("vœu", "vow, wish"), ("vœu|n", "vow, wish"),
        ("bœuf", "ox, beef"), ("bœuf|n", "ox, beef"),
        ("nœud", "knot, node"), ("nœud|n", "knot, node"),
        ("mœurs", "customs, manners, morals"), ("mœurs|n", "customs, manners, morals"),
        ("manœuvre", "maneuver, operation"), ("manœuvre|n", "maneuver, operation"),
        ("daroga", "chief of police (Persian)"), ("daroga|n", "chief of police (Persian)"),
        ("foi", "faith, belief, trust"), ("foi|n", "faith, belief, trust"),
        ("million", "million"), ("million|n", "million"),
        ("cent", "hundred"), ("cent|a", "hundred"),
        ("terrestre", "terrestrial, earthly"), ("terrestre|a", "terrestrial, earthly"),
        ("côte", "coast, shore; rib; slope"), ("côte|n", "coast, shore; rib; slope"),
        ("enfantin", "childish, infantile"), ("enfantin|a", "childish, infantile"),
        ("plier", "to fold, bend"), ("plier|v", "to fold, bend"),
        ("filet", "net; trickle; fillet"), ("filet|n", "net; trickle; fillet"),
    ]:
        gloss_map[k_ov] = g_ov
        if "|" not in k_ov:
            for rk in ("r", "d"):
                if f"{k_ov}|{rk}" in gloss_map:
                    gloss_map[f"{k_ov}|{rk}"] = g_ov

    # UniMorph fra verb lookup — strictly filtered to modern French verbs (excludes Old French porprendre/mangier/cachier/leisir/paser/taisir!)
    um_form_to_lemmas: Dict[str, Set[str]] = {}
    um_pp_to_lemmas: Dict[str, Set[str]] = {}
    um_path = RAW_DIR / "unimorph" / "fra.tsv"
    if um_path.exists():
        with open(um_path, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\r\n").split("\t")
                if len(p) < 3:
                    continue
                lem, form, feat = p[0].lower(), p[1].lower(), p[2]
                if " " in lem or lem not in modern_fr_verbs:
                    continue
                if " " not in form:
                    um_form_to_lemmas.setdefault(form, set()).add(lem)
                if feat == "V.PTCP;PST":
                    um_pp_to_lemmas.setdefault(form, set()).add(lem)
                    for ext in ("e", "s", "es"):
                        if not form.endswith(ext):
                            um_pp_to_lemmas.setdefault(form + ext, set()).add(lem)
                    if form.endswith("s"):
                        um_pp_to_lemmas.setdefault(form + "e", set()).add(lem)
                        um_pp_to_lemmas.setdefault(form + "es", set()).add(lem)

    # Common irregular French adjective agreement fallbacks
    for fem, masc in [
        ("belle", "beau"), ("bel", "beau"), ("beaux", "beau"), ("belles", "beau"),
        ("nouvelle", "nouveau"), ("nouvel", "nouveau"), ("nouveaux", "nouveau"), ("nouvelles", "nouveau"),
        ("vieille", "vieux"), ("vieil", "vieux"), ("vieilles", "vieux"),
        ("folle", "fou"), ("fol", "fou"), ("fous", "fou"), ("folles", "fou"),
        ("molle", "mou"), ("mol", "mou"), ("mous", "mou"), ("molles", "mou"),
        ("blanche", "blanc"), ("blanches", "blanc"),
        ("franche", "franc"), ("franches", "franc"),
        ("sèche", "sec"), ("sèches", "sec"),
        ("fraîche", "frais"), ("fraîches", "frais"),
        ("douce", "doux"), ("douces", "doux"),
        ("fausse", "faux"), ("fausses", "faux"),
        ("longue", "long"), ("longues", "long"),
        ("publique", "public"), ("publiques", "public"),
        ("grecque", "grec"), ("grecques", "grec"),
        ("bonne", "bon"), ("bonnes", "bon"),
        ("ancienne", "ancien"), ("anciennes", "ancien"),
        ("première", "premier"), ("premières", "premier"),
        ("dernière", "dernier"), ("dernières", "dernier"),
        ("entière", "entier"), ("entières", "entier"),
        ("chère", "cher"), ("chères", "cher"),
        ("légère", "léger"), ("légères", "léger"),
        ("quelle", "quel"), ("quels", "quel"), ("quelles", "quel"),
    ]:
        adj_to_masc[fem] = masc

    _FR_RESOURCES = (nlp, freq_map, valid_verbs, um_form_to_lemmas, um_pp_to_lemmas, adj_to_masc, noun_to_sg, singular_nouns, gloss_map)
    return _FR_RESOURCES


def is_valid_french_infinitive(lemma: str, valid_verbs: Set[str]) -> bool:
    if not lemma or len(lemma) < 3 or not FR_WORD_RE.match(lemma) or lemma != lemma.lower():
        return False
    if lemma in valid_verbs:
        return True
    return lemma.endswith(("er", "ir", "re", "oir", "ïr"))


def resolve_french_verb_lemma(
    surf_low: str,
    spacy_lem: str,
    is_part: bool,
    valid_verbs: Set[str],
    um_form_to_lemmas: Dict[str, Set[str]],
    um_pp_to_lemmas: Dict[str, Set[str]],
    freq_map: Dict[str, int],
) -> str:
    if surf_low in HIGH_FREQ_VERB_LEMMAS:
        return HIGH_FREQ_VERB_LEMMAS[surf_low]

    if is_part:
        cands = um_pp_to_lemmas.get(surf_low)
        if cands:
            if spacy_lem in cands:
                return spacy_lem
            return max(cands, key=lambda l: (freq_map.get(l, 0), -len(l)))

    cands = um_form_to_lemmas.get(surf_low)
    if cands:
        if spacy_lem in cands:
            return spacy_lem
        return max(cands, key=lambda l: (freq_map.get(l, 0), -len(l)))

    if spacy_lem in valid_verbs:
        return spacy_lem
    if is_valid_french_infinitive(spacy_lem, valid_verbs):
        return spacy_lem
    return ""


# Forms that are ALWAYS finite passé simple (never past participles, even if spaCy mis-tags them)
ALWAYS_FINITE_FORMS: Set[str] = {
    "fit", "mit", "prit", "fut", "eut", "vint", "tint", "vit", "courut", "mourut",
    "finit", "partit", "sortit", "choisit", "servit", "sentit", "saisit", "remplit",
    "bâtit", "sourit", "put", "voulut", "dut", "sut", "crut", "but", "lut", "vécut",
    "reçut", "aperçut", "connut", "parut", "disparut", "plut", "fallut", "valut",
}

# Forms identical in finite present/passé simple and masculine singular past participle:
# only treat as participle ('p') when preceded within the clause by avoir/être auxiliary.
AMBIGUOUS_PART_FINITE: Set[str] = {
    "dit", "fait", "mis", "pris", "écrit", "conduit", "produit", "construit", "détruit",
    "traduit", "instruit", "réduit", "introduit", "séduit", "cuit", "suffit", "lit", "rit",
    "appris", "compris", "repris", "surpris", "entrepris", "permis", "promis", "remis",
    "soumis", "admis", "commis", "émis", "transmis", "décrit", "inscrit", "prescrit",
    "transcrit", "interdit", "prédit", "contredit", "refait", "défait", "satisfait",
}

AUX_LEMMAS_SET: Set[str] = {"avoir", "être"}


def _has_preceding_auxiliary(doc, idx: int) -> bool:
    """Return True if a form of avoir/être precedes tok[idx] within 4 tokens in the same clause."""
    for j in range(idx - 1, max(-1, idx - 5), -1):
        prev = doc[j]
        if prev.is_punct and prev.text in (",", ";", ":", ".", "!", "?", "—", "–", "«", "»"):
            break
        p_low = prev.text.lower()
        if prev.pos_ == "AUX" or prev.lemma_.lower() in AUX_LEMMAS_SET or HIGH_FREQ_VERB_LEMMAS.get(p_low) in AUX_LEMMAS_SET:
            return True
    return False


def tag_french_sentences(texts: List[str]) -> List[List[list]]:
    """Tag French sentences into VERBA spans [start, end, lemma, kind, (1 if isBase)]."""
    nlp, freq_map, valid_verbs, um_form_to_lemmas, um_pp_to_lemmas, adj_to_masc, noun_to_sg, singular_nouns, _ = get_fr_resources()
    all_spans: List[List[list]] = []

    for doc in nlp.pipe(texts, batch_size=512):
        spans: List[list] = []
        for tok in doc:
            surf = tok.text
            if not FR_WORD_RE.match(surf):
                continue
            start, end = tok.idx, tok.idx + len(surf)
            pos = tok.pos_
            s_low = surf.lower()
            raw_lem = tok.lemma_.lower().strip()

            # Skip hyphenated proper-noun fragments like "En" in "En-Rimmon"
            if surf[0].isupper() and tok.i + 2 < len(doc) and doc[tok.i + 1].text == "-" and doc[tok.i + 2].text[:1].isupper():
                continue
            # Skip known character / place proper names & abbreviations (Nautilus, Fix, Bonacieux, Mme, Israël, Élisée, Sisera...)
            if surf[0].isupper() and s_low in FR_PROPER_SKIP:
                continue
            # Skip demonstrative clitic "-ci" and lowercase/title "daroga" (Persian title, never verb daroger)
            if s_low == "ci":
                continue
            if s_low == "daroga":
                spans.append([start, end, "daroga", "n", 1])
                continue

            prev_low = doc[tok.i - 1].text.lower() if tok.i > 0 else ""

            # Targeted spaCy homograph/spelling rescues
            # Skip French conjunction "or" ("now, however") when not preceded by a gold determiner/preposition
            if s_low == "or" and prev_low not in ("d'", "d’", "l'", "l’", "en", "un", "du", "de", "mon", "ton", "son", "notre", "votre", "leur", "cet", "ce", "pur", "bel"):
                continue
            if s_low in ("enfantin", "enfantine", "enfantins", "enfantines"):
                spans.append([start, end, "enfantin", "a", 1] if s_low == "enfantin" else [start, end, "enfantin", "a"])
                continue
            if s_low == "convient" and prev_low not in ("ils", "elles"):
                spans.append([start, end, "convenir", "v"])
                continue
            if s_low in ("stupéfait", "stupéfaite", "stupéfaits", "stupéfaites"):
                is_base = s_low == "stupéfait"
                spans.append([start, end, "stupéfait", "a", 1] if is_base else [start, end, "stupéfait", "a"])
                continue
            if s_low == "grâces":
                spans.append([start, end, "grâce", "n"])
                continue
            if s_low == "mêmes" and pos in ("VERB", "NOUN", "ADJ", "PRON", "DET"):
                spans.append([start, end, "même", "r"])
                continue
            if s_low in ("œil", "oeil", "yeux"):
                is_base = s_low in ("œil", "oeil")
                spans.append([start, end, "œil", "n", 1] if is_base else [start, end, "œil", "n"])
                continue
            oe_norm = {
                "oeuvre": ("œuvre", True), "oeuvres": ("œuvre", False),
                "soeur": ("sœur", True), "soeurs": ("sœur", False),
                "voeu": ("vœu", True), "voeux": ("vœu", False),
                "boeuf": ("bœuf", True), "boeufs": ("bœuf", False),
                "noeud": ("nœud", True), "noeuds": ("nœud", False),
                "moeurs": ("mœurs", True),
                "manoeuvre": ("manœuvre", True), "manoeuvres": ("manœuvre", False),
            }.get(s_low)
            if oe_norm is not None and pos in ("NOUN", "PROPN", "VERB", "ADJ", "X"):
                spans.append([start, end, oe_norm[0], "n", 1] if oe_norm[1] else [start, end, oe_norm[0], "n"])
                continue
            if s_low == "tiens":
                if prev_low in ("les", "des", "aux", "tous"):
                    spans.append([start, end, "tien", "r"])
                else:
                    spans.append([start, end, "tenir", "v"])
                continue

            # Rescue pronouns/determiners mis-tagged as VERB/NOUN (e.g. toi -> taisir, quelle -> quell)
            if s_low in ("toi", "moi", "lui", "eux") and pos in ("VERB", "NOUN"):
                spans.append([start, end, PRONOUN_LEMMAS[s_low], "r"])
                continue
            if s_low in ("quel", "quelle", "quels", "quelles"):
                is_base = s_low == "quel"
                spans.append([start, end, "quel", "r", 1] if is_base else [start, end, "quel", "r"])
                continue

            # Rescue imperative / finite verbs mis-tagged as NOUN (mets-toi -> mettre, dis -> dire, fais/faites -> faire, Renforce -> renforcer)
            if pos == "NOUN":
                nxt_text = doc[tok.i + 1].text if tok.i + 1 < len(doc) else ""
                if s_low == "mets" and nxt_text.startswith("-"):
                    spans.append([start, end, "mettre", "v"])
                    continue
                if s_low in ("dis", "fais"):
                    spans.append([start, end, "dire" if s_low == "dis" else "faire", "v"])
                    continue
                if s_low == "faites" and prev_low not in ("les", "des", "ces", "aux", "leurs", "nos", "vos"):
                    spans.append([start, end, "faire", "v"])
                    continue
                if s_low in um_form_to_lemmas and s_low not in singular_nouns and raw_lem not in singular_nouns:
                    cands = um_form_to_lemmas[s_low]
                    lem_v = max(cands, key=lambda l: (freq_map.get(l, 0), -len(l)))
                    spans.append([start, end, lem_v, "v"])
                    continue

            # 1. Verbs & Participles
            if pos in ("VERB", "AUX"):
                if s_low in FR_NON_VERBS:
                    continue
                vf = tok.morph.get("VerbForm")
                is_part = "Part" in vf
                is_inf = "Inf" in vf
                if s_low in ALWAYS_FINITE_FORMS or (is_part and s_low.endswith(("a", "ai", "as", "âmes", "âtes", "èrent"))):
                    is_part = False
                elif is_part and s_low in AMBIGUOUS_PART_FINITE and not _has_preceding_auxiliary(doc, tok.i):
                    is_part = False
                lem = resolve_french_verb_lemma(
                    s_low, raw_lem, is_part, valid_verbs, um_form_to_lemmas, um_pp_to_lemmas, freq_map
                )
                if not lem:
                    continue
                kind = "p" if is_part else "v"
                is_base = (kind == "v") and (is_inf or lem == s_low)
                spans.append([start, end, lem, kind, 1] if is_base else [start, end, lem, kind])

            # 2. Articles (le/la/les -> le; un/une/des -> un)
            elif pos == "DET" and s_low in ARTICLE_LEMMAS:
                lem = ARTICLE_LEMMAS[s_low]
                is_base = lem == s_low
                spans.append([start, end, lem, "d", 1] if is_base else [start, end, lem, "d"])

            # 3. Pronouns & possessive/demonstrative determiners
            elif pos in ("PRON", "DET") and s_low in PRONOUN_LEMMAS:
                lem = PRONOUN_LEMMAS[s_low]
                is_base = lem == s_low
                spans.append([start, end, lem, "r", 1] if is_base else [start, end, lem, "r"])

            # 4. Adjectives
            elif pos == "ADJ":
                if len(s_low) < 2:
                    continue
                lem = adj_to_masc.get(s_low) or adj_to_masc.get(raw_lem) or raw_lem
                if not FR_WORD_RE.match(lem) or len(lem) < 2:
                    continue
                is_base = lem == s_low
                spans.append([start, end, lem, "a", 1] if is_base else [start, end, lem, "a"])

            # 5. Nouns (non-proper)
            elif pos == "NOUN":
                if len(s_low) < 2 or s_low == "en":
                    continue
                if s_low in ("coeur", "coeurs"):
                    lem = "cœur"
                else:
                    lem = noun_to_sg.get(s_low) or raw_lem
                if not FR_WORD_RE.match(lem) or len(lem) < 2:
                    continue
                is_base = lem == s_low or (lem == "cœur" and s_low == "coeur")
                spans.append([start, end, lem, "n", 1] if is_base else [start, end, lem, "n"])

        all_spans.append(spans)
    return all_spans


# ─── Local GPU French -> English Translator (Helsinki-NLP/opus-mt-fr-en) ─────

_MARIAN = None


def get_marian_fr_en():
    global _MARIAN
    if _MARIAN is not None:
        return _MARIAN
    import torch
    from transformers import MarianMTModel, MarianTokenizer

    model_name = "Helsinki-NLP/opus-mt-fr-en"
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = MarianTokenizer.from_pretrained(model_name)
    mod = MarianMTModel.from_pretrained(model_name)
    if device == "cuda":
        mod = mod.half().to(device)
    else:
        mod = mod.to(device)
    mod.eval()
    _MARIAN = (tok, mod, device)
    return _MARIAN


def translate_fr_list(texts: List[str], batch_size: int = 96) -> List[str]:
    """Translate a list of French sentences into natural English on GPU, length-sorted for speed."""
    if not texts:
        return []
    import torch

    tok, mod, device = get_marian_fr_en()
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    results = [""] * len(texts)
    t0 = time.time()
    done = 0

    for i in range(0, len(order), batch_size):
        idxs = order[i : i + batch_size]
        batch_texts = [texts[j] for j in idxs]
        with torch.no_grad():
            inp = tok(batch_texts, return_tensors="pt", padding=True, truncation=True, max_length=256).to(device)
            out = mod.generate(**inp, max_new_tokens=220, num_beams=2, no_repeat_ngram_size=3, repetition_penalty=1.35)
            dec = tok.batch_decode(out, skip_special_tokens=True)
        for j, tr in zip(idxs, dec):
            results[j] = tr.strip()
        done += len(idxs)
        if done % 1500 < batch_size or done == len(order):
            dt = max(0.1, time.time() - t0)
            print(f"    [mt] {done:,}/{len(order):,} ({done / dt:.0f} sent/s)", flush=True)

    return results


# ─── Book Parsers (.txt Gutenberg & .epub Wikisource) ────────────────────────

FR_ABBREV_RE = re.compile(
    r"\b(?:M|Mr|Mme|Mmes|Mlle|Mlles|MM|Dr|Prof|St|Ste|Mgr|Cie|cf|etc|p|pp|vol|ch|chap|fig|no|n°|art|ex|av|ap|J\.-C|[A-Z])\.$"
)

FR_CHAPTER_RE = re.compile(
    r"^(?:(?:CHAPITRE|Chapitre|PARTIE|Partie|PREMIÈRE PARTIE|DEUXIÈME PARTIE|TROISIÈME PARTIE|"
    r"PROLOGUE|Prologue|ÉPILOGUE|Épilogue|LETTRE|Lettre)\b.*|"
    r"[IVXLCDM]{1,6}\.?(?:\s+[—–-]\s*.{2,70})?)$"
)

LUPIN_STORY_TITLES: Set[str] = {
    "L'ARRESTATION D'ARSÈNE LUPIN",
    "ARSÈNE LUPIN EN PRISON",
    "L'ÉVASION D'ARSÈNE LUPIN",
    "LE MYSTÉRIEUX VOYAGEUR",
    "LE COLLIER DE LA REINE",
    "LE SEPT DE COEUR",
    "LE COFFRE-FORT DE MADAME IMBERT",
    "LA PERLE NOIRE",
    "HERLOCK SHOLMÈS ARRIVE TROP TARD",
}

METADATA_BLACKLIST_RE = re.compile(
    r"(?:project gutenberg|projet gutenberg|transcriber|note du transcripteur|note de l'éditeur|"
    r"ce livre électronique|cette version électronique|liste des modifications|"
    r"imprimerie de|libraire|rue jacob|rue de l'éperon|traduit de l'anglais|"
    r"ouvrage illustré|tous droits de traduction|bibliothèque nationale|gallica\.bnf|"
    r"produced by|ebooksgratuits|wikisource|exporté de|\[illustration)",
    re.I,
)

STOP_TAIL_RE = re.compile(
    r"^(?:FIN\.?|FIN DE [A-ZÀ-Ÿ\s']+\.?|Liste des modifications\s*:?|Corrections\.?|"
    r"End of (?:the )?Project Gutenberg.*)$",
    re.I,
)


def _is_prose_paragraph(p: str) -> bool:
    """True if paragraph is natural French lowercase narrative/dialogue prose (not heading/TOC/caps)."""
    if len(p) < 35 or METADATA_BLACKLIST_RE.search(p):
        return False
    if re.match(r"^(?:CHAPITRE|Chapitre|TABLE|PARTIE|PREMIÈRE|DEUXIÈME|TROISIÈME)\b", p):
        return False
    alphas = sum(c.isalpha() for c in p)
    if alphas < 20:
        return False
    uppers = sum(c.isupper() for c in p)
    return (uppers / alphas) < 0.35


def _clean_book_sentence(s: str) -> str:
    """Strip Gutenberg italic underscores & footnote brackets from a French book sentence."""
    s = re.sub(r"_([^_]{1,80})_", r"\1", s)
    s = re.sub(r"\[\d+\]", "", s)
    return normalize_french_text(s)


def _is_valid_quiz_sentence(s: str) -> bool:
    if not (22 <= len(s) <= 340) or len(s.split()) < 4:
        return False
    if METADATA_BLACKLIST_RE.search(s):
        return False
    if re.match(r"^\[\d+\]|^\d+\.\s", s):
        return False
    alphas = sum(c.isalpha() for c in s)
    if alphas < 15:
        return False
    uppers = sum(c.isupper() for c in s)
    if uppers / alphas > 0.45:
        return False
    return True


class EpubBlockParser(HTMLParser):
    BLOCK_TAGS = {"h1", "h2", "h3", "h4", "p", "div", "li", "blockquote"}
    SKIP_TAGS = {"script", "style", "head", "title", "nav"}

    def __init__(self) -> None:
        super().__init__()
        self.blocks: List[Tuple[str, bool, str]] = []
        self._skip_depth = 0
        self._cur_tag: Optional[str] = None
        self._cur_head_cls = False
        self._buf: List[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t == "br":
            self._buf.append(" ")
        elif t in self.BLOCK_TAGS:
            self._flush()
            self._cur_tag = t
            cls = dict(attrs).get("class", "").lower()
            self._cur_head_cls = any(k in cls for k in ("chapter", "chapitre", "title", "titre", "heading"))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t in self.BLOCK_TAGS:
            self._flush()
            self._cur_tag = None
            self._cur_head_cls = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._buf.append(data)

    def _flush(self) -> None:
        text = normalize_french_text(html.unescape("".join(self._buf)))
        self._buf.clear()
        if text and self._cur_tag:
            self.blocks.append((self._cur_tag, self._cur_head_cls, text))


def split_french_sentences(paragraph: str) -> List[str]:
    text = normalize_french_text(paragraph)
    if not text:
        return []
    out: List[str] = []
    start = 0
    for m in re.finditer(r"([.!?…]+[\u00bb\"'\)\]]*)\s+(?=[A-ZÀÂÆÇÉÈÊËÎÏÔŒÙÛÜŸ«\"'—–-])", text):
        cand = text[start : m.end(1)].strip()
        if FR_ABBREV_RE.search(cand):
            continue
        if len(cand) >= 18:
            out.append(cand)
            start = m.end()
    tail = text[start:].strip()
    if tail:
        if out and len(tail) < 18:
            out[-1] = out[-1] + " " + tail
        else:
            out.append(tail)
    return out


def strip_gutenberg_wrapper(raw: str) -> str:
    raw = raw.replace("\r\r\n", "\n").replace("\r\n", "\n").replace("\r", "\n")
    m_start = re.search(r"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG[^\n]*\*\*\*", raw, re.I)
    if m_start:
        raw = raw[m_start.end() :]
    m_end = re.search(r"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG[^\n]*\*\*\*", raw, re.I)
    if m_end:
        raw = raw[: m_end.start()]
    return raw.strip()


def _is_chapter_heading(p: str) -> bool:
    if p in LUPIN_STORY_TITLES:
        return True
    if len(p) > 105 or p.endswith(("?", "!")):
        return False
    return bool(FR_CHAPTER_RE.match(p))


def extract_chapters_txt(path: Path) -> List[Tuple[str, List[str]]]:
    raw = strip_gutenberg_wrapper(path.read_bytes().decode("utf-8", errors="replace"))
    paragraphs = [normalize_french_text(p) for p in re.split(r"\n\s*\n+", raw)]
    paragraphs = [p for p in paragraphs if p]

    # Locate the first real story chapter heading (a heading followed within 4 paragraphs by prose).
    # This cleanly skips all Gutenberg front matter, title pages, publisher imprints, and TOCs!
    start_idx = 0
    for i, p in enumerate(paragraphs):
        if _is_chapter_heading(p):
            if any(_is_prose_paragraph(paragraphs[j]) for j in range(i + 1, min(len(paragraphs), i + 5))):
                start_idx = i
                break

    chapters: List[Tuple[str, List[str]]] = []
    cur_title = "Chapitre I"
    cur_sents: List[str] = []
    n_paras = len(paragraphs)

    for i in range(start_idx, n_paras):
        p = paragraphs[i]
        p_low = p.lower()
        # Stop at explicit end-of-book / errata / back-matter TOC markers (only in final 20% of book)
        if i > n_paras * 0.80 and (
            STOP_TAIL_RE.match(p)
            or p_low in ("table des matières", "table", "table.")
        ):
            break
        if METADATA_BLACKLIST_RE.search(p):
            continue
        if p.startswith("[") and p.endswith("]") and len(p) < 120:
            continue
        if re.match(r"^\[\d+\]\s", p):
            continue

        if _is_chapter_heading(p):
            # Ignore part dividers like "PREMIÈRE PARTIE" if the very next paragraph is chapter "I"
            if i + 1 < n_paras and _is_chapter_heading(paragraphs[i + 1]):
                continue
            if len(cur_sents) >= 4:
                chapters.append((cur_title, cur_sents))
                cur_sents = []
            cur_title = p[:80]
            continue

        # Skip short ALL-CAPS chapter subtitle lines right after a chapter heading
        alphas = sum(c.isalpha() for c in p)
        if len(p) < 110 and alphas > 0 and (sum(c.isupper() for c in p) / alphas) > 0.65:
            continue

        cleaned_p = _clean_book_sentence(p)
        for sent in split_french_sentences(cleaned_p):
            if _is_valid_quiz_sentence(sent):
                cur_sents.append(sent)

    if len(cur_sents) >= 4:
        chapters.append((cur_title, cur_sents))

    if len(chapters) <= 1 and chapters:
        all_s = chapters[0][1]
        chapters = [
            (f"Partie {i // 150 + 1}", all_s[i : i + 150])
            for i in range(0, len(all_s), 150)
            if len(all_s[i : i + 150]) >= 8
        ]
    return chapters


def extract_chapters_epub(path: Path) -> List[Tuple[str, List[str]]]:
    chapters: List[Tuple[str, List[str]]] = []
    with zipfile.ZipFile(path, "r") as zf:
        opf_path = next((n for n in zf.namelist() if n.endswith(".opf")), None)
        spine_files: List[str] = []
        if opf_path:
            opf_dir = str(Path(opf_path).parent)
            if opf_dir == ".":
                opf_dir = ""
            root = ET.fromstring(zf.read(opf_path))
            manifest = {
                el.attrib["id"]: el.attrib["href"]
                for el in root.findall(".//{*}manifest/{*}item")
                if "id" in el.attrib and "href" in el.attrib
            }
            for itemref in root.findall(".//{*}spine/{*}itemref"):
                href = manifest.get(itemref.attrib.get("idref", ""))
                if href:
                    full = f"{opf_dir}/{href}".lstrip("/")
                    if full in zf.namelist():
                        spine_files.append(full)
        if not spine_files:
            spine_files = sorted(n for n in zf.namelist() if n.endswith((".xhtml", ".html", ".htm")))

        for idx, sf in enumerate(spine_files):
            low_sf = sf.lower()
            if any(k in low_sf for k in ("cover", "toc", "nav", "title", "about", "colophon", "copyright")):
                continue
            parser = EpubBlockParser()
            parser.feed(zf.read(sf).decode("utf-8", errors="replace"))
            title = ""
            sents: List[str] = []
            for tag, is_h, txt in parser.blocks:
                if (tag in ("h1", "h2", "h3") or is_h) and not title and len(txt) <= 90:
                    title = txt
                    continue
                if txt.startswith("↑") or txt.lower().startswith(("wikisource", "exporté de", "ce livre", "table des matières")):
                    continue
                for s in split_french_sentences(_clean_book_sentence(txt)):
                    if _is_valid_quiz_sentence(s):
                        sents.append(s)
            if title.lower().strip() in ("table des matières", "sommaire", "couverture"):
                continue
            if len(sents) >= 8:
                chapters.append((title or f"Chapitre {len(chapters) + 1}", sents))
    return chapters


def write_corpus_glossary(out_dir: Path, lemmas: Set[str]) -> None:
    _, _, _, _, _, _, _, _, gloss_map = get_fr_resources()
    gl: Dict[str, str] = {}
    for lem in sorted(lemmas):
        if lem in gloss_map:
            gl[lem] = gloss_map[lem]
        for k in ("v", "n", "a", "r", "d"):
            pk = f"{lem}|{k}"
            if pk in gloss_map and gloss_map[pk] != gl.get(lem):
                gl[pk] = gloss_map[pk]
    (out_dir / "glossary.json").write_text(
        json.dumps(gl, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


def enrich_corpus_with_cues(corpus_id: str) -> None:
    """Attach French grammar cues right after writing a corpus."""
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from enrich_grammar_cues import enrich_corpus
        enrich_corpus(corpus_id)
    except Exception as e:
        print(f"  [warn] cue enrichment skipped for {corpus_id}: {e}", flush=True)


# ─── 1. Build French Bible (Louis Segond 1910) ──────────────────────────────

def build_french_bible() -> None:
    t0 = time.time()
    out_dir = DATA_DIR / "fr-bible-lsg1910"
    chunks_dir = out_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    for p in chunks_dir.glob("*.json"):
        p.unlink()

    print("Building French Bible (Louis Segond 1910)...", flush=True)
    ls = json.loads(LS1910_PATH.read_text(encoding="utf-8"))
    bsb = json.loads(BSB_PATH.read_text(encoding="utf-8"))
    assert len(ls["books"]) == 66 and len(bsb["books"]) == 66

    # Build BSB lookup by (book_idx, chapter_num) -> dict[verse_num, text]
    bsb_ch_map: Dict[Tuple[int, int], Dict[int, str]] = {}
    for bi, b in enumerate(bsb["books"]):
        for ch in b["chapters"]:
            bsb_ch_map[(bi, int(ch["chapter"]))] = {
                int(v["verse"]): " ".join(v["text"].strip().split())
                for v in ch["verses"]
            }

    # Collect all LS1910 verses; use BSB when chapter verse counts align 1-to-1, else translate via GPU MarianMT!
    cache_path = RAW_DIR / "translations_fr-bible-lsg1910.json"
    tr_cache: Dict[str, str] = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    flat_items: List[Tuple[int, int, int, str, str, Optional[str]]] = []
    need_mt: List[Tuple[str, str]] = []

    for bi, b in enumerate(ls["books"]):
        book_id = BOOKS_META[bi][0]
        for ch in b["chapters"]:
            ci = int(ch["chapter"])
            ls_verses = ch["verses"]
            bsb_vs = bsb_ch_map.get((bi, ci), {})
            aligned = len(ls_verses) == len(bsb_vs) and all(int(v["verse"]) in bsb_vs for v in ls_verses)
            for v in ls_verses:
                vi = int(v["verse"])
                fr_txt = normalize_french_text(v["text"])
                if not fr_txt:
                    continue
                key = f"{book_id}:{ci}:{vi}"
                if aligned:
                    en_txt = bsb_vs[vi]
                elif key in tr_cache:
                    en_txt = tr_cache[key]
                else:
                    en_txt = None
                    need_mt.append((key, fr_txt))
                flat_items.append((bi, ci, vi, key, fr_txt, en_txt))

    if need_mt:
        print(f"  Translating {len(need_mt):,} verse-offset French Bible verses on GPU...", flush=True)
        mt_out = translate_fr_list([txt for _, txt in need_mt])
        for (key, _), en in zip(need_mt, mt_out):
            tr_cache[key] = en
        cache_path.write_text(json.dumps(tr_cache, ensure_ascii=False), encoding="utf-8")

    print(f"  Tagging {len(flat_items):,} French Bible verses with fr_core_news_lg...", flush=True)
    all_spans = tag_french_sentences([x[4] for x in flat_items])

    by_book: List[List[dict]] = [[] for _ in range(66)]
    all_lemmas: Set[str] = set()
    total_verses = 0
    quiz_verses = 0
    total_verbs = 0

    for (bi, ci, vi, key, fr_txt, en_opt), spans in zip(flat_items, all_spans):
        en_txt = en_opt if en_opt is not None else tr_cache.get(key, "")
        if not en_txt:
            continue
        total_verses += 1
        if spans:
            quiz_verses += 1
            for sp in spans:
                all_lemmas.add(sp[2])
                if sp[3] == "v":
                    total_verbs += 1
        by_book[bi].append({"c": ci, "v": vi, "o": fr_txt, "t": en_txt, "m": spans})

    books_manifest = []
    for bi, (bid, native_name, en_name) in enumerate(BOOKS_META):
        chunk_file = f"chunks/{bi + 1:02d}_{bid}.json"
        (out_dir / chunk_file).write_text(
            json.dumps(by_book[bi], ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        books_manifest.append({
            "index": bi,
            "id": bid,
            "nativeName": native_name,
            "enName": en_name,
            "chunkFile": chunk_file,
            "verseCount": len(by_book[bi]),
        })

    manifest = {
        "id": "fr-bible-lsg1910",
        "language": "fr",
        "title": "La Bible (Louis Segond 1910)",
        "subtitle": "Louis Segond 1910 · Berean Standard Bible",
        "translationSource": "BSB / LSG1910 → EN",
        "unit": "verse",
        "totalVerses": total_verses,
        "quizVerses": quiz_verses,
        "totalVerbs": total_verbs,
        "books": books_manifest,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    write_corpus_glossary(out_dir, all_lemmas)
    print(f"  [OK] fr-bible-lsg1910: {quiz_verses:,} quiz verses, {total_verbs:,} verbs ({time.time() - t0:.1f}s)", flush=True)


# ─── 2. Build Classic Public-Domain French Books ─────────────────────────────

FR_BOOKS_SPECS = [
    ("fr-verne-20k", "Vingt mille lieues sous les mers", "Twenty Thousand Leagues Under the Seas", "Jules Verne", "VERNE", "fr_verne_20k.txt"),
    ("fr-verne-80days", "Le Tour du monde en quatre-vingts jours", "Around the World in Eighty Days", "Jules Verne", "80 DAYS", "fr_verne_80days.txt"),
    ("fr-verne-center", "Voyage au centre de la Terre", "Journey to the Center of the Earth", "Jules Verne", "CENTER", "fr_verne_center.txt"),
    ("fr-dumas-musketeers", "Les Trois Mousquetaires", "The Three Musketeers", "Alexandre Dumas", "DUMAS", "fr_dumas_musketeers.txt"),
    ("fr-flaubert-bovary", "Madame Bovary", "Madame Bovary", "Gustave Flaubert", "FLAUBERT", "fr_flaubert_bovary.txt"),
    ("fr-leblanc-lupin", "Arsène Lupin, gentleman-cambrioleur", "Arsène Lupin, Gentleman-Burglar", "Maurice Leblanc", "LUPIN", "fr_leblanc_lupin.txt"),
    ("fr-leroux-phantom", "Le Fantôme de l'Opéra", "The Phantom of the Opera", "Gaston Leroux", "OPÉRA", "fr_leroux_phantom.epub"),
    ("fr-voltaire-candide", "Candide, ou l'optimisme", "Candide", "Voltaire", "CANDIDE", "fr_voltaire_candide.txt"),
    ("fr-carroll-alice", "Aventures d'Alice au pays des merveilles", "Alice's Adventures in Wonderland", "Lewis Carroll", "ALICE", "fr_carroll_alice.txt"),
]


def build_french_book(
    corpus_id: str,
    title: str,
    en_title: str,
    author: str,
    short_label: str,
    filename: str,
    max_sentences: Optional[int] = None,
) -> None:
    t0 = time.time()
    src_path = RAW_DIR / "books" / filename
    if not src_path.exists():
        print(f"  [SKIP] missing {src_path}", flush=True)
        return

    print(f"Building [{corpus_id}] ({title})...", flush=True)
    chapters = extract_chapters_epub(src_path) if filename.endswith(".epub") else extract_chapters_txt(src_path)

    total_raw = sum(len(s) for _, s in chapters)
    flat: List[Tuple[int, int, str, str]] = []
    for ci, (ch_title, sents) in enumerate(chapters, start=1):
        for si, s in enumerate(sents, start=1):
            flat.append((ci, si, f"ch{ci}:{si}", s))
    if max_sentences and len(flat) > max_sentences:
        flat = flat[:max_sentences]

    print(f"  Extracted {len(chapters)} chapters, {len(flat):,} sentences (from {total_raw:,} total)", flush=True)

    # Translate via GPU MarianMT with incremental cache
    cache_path = RAW_DIR / f"translations_{corpus_id}.json"
    tr_cache: Dict[str, str] = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    need_mt = [(key, txt) for _, _, key, txt in flat if key not in tr_cache]
    if need_mt:
        mt_out = translate_fr_list([txt for _, txt in need_mt])
        for (key, _), en in zip(need_mt, mt_out):
            tr_cache[key] = en
        cache_path.write_text(json.dumps(tr_cache, ensure_ascii=False), encoding="utf-8")

    # Tag French sentences with spaCy + UniMorph + Kaikki
    all_spans = tag_french_sentences([x[3] for x in flat])

    out_dir = DATA_DIR / corpus_id
    chunks_dir = out_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    for p in chunks_dir.glob("*.json"):
        p.unlink()

    by_ch: Dict[int, List[dict]] = {}
    all_lemmas: Set[str] = set()
    total_verses = 0
    quiz_verses = 0
    total_verbs = 0

    for (ci, si, key, fr_txt), spans in zip(flat, all_spans):
        en_txt = tr_cache.get(key, "")
        if not en_txt:
            continue
        total_verses += 1
        if spans:
            quiz_verses += 1
            for sp in spans:
                all_lemmas.add(sp[2])
                if sp[3] == "v":
                    total_verbs += 1
        by_ch.setdefault(ci, []).append({"c": ci, "v": si, "o": fr_txt, "t": en_txt, "m": spans})

    books_manifest = []
    for idx, (ci, entries) in enumerate(sorted(by_ch.items())):
        ch_title = chapters[ci - 1][0] if ci - 1 < len(chapters) else f"Chapitre {ci}"
        bid = f"ch{ci}"
        chunk_file = f"chunks/{idx + 1:02d}_{bid}.json"
        (out_dir / chunk_file).write_text(
            json.dumps(entries, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        books_manifest.append({
            "index": idx,
            "id": bid,
            "nativeName": f"{title} · {ch_title}",
            "enName": en_title,
            "chunkFile": chunk_file,
            "verseCount": len(entries),
        })

    manifest = {
        "id": corpus_id,
        "language": "fr",
        "title": title,
        "subtitle": f"{author} · {en_title}",
        "translationSource": f"{short_label} → EN",
        "unit": "sentence",
        "totalVerses": total_verses,
        "quizVerses": quiz_verses,
        "totalVerbs": total_verbs,
        "books": books_manifest,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    write_corpus_glossary(out_dir, all_lemmas)
    print(f"  [OK] {corpus_id}: {quiz_verses:,} quiz sentences, {total_verbs:,} verbs ({time.time() - t0:.1f}s)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", help="Optional corpus IDs to build (default: bible + all 9 books)")
    args = parser.parse_args()

    wanted = set(args.only) if args.only else None
    if wanted is None or "fr-bible-lsg1910" in wanted:
        build_french_bible()
    for spec in FR_BOOKS_SPECS:
        if wanted is None or spec[0] in wanted:
            build_french_book(*spec)


if __name__ == "__main__":
    main()
