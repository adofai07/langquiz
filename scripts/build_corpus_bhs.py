"""
Build Croatian (hr) and Bosnian (bs) inflected word-form quiz corpora for VERBA:
  Croatian (10):
    - hr-bible-cro            (Biblija — 66 books)
    - hr-brlic-hlapic         (Čudnovate zgode šegrta Hlapića, Ivana Brlić-Mažuranić)
    - hr-brlic-price          (Priče iz davnine, Ivana Brlić-Mažuranić)
    - hr-senoa-zlato          (Zlatarevo zlato, August Šenoa)
    - hr-senoa-buna           (Seljačka buna, August Šenoa)
    - hr-senoa-lovro          (Prijan Lovro, August Šenoa)
    - hr-kovacic-registratura (U registraturi, Ante Kovačić)
    - hr-novak-stipancici     (Posljednji Stipančići, Vjenceslav Novak)
    - hr-kozarac-tena         (Tena & Mrtvi kapitali, Josip Kozarac)
    - hr-simunovic-alkar      (Alkar, Dinko Šimunović)
  Bosnian (7):
    - bs-bible-dk1867         (Biblija — Daničić–Karadžić, ijekavski, 66 books)
    - bs-osmanaziz-beznade    (Bez nade, Osman-Aziz)
    - bs-corovic-mostar       (Đul-begova Zejna i priče iz Mostara, Svetozar Ćorović)
    - bs-corovic-pripovijetke (Hercegovačke pripovijetke, Svetozar Ćorović)
    - bs-corovic-mahmutbeg    (Mahmut-beg i priče iz mahale, Svetozar Ćorović)
    - bs-kocic-planine        (S planine i ispod planine, Petar Kočić)
    - bs-kocic-jazavac        (Jazavac pred sudom i Simeun Đak, Petar Kočić)

Extracts all 6 Bosnian/Croatian word-form categories via spaCy (`hr_core_news_lg`)
cross-verified against UniMorph (`raw_data/unimorph/hbs.tsv`) & Kaikki (`bhs_kaikki_infl.json`):
  - 'v': finite verbs, auxiliaries, active l-participles, short future infinitives, infinitives (isBase=1)
  - 'p': passive past participles (glagolski pridjev trpni)
  - 't': verbal adverbs / transgressives (glagolski prilog sadašnji -ći & prošli -vši)
  - 'n': nouns (oblique/plural inflected; Nom. sg. isBase=1)
  - 'a': adjectives (declined/comparative inflected; Nom. m.sg. isBase=1)
  - 'r': pronouns & pronominal determiners

Translates book sentences (and any verse-offset Bible verses) locally on GPU using
Helsinki-NLP/opus-mt-tc-big-zls-en (fp16), caching in raw_data/translations_*.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

# Prevent broken optional torchao import from blocking transformers MarianMT
sys.modules["torchao"] = None

import spacy

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "raw_data"
DATA_DIR = ROOT / "public" / "data"
BSB_PATH = RAW_DIR / "en_bsb.json"

BHS_WORD_RE = re.compile(r"^[A-Za-zČčĆćĐđŠšŽž]+$")

# Exact lossless Cyrillic -> Gaj's Latin bijection (for bs-bible-dk1867)
CYR_TO_LAT_SINGLE = {
    "А": "A", "Б": "B", "В": "V", "Г": "G", "Д": "D", "Ђ": "Đ", "Е": "E",
    "Ж": "Ž", "З": "Z", "И": "I", "Ј": "J", "К": "K", "Л": "L", "М": "M",
    "Н": "N", "О": "O", "П": "P", "Р": "R", "С": "S", "Т": "T", "Ћ": "Ć",
    "У": "U", "Ф": "F", "Х": "H", "Ц": "C", "Ч": "Č", "Ш": "Š",
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ђ": "đ", "е": "e",
    "ж": "ž", "з": "z", "и": "i", "ј": "j", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "ћ": "ć",
    "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "č", "ш": "š",
}
CYR_DIGRAPHS = {
    "Љ": ("Lj", "LJ"), "Њ": ("Nj", "NJ"), "Џ": ("Dž", "DŽ"),
    "љ": ("lj", "lj"), "њ": ("nj", "nj"), "џ": ("dž", "dž"),
}


def cyr_to_lat(text: str) -> str:
    out: List[str] = []
    n = len(text)
    for i, ch in enumerate(text):
        if ch in CYR_DIGRAPHS:
            title_f, upper_f = CYR_DIGRAPHS[ch]
            if ch.isupper():
                nxt = text[i + 1] if i + 1 < n else ""
                prv = text[i - 1] if i > 0 else ""
                use_upper = (nxt.isalpha() and nxt.isupper()) or (not nxt.isalpha() and prv.isalpha() and prv.isupper())
                out.append(upper_f if use_upper else title_f)
            else:
                out.append(title_f)
        else:
            out.append(CYR_TO_LAT_SINGLE.get(ch, ch))
    return "".join(out)


def strip_pitch(s: str) -> str:
    out: List[str] = []
    for ch in s:
        if ch in "čćđšžČĆĐŠŽ":
            out.append(ch)
        else:
            nfd = unicodedata.normalize("NFD", ch)
            out.append("".join(c for c in nfd if unicodedata.category(c) != "Mn"))
    return "".join(out)


def normalize_bhs_text(text: str) -> str:
    s = text.replace("\u202f", " ").replace("\u00a0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


# Core irregular verbs that spaCy hr_core_news_lg mis-lemmatizes or splits
HIGH_FREQ_VERBS: Dict[str, str] = {
    # biti
    "sam": "biti", "je": "biti", "smo": "biti", "ste": "biti", "su": "biti",
    "jesam": "biti", "jesi": "biti", "jest": "biti", "jeste": "biti", "jesmo": "biti", "jesu": "biti",
    "nisam": "biti", "nisi": "biti", "nije": "biti", "nismo": "biti", "niste": "biti", "nisu": "biti",
    "nijesam": "biti", "nijesi": "biti", "nijesmo": "biti", "nijeste": "biti", "nijesu": "biti",
    "biću": "biti", "bićeš": "biti", "biće": "biti", "bićemo": "biti", "bićete": "biti",
    "budem": "biti", "budeš": "biti", "bude": "biti", "budemo": "biti", "budete": "biti", "budu": "biti",
    "bih": "biti", "bi": "biti", "bismo": "biti", "biste": "biti",
    "bio": "biti", "bila": "biti", "bilo": "biti", "bili": "biti", "bile": "biti",
    "bijah": "biti", "bijaše": "biti", "bijasmo": "biti", "bijaste": "biti", "bijahu": "biti",
    "bjeh": "biti", "bje": "biti", "bješe": "biti", "bjesmo": "biti", "bjeste": "biti", "bjehu": "biti",
    "budi": "biti", "budimo": "biti", "budite": "biti", "budući": "biti", "bivši": "biti",
    # htjeti
    "ću": "htjeti", "ćeš": "htjeti", "će": "htjeti", "ćemo": "htjeti", "ćete": "htjeti",
    "hoću": "htjeti", "hoćeš": "htjeti", "hoće": "htjeti", "hoćemo": "htjeti", "hoćete": "htjeti",
    "neću": "htjeti", "nećeš": "htjeti", "neće": "htjeti", "nećemo": "htjeti", "nećete": "htjeti",
    "htio": "htjeti", "htjela": "htjeti", "htjelo": "htjeti", "htjeli": "htjeti", "htjele": "htjeti",
    "htjedoh": "htjeti", "htjede": "htjeti", "htjedosmo": "htjeti", "htjedoste": "htjeti", "htjedoše": "htjeti",
    "šćah": "htjeti", "šćaše": "htjeti", "šćasmo": "htjeti", "šćaste": "htjeti", "šćahu": "htjeti",
    "htijući": "htjeti", "htjevši": "htjeti", "htjet": "htjeti",
    # moći
    "mogu": "moći", "možeš": "moći", "može": "moći", "možemo": "moći", "možete": "moći",
    "mogao": "moći", "mogla": "moći", "moglo": "moći", "mogli": "moći", "mogle": "moći",
    "mogoh": "moći", "može": "moći", "mogosmo": "moći", "mogoste": "moći", "mogoše": "moći",
    "mogah": "moći", "mogaše": "moći", "mogahu": "moći",
    # reći
    "rečem": "reći", "rečeš": "reći", "reče": "reći", "rečemo": "reći", "rečete": "reći", "reku": "reći",
    "rekoh": "reći", "rekosmo": "reći", "rekoste": "reći", "rekoše": "reći",
    "rekao": "reći", "rekla": "reći", "reklo": "reći", "rekli": "reći", "rekle": "reći",
    "reci": "reći", "recimo": "reći", "recite": "reći", "rekavši": "reći",
    # ići & motion compounds
    "idem": "ići", "ideš": "ići", "ide": "ići", "idemo": "ići", "idete": "ići", "idu": "ići",
    "išao": "ići", "išla": "ići", "išlo": "ići", "išli": "ići", "išle": "ići",
    "idi": "ići", "idimo": "ići", "idite": "ići", "idući": "ići", "išavši": "ići",
    "dođem": "doći", "dođeš": "doći", "dođe": "doći", "dođemo": "doći", "dođete": "doći", "dođu": "doći",
    "dođoh": "doći", "dođosmo": "doći", "dođoste": "doći", "dođoše": "doći",
    "došao": "doći", "došla": "doći", "došlo": "doći", "došli": "doći", "došle": "doći",
    "dođi": "doći", "dođimo": "doći", "dođite": "doći", "došavši": "doći",
    "pođem": "poći", "pođeš": "poći", "pođe": "poći", "pođemo": "poći", "pođete": "poći", "pođu": "poći",
    "pođoh": "poći", "pođoše": "poći", "pošao": "poći", "pošla": "poći", "pošli": "poći", "pođi": "poći", "pođite": "poći",
    "odem": "otići", "odeš": "otići", "ode": "otići", "odemo": "otići", "odete": "otići", "odu": "otići",
    "otidoh": "otići", "otide": "otići", "otidoše": "otići", "otišao": "otići", "otišla": "otići", "otišli": "otići", "otišavši": "otići",
    "nađem": "naći", "nađeš": "naći", "nađe": "naći", "nađemo": "naći", "nađete": "naći", "nađu": "naći",
    "nađoh": "naći", "nađoše": "naći", "našao": "naći", "našla": "naći", "našli": "naći", "nađi": "naći",
    "prođem": "proći", "prođeš": "proći", "prođe": "proći", "prođemo": "proći", "prođete": "proći", "prođu": "proći",
    "prođoh": "proći", "prođoše": "proći", "prošao": "proći", "prošla": "proći", "prošli": "proći",
    "uđem": "ući", "uđeš": "ući", "uđe": "ući", "uđemo": "ući", "uđete": "ući", "uđu": "ući",
    "uđoh": "ući", "uđoše": "ući", "ušao": "ući", "ušla": "ući", "ušli": "ući", "uđi": "ući", "uđite": "ući",
    "izađem": "izaći", "izađeš": "izaći", "izađe": "izaći", "izađoše": "izaći", "izašao": "izaći", "izašla": "izaći", "izašli": "izaći", "izađi": "izaći",
    "iziđem": "izići", "iziđeš": "izići", "iziđe": "izići", "iziđoše": "izići", "izišao": "izići", "izišla": "izići", "izišli": "izići",
    "priđem": "prići", "priđeš": "prići", "priđe": "prići", "priđoše": "prići", "prišao": "prići", "prišla": "prići", "prišli": "prići",
    "siđem": "sići", "siđeš": "sići", "siđe": "sići", "siđoše": "sići", "sišao": "sići", "sišla": "sići", "sišli": "sići",
    # jesti, dati, uzeti, znati, vidjeti, imati, nemati
    "jedem": "jesti", "jedeš": "jesti", "jede": "jesti", "jedemo": "jesti", "jedete": "jesti", "jedu": "jesti",
    "jedoh": "jesti", "jedosmo": "jesti", "jedoste": "jesti", "jedoše": "jesti", "jeo": "jesti", "jeli": "jesti", "jele": "jesti", "jedi": "jesti",
    "dam": "dati", "daš": "dati", "damo": "dati", "date": "dati", "daju": "dati",
    "dadoh": "dati", "dade": "dati", "dadosmo": "dati", "dadoste": "dati", "dadoše": "dati",
    "dao": "dati", "dala": "dati", "dalo": "dati", "dali": "dati", "dale": "dati", "daj": "dati", "dajte": "dati",
    "uzmem": "uzeti", "uzmeš": "uzeti", "uzme": "uzeti", "uzmemo": "uzeti", "uzmete": "uzeti", "uzmu": "uzeti",
    "uzeh": "uzeti", "uze": "uzeti", "uzeše": "uzeti", "uzeo": "uzeti", "uzela": "uzeti", "uzeli": "uzeti", "uzmi": "uzeti", "uzmite": "uzeti",
    "vidim": "vidjeti", "vidiš": "vidjeti", "vidi": "vidjeti", "vidimo": "vidjeti", "vidite": "vidjeti", "vide": "vidjeti",
    "vidio": "vidjeti", "vidjela": "vidjeti", "vidjelo": "vidjeti", "vidjeli": "vidjeti", "vidjele": "vidjeti",
    "vidjeh": "vidjeti", "vidje": "vidjeti", "vidješe": "vidjeti", "vidjevši": "vidjeti",
    "vidjeću": "vidjeti", "vidjećeš": "vidjeti", "vidjeće": "vidjeti", "vidjećemo": "vidjeti", "vidjećete": "vidjeti",
    "nemam": "nemati", "nemaš": "nemati", "nema": "nemati", "nemamo": "nemati", "nemate": "nemati", "nemaju": "nemati",
    "smijem": "smjeti", "smiješ": "smjeti", "smije": "smjeti", "smijemo": "smjeti", "smijete": "smjeti", "smiju": "smjeti",
    # čuti (missing from UniMorph hbs.tsv; spaCy hallucinates čušiti/čovati/čujti!)
    "čujem": "čuti", "čuješ": "čuti", "čuje": "čuti", "čujemo": "čuti", "čujete": "čuti", "čuju": "čuti",
    "čuh": "čuti", "ču": "čuti", "čusmo": "čuti", "čuste": "čuti", "čuše": "čuti",
    "čuo": "čuti", "čula": "čuti", "čulo": "čuti", "čuli": "čuti", "čule": "čuti",
    "čuj": "čuti", "čujmo": "čuti", "čujte": "čuti", "čuvši": "čuti",
    "čuću": "čuti", "čućeš": "čuti", "čuće": "čuti", "čućemo": "čuti", "čućete": "čuti",
    # veljeti, stati, pasti, bojati, živjeti, letjeti, ležati, potresti, umrijeti, imati/stajati/govoriti imperf., kazati, viknuti, nasmijati, spasiti
    "velim": "veljeti", "veliš": "veljeti", "veli": "veljeti", "velimo": "veljeti", "velite": "veljeti", "vele": "veljeti",
    "stadoh": "stati", "stade": "stati", "stadosmo": "stati", "stadoste": "stati", "stadoše": "stati",
    "postadoh": "postati", "postade": "postati", "postadosmo": "postati", "postadoste": "postati", "postadoše": "postati",
    "osta": "ostati", "ostadoh": "ostati", "ostade": "ostati", "ostadosmo": "ostati", "ostadoste": "ostati", "ostadoše": "ostati",
    "nasta": "nastati", "nastadoh": "nastati", "nastade": "nastati", "nastadosmo": "nastati", "nastadoste": "nastati", "nastadoše": "nastati",
    "presta": "prestati", "prestadoh": "prestati", "prestade": "prestati", "prestadosmo": "prestati", "prestadoste": "prestati", "prestadoše": "prestati",
    "ustadoh": "ustati", "ustade": "ustati", "ustadosmo": "ustati", "ustadoste": "ustati", "ustadoše": "ustati",
    "nesta": "nestati", "nestadoh": "nestati", "nestade": "nestati", "nestadosmo": "nestati", "nestadoste": "nestati", "nestadoše": "nestati",
    "pristadoh": "pristati", "pristade": "pristati", "pristadosmo": "pristati", "pristadoste": "pristati", "pristadoše": "pristati",
    "padoh": "pasti", "pade": "pasti", "padosmo": "pasti", "padoste": "pasti", "padoše": "pasti",
    "bojim": "bojati", "bojiš": "bojati", "boji": "bojati", "bojimo": "bojati", "bojite": "bojati", "boje": "bojati",
    "bojah": "bojati", "bojaše": "bojati", "bojasmo": "bojati", "bojaste": "bojati", "bojahu": "bojati",
    "boj": "bojati", "bojmo": "bojati", "bojte": "bojati", "bojao": "bojati", "bojala": "bojati", "bojali": "bojati",
    "nastavam": "nastavati", "nastavaš": "nastavati", "nastavaju": "nastavati", "nastavaše": "nastavati", "nastavahu": "nastavati",
    "nastavaću": "nastavati", "nastavaćeš": "nastavati", "nastavaće": "nastavati", "nastavaćemo": "nastavati", "nastavaćete": "nastavati",
    "živio": "živjeti", "živjela": "živjeti", "živjelo": "živjeti", "živjeli": "živjeti", "živjele": "živjeti",
    "letim": "letjeti", "letiš": "letjeti", "leti": "letjeti", "letimo": "letjeti", "letite": "letjeti", "lete": "letjeti",
    "ležim": "ležati", "ležiš": "ležati", "leži": "ležati", "ležimo": "ležati", "ležite": "ležati", "leže": "ležati",
    "ležah": "ležati", "ležaše": "ležati", "ležahu": "ležati",
    "potrese": "potresti", "potresoh": "potresti", "potresoše": "potresti",
    "umrijeh": "umrijeti", "umrije": "umrijeti", "umriješe": "umrijeti", "umro": "umrijeti", "umrla": "umrijeti", "umrli": "umrijeti",
    "imah": "imati", "imaše": "imati", "imasmo": "imati", "imaste": "imati", "imahu": "imati", "imade": "imati",
    "imaću": "imati", "imaćeš": "imati", "imaće": "imati", "imaćemo": "imati", "imaćete": "imati",
    "donesoh": "donijeti", "donese": "donijeti", "donesosmo": "donijeti", "donesoste": "donijeti", "donesoše": "donijeti",
    "odnesoh": "odnijeti", "odnese": "odnijeti", "odnesoše": "odnijeti",
    "prinesoh": "prinijeti", "prinese": "prinijeti", "prinesosmo": "prinijeti", "prinesoste": "prinijeti", "prinesoše": "prinijeti", "prinesi": "prinijeti", "prinesite": "prinijeti",
    "žalim": "žaliti", "žališ": "žaliti", "žali": "žaliti", "žalimo": "žaliti", "žalite": "žaliti", "žale": "žaliti",
    "pohiti": "pohititi", "pohitite": "pohititi", "pohitiše": "pohititi",
    "namjesti": "namjestiti", "namjestiše": "namjestiti",
    "saznah": "saznati", "sazna": "saznati", "saznaše": "saznati",
    "valjalo": "valjati", "valjao": "valjati", "valjala": "valjati",
    "uli": "uliti", "ulih": "uliti", "uliše": "uliti",
    "umaljujem": "umaljivati", "umaljuješ": "umaljivati", "umaljuje": "umaljivati",
    "stajah": "stajati", "stajaše": "stajati", "stajasmo": "stajati", "stajaste": "stajati", "stajahu": "stajati",
    "govorah": "govoriti", "govoraše": "govoriti", "govorasmo": "govoriti", "govoraste": "govoriti", "govorahu": "govoriti",
    "govorih": "govoriti", "govoriše": "govoriti",
    "kazah": "kazati", "kaza": "kazati", "kazaše": "kazati",
    "viknuh": "viknuti", "viknu": "viknuti", "viknuše": "viknuti",
    "nasmijah": "nasmijati", "nasmija": "nasmijati", "nasmijaše": "nasmijati",
    "daću": "dati", "daćeš": "dati", "daće": "dati", "daćemo": "dati", "daćete": "dati",
    "uzeću": "uzeti", "uzećeš": "uzeti", "uzeće": "uzeti", "uzećemo": "uzeti", "uzećete": "uzeti",
    "spašću": "spasiti", "spašćeš": "spasiti", "spašće": "spasiti", "spaćemo": "spasiti", "spašćemo": "spasiti", "spašćete": "spasiti",
    # Round 2 verified high-frequency/literary verbs mis-lemmatized by spaCy
    "klonuh": "klonuti", "klonu": "klonuti", "klonuše": "klonuti", "klonuo": "klonuti", "klonula": "klonuti", "klonuli": "klonuti", "klonule": "klonuti",
    "klonem": "klonuti", "kloneš": "klonuti", "klone": "klonuti", "klonemo": "klonuti", "klonete": "klonuti",
    "ogorčujem": "ogorčivati", "ogorčuješ": "ogorčivati", "ogorčuje": "ogorčivati", "ogorčujemo": "ogorčivati", "ogorčujete": "ogorčivati", "ogorčuju": "ogorčivati",
    "ogorčuj": "ogorčivati", "ogorčujte": "ogorčivati",
    "daždi": "dažditi", "daždio": "dažditi", "daždilo": "dažditi", "dažde": "dažditi", "daždit": "dažditi", "daždiće": "dažditi",
    "plačem": "plakati", "plačeš": "plakati", "plače": "plakati", "plačemo": "plakati", "plačete": "plakati", "plaču": "plakati",
    "plači": "plakati", "plačite": "plakati", "plakah": "plakati", "plakaše": "plakati", "plakahu": "plakati",
    "znadem": "znati", "znadeš": "znati", "znade": "znati", "znademo": "znati", "znadete": "znati", "znadu": "znati",
    "znadoh": "znati", "znadoše": "znati", "znadah": "znati", "znadaše": "znati", "znadahu": "znati",
    "volim": "voljeti", "voliš": "voljeti", "voli": "voljeti", "volimo": "voljeti", "volite": "voljeti", "vole": "voljeti",
    "volio": "voljeti", "voljela": "voljeti", "voljelo": "voljeti", "voljeli": "voljeti", "voljele": "voljeti",
    "voljah": "voljeti", "voljaše": "voljeti", "voljahu": "voljeti",
    "živiš": "živjeti", "živimo": "živjeti", "živite": "živjeti", "življah": "živjeti", "življaše": "živjeti", "življahu": "živjeti",
    "živjeh": "živjeti", "živje": "živjeti", "živješe": "živjeti", "živjeću": "živjeti", "živjećeš": "živjeti", "živjeće": "živjeti",
    "trčim": "trčati", "trčiš": "trčati", "trči": "trčati", "trčimo": "trčati", "trčite": "trčati", "trče": "trčati",
    "trčah": "trčati", "trčaše": "trčati", "trčahu": "trčati",
    "pao": "pasti", "pala": "pasti", "palo": "pasti", "pale": "pasti",
    "padnem": "pasti", "padneš": "pasti", "padne": "pasti", "padnemo": "pasti", "padnete": "pasti", "padnu": "pasti",
    "pašću": "pasti", "pašćeš": "pasti", "pašće": "pasti",
    "izvedem": "izvesti", "izvedeš": "izvesti", "izvede": "izvesti", "izvedemo": "izvesti", "izvedete": "izvesti", "izvedu": "izvesti",
    "izvedoh": "izvesti", "izvedoše": "izvesti", "izveo": "izvesti", "izvela": "izvesti", "izveli": "izvesti", "izvedi": "izvesti", "izvedite": "izvesti", "izvesti": "izvesti",
    "ustanem": "ustati", "ustaneš": "ustati", "ustane": "ustati", "ustanemo": "ustati", "ustanete": "ustati", "ustanu": "ustati",
    "ustani": "ustati", "ustanimo": "ustati", "ustanite": "ustati", "ustao": "ustati", "ustala": "ustati", "ustali": "ustati",
    "imam": "imati", "imaš": "imati", "ima": "imati", "imamo": "imati", "imate": "imati", "imaju": "imati",
    # Round 3 verified BHS verbs & spaCy hallucination fixes
    "znam": "znati", "znaš": "znati", "zna": "znati", "znamo": "znati", "znate": "znati", "znaju": "znati",
    "znao": "znati", "znala": "znati", "znalo": "znati", "znali": "znati", "znale": "znati",
    "začujem": "začuti", "začuješ": "začuti", "začuje": "začuti", "začujemo": "začuti", "začujete": "začuti", "začuju": "začuti",
    "začuh": "začuti", "začu": "začuti", "začuše": "začuti", "začuo": "začuti", "začula": "začuti", "začuli": "začuti",
    "prorokujem": "prorokovati", "prorokuješ": "prorokovati", "prorokuje": "prorokovati", "prorokujemo": "prorokovati", "prorokujete": "prorokovati", "prorokuju": "prorokovati",
    "carujem": "carovati", "caruješ": "carovati", "caruje": "carovati", "carujemo": "carovati", "carujete": "carovati", "caruju": "carovati",
    "dovedi": "dovesti", "dovedimo": "dovesti", "dovedite": "dovesti", "dovedoh": "dovesti", "dovede": "dovesti", "dovedoše": "dovesti",
    "pomozi": "pomoći", "pomozimo": "pomoći", "pomozite": "pomoći", "pomogoh": "pomoći", "pomože": "pomoći", "pomogoše": "pomoći",
    "sjeo": "sjesti", "sjela": "sjesti", "sjelo": "sjesti", "sjeli": "sjesti", "sjele": "sjesti", "sio": "sjesti",
    "sjedoh": "sjesti", "sjede": "sjesti", "sjedoše": "sjesti",
    "gorim": "gorjeti", "goriš": "gorjeti", "gorimo": "gorjeti", "gorite": "gorjeti", "gorio": "gorjeti", "gorjela": "gorjeti", "gorjelo": "gorjeti", "gorilo": "gorjeti", "gorjeli": "gorjeti",
    "vidila": "vidjeti", "vidilo": "vidjeti", "vidili": "vidjeti", "vidile": "vidjeti", "viditi": "vidjeti",
    "kapne": "kapnuti", "kapnem": "kapnuti", "kapneš": "kapnuti", "kapnu": "kapnuti", "kapnuo": "kapnuti", "kapnula": "kapnuti",
    "zamuknuše": "zamuknuti", "zamuknu": "zamuknuti", "zamuknuo": "zamuknuti", "zamuknula": "zamuknuti", "zamuknuli": "zamuknuti",
    "poskaka": "poskakati", "poskakaše": "poskakati", "poskakali": "poskakati",
    "natače": "nataći", "natačem": "nataći", "natakao": "nataći", "natakla": "nataći",
    "izbroji": "izbrojiti", "izbroje": "izbrojiti", "izbrojio": "izbrojiti", "izbrojila": "izbrojiti", "izbrojiti": "izbrojiti",
    "sijte": "sijati", "sij": "sijati", "sijem": "sijati", "siješ": "sijati", "sije": "sijati", "siju": "sijati",
    "fali": "faliti", "falim": "faliti", "fališ": "faliti", "falio": "faliti", "falila": "faliti",
    # Round 4 verified BHS verb forms & spaCy hallucination fixes
    "stojeći": "stajati", "stojimo": "stajati", "stojite": "stajati",
    "pomriješe": "pomrijeti", "pomrijeh": "pomrijeti", "pomrije": "pomrijeti",
    "kune": "kleti", "kunem": "kleti", "kuneš": "kleti", "kunemo": "kleti", "kunete": "kleti", "kunu": "kleti", "kuni": "kleti", "kunite": "kleti",
    "doleti": "doletjeti", "doletio": "doletjeti", "doletim": "doletjeti", "doletje": "doletjeti", "doletješe": "doletjeti",
    "mašući": "mahati", "mahati": "mahati",
    "izgorje": "izgorjeti", "izgorjeh": "izgorjeti", "izgorješe": "izgorjeti", "izgorio": "izgorjeti", "izgorjela": "izgorjeti",
    "nabodeni": "nabosti", "naboden": "nabosti", "nabodena": "nabosti", "nabodeno": "nabosti", "nabodene": "nabosti",
    # Round 5 verified BHS verb forms (Ijekavian normalization + missing literary stems)
    "žudim": "žudjeti", "žudiš": "žudjeti", "žudi": "žudjeti", "žudimo": "žudjeti", "žudite": "žudjeti", "žude": "žudjeti",
    "umre": "umrijeti", "umrem": "umrijeti", "umreš": "umrijeti", "umremo": "umrijeti", "umrete": "umrijeti", "umru": "umrijeti",
    "izvršujući": "izvršivati", "uzdahnu": "uzdahnuti", "uzdahnuh": "uzdahnuti", "uzdahnuše": "uzdahnuti", "uzdahnuo": "uzdahnuti",
    "sriče": "sricati", "sričem": "sricati", "sriču": "sricati",
}

# Words spaCy hr_core_news_lg mis-tags as verbs/participles/nouns (conjunctions, interjections, adverbs, nouns)
NON_VERB_OVERRIDES: Dict[str, Optional[Tuple[str, str]]] = {
    "leviti": ("levit", "n"),
    "salo": ("salo", "n"),
    "ocima": ("otac", "n"),
    "čudesa": ("čudo", "n"),
    "čudesima": ("čudo", "n"),
    "klijeti": ("klijet", "n"),
    "mrtvijeh": ("mrtav", "a"),
    "mrtvijem": ("mrtav", "a"),
    "glavati": ("glavat", "a"),
    "mili": ("mio", "a"),
    "siti": ("sit", "a"),
    "taki": ("takav", "a"),
    "sikala": ("sikal", "n"),
    "vali": ("val", "n"),
    "vale": ("val", "n"),
    "guska": ("guska", "n"),
    "guske": ("guska", "n"),
    "gusku": ("guska", "n"),
    "gusaka": ("guska", "n"),
    "kamila": ("kamila", "n"),
    "kamile": ("kamila", "n"),
    "kamili": ("kamila", "n"),
    "kamilu": ("kamila", "n"),
    "kamilom": ("kamila", "n"),
    "plemenit": ("plemenit", "a"),
    "plemeniti": ("plemenit", "a"),
    "plemenita": ("plemenit", "a"),
    "plemenito": ("plemenit", "a"),
    "plemenite": ("plemenit", "a"),
    "nevaljao": ("nevaljao", "a"),
    "nevaljala": ("nevaljao", "a"),
    "nevaljalo": ("nevaljao", "a"),
    "nevaljali": ("nevaljao", "a"),
    "nevaljale": ("nevaljao", "a"),
    "nečist": ("nečist", "a"),
    "nečista": ("nečist", "a"),
    "nečisto": ("nečist", "a"),
    "nečisti": ("nečist", "a"),
    "nečiste": ("nečist", "a"),
    "nečistom": ("nečist", "a"),
    "nečistog": ("nečist", "a"),
    "nečistim": ("nečist", "a"),
    "sijedi": ("sijed", "a"),
    "sijeda": ("sijed", "a"),
    "sijede": ("sijed", "a"),
    "sijedih": ("sijed", "a"),
    "sijedim": ("sijed", "a"),
    "djedi": ("djed", "n"),
    "magare": ("magare", "n"),
    "naočare": ("naočare", "n"),
    "naočale": ("naočale", "n"),
    "poganin": ("poganin", "n"),
    "poganina": ("poganin", "n"),
    "pogani": ("poganin", "n"),
    "poganima": ("poganin", "n"),
    "pogane": ("poganin", "n"),
    "vaskrsenije": ("vaskrsenije", "n"),
    "vaskrsenija": ("vaskrsenije", "n"),
    "vaskrseniju": ("vaskrsenije", "n"),
    "vaskrsenijem": ("vaskrsenije", "n"),
    "jači": ("jak", "a"),
    "jača": ("jak", "a"),
    "jače": ("jak", "a"),
    "jačeg": ("jak", "a"),
    "jačega": ("jak", "a"),
    "jačem": ("jak", "a"),
    "jačim": ("jak", "a"),
    "jačih": ("jak", "a"),
    "nek": None,
    "neka": None,
    "ama": None,
    "zbogom": None,
    "kano": None,
    "nemilo": None,
    "jali": None,
    "jao": None,
    "svagda": None,
    "dovijeka": None,
    "igda": None,
    "većma": None,
    "sustopice": None,
    "jošte": None,
    "proti": None,
    "ničice": None,
    "giti": None,
    "dite": None,
    "kamo": None,
    "ovđe": None,
    "ovdje": None,
    "ondje": None,
    "onđe": None,
    "gdje": None,
    "đe": None,
    "amo": None,
    "vamo": None,
    "odavle": None,
    "unapredak": None,
    "noćas": None,
    "ala": None,
    "fala": None,
    "luje": None,
}

BHS_AUX_SET = {
    "sam", "si", "je", "smo", "ste", "su", "jesam", "jesi", "jest", "jeste", "jesmo", "jesu",
    "nisam", "nisi", "nije", "nismo", "niste", "nisu", "ću", "ćeš", "će", "ćemo", "ćete",
    "bih", "bi", "bismo", "biste",
}

PRONOUN_LEMMAS: Dict[str, str] = {
    # Personal
    "ja": "ja", "mene": "ja", "me": "ja", "meni": "ja", "mi": "ja", "mnom": "ja", "mnome": "ja",
    "ti": "ti", "tebe": "ti", "te": "ti", "tebi": "ti", "tobom": "ti",
    "on": "on", "ona": "on", "ono": "on", "oni": "on", "one": "on",
    "njega": "on", "ga": "on", "njemu": "on", "mu": "on", "njim": "on", "njime": "on", "nj": "on",
    "nje": "on", "je": "on", "njoj": "on", "joj": "on", "nju": "on", "ju": "on", "njom": "on", "njome": "on",
    "njih": "on", "ih": "on", "njima": "on", "im": "on",
    "nas": "mi", "nama": "mi", "nam": "mi",
    "vi": "vi", "vas": "vi", "vama": "vi", "vam": "vi",
    "sebe": "sebe", "se": "sebe", "sebi": "sebe", "sobom": "sebe",
    # Possessives
    "moj": "moj", "moja": "moj", "moje": "moj", "moji": "moj", "mog": "moj", "moga": "moj", "mojeg": "moj", "mojega": "moj", "mom": "moj", "mome": "moj", "mojem": "moj", "mojemu": "moj", "moju": "moj", "mojom": "moj", "mojim": "moj", "mojima": "moj", "mojih": "moj",
    "tvoj": "tvoj", "tvoja": "tvoj", "tvoje": "tvoj", "tvoji": "tvoj", "tvog": "tvoj", "tvoga": "tvoj", "tvojem": "tvoj", "tvom": "tvoj", "tvome": "tvoj", "tvoju": "tvoj", "tvojom": "tvoj", "tvojim": "tvoj", "tvojima": "tvoj", "tvojih": "tvoj",
    "svoj": "svoj", "svoja": "svoj", "svoje": "svoj", "svoji": "svoj", "svog": "svoj", "svoga": "svoj", "svojeg": "svoj", "svojega": "svoj", "svom": "svoj", "svome": "svoj", "svojem": "svoj", "svoju": "svoj", "svojom": "svoj", "svojim": "svoj", "svojima": "svoj", "svojih": "svoj",
    "naš": "naš", "naša": "naš", "naše": "naš", "naši": "naš", "našeg": "naš", "našega": "naš", "našem": "naš", "našemu": "naš", "našu": "naš", "našom": "naš", "našim": "naš", "našima": "naš", "naših": "naš",
    "vaš": "vaš", "vaša": "vaš", "vaše": "vaš", "vaši": "vaš", "vašeg": "vaš", "vašega": "vaš", "vašem": "vaš", "vašemu": "vaš", "vašu": "vaš", "vašom": "vaš", "vašim": "vaš", "vašima": "vaš", "vaših": "vaš",
    "njegov": "njegov", "njegova": "njegov", "njegovo": "njegov", "njegovi": "njegov", "njegove": "njegov", "njegovog": "njegov", "njegovoga": "njegov", "njegovom": "njegov", "njegovome": "njegov", "njegovu": "njegov", "njegovim": "njegov", "njegovih": "njegov", "njegovoj": "njegov", "njegovijem": "njegov", "njegovijeh": "njegov",
    "njezin": "njezin", "njezina": "njezin", "njezino": "njezin", "njezini": "njezin", "njezine": "njezin", "njezinog": "njezin", "njezinom": "njezin", "njezinu": "njezin", "njezinim": "njezin", "njezinih": "njezin", "njezinoj": "njezin",
    "njen": "njen", "njena": "njen", "njeno": "njen", "njeni": "njen", "njene": "njen", "njenog": "njen", "njenoga": "njen", "njenom": "njen", "njenu": "njen", "njenim": "njen", "njenih": "njen", "njenoj": "njen", "njenijem": "njen", "njenijeh": "njen",
    "njihov": "njihov", "njihova": "njihov", "njihovo": "njihov", "njihovi": "njihov", "njihove": "njihov", "njihovog": "njihov", "njihovom": "njihov", "njihovu": "njihov", "njihovim": "njihov", "njihovih": "njihov", "njihovoj": "njihov", "njihovijem": "njihov", "njihovijeh": "njihov",
    # Demonstratives & Relatives & Interrogatives (including 19th-c. Ijekavian -ijeh/-ijem)
    "ovaj": "ovaj", "ova": "ovaj", "ovo": "ovaj", "ovi": "ovaj", "ove": "ovaj", "ovog": "ovaj", "ovoga": "ovaj", "ovom": "ovaj", "ovome": "ovaj", "ovu": "ovaj", "ovoj": "ovaj", "ovim": "ovaj", "ovima": "ovaj", "ovih": "ovaj", "ovijem": "ovaj", "ovijeh": "ovaj",
    "taj": "taj", "ta": "taj", "to": "taj", "ti": "taj", "te": "taj", "tog": "taj", "toga": "taj", "tom": "taj", "tome": "taj", "tu": "taj", "toj": "taj", "tim": "taj", "tima": "taj", "tih": "taj", "tijem": "taj", "tijeh": "taj",
    "onaj": "onaj", "ona": "onaj", "ono": "onaj", "oni": "onaj", "one": "onaj", "onog": "onaj", "onoga": "onaj", "onom": "onaj", "onome": "onaj", "onu": "onaj", "onoj": "onaj", "onim": "onaj", "onima": "onaj", "onih": "onaj", "onijem": "onaj", "onijeh": "onaj",
    "koji": "koji", "koja": "koji", "koje": "koji", "kojeg": "koji", "kojega": "koji", "kojem": "koji", "kojemu": "koji", "kom": "koji", "kome": "koji", "koju": "koji", "kojoj": "koji", "kojom": "koji", "kojim": "koji", "kojima": "koji", "kojih": "koji", "kojijem": "koji", "kojijeh": "koji",
    "čiji": "čiji", "čija": "čiji", "čije": "čiji", "čijeg": "čiji", "čijem": "čiji", "čiju": "čiji", "čijim": "čiji", "čijih": "čiji", "čijoj": "čiji",
    "tko": "tko", "ko": "ko", "koga": "tko", "komu": "tko", "kim": "tko", "kime": "tko",
    "što": "što", "šta": "šta", "čega": "što", "čemu": "što", "čim": "što", "čime": "što",
    "sav": "sav", "sva": "sav", "sve": "sav", "svi": "sav", "sveg": "sav", "svega": "sav", "svemu": "sav", "svu": "sav", "svoj": "sav", "svim": "sav", "svima": "sav", "svih": "sav", "svijem": "sav", "svijeh": "sav",
    "mojijem": "moj", "mojijeh": "moj", "tvojijem": "tvoj", "tvojijeh": "tvoj", "svojijem": "svoj", "svojijeh": "svoj", "našijem": "naš", "našijeh": "naš", "vašijem": "vaš", "vašijeh": "vaš",
    "svaki": "svaki", "svaka": "svaki", "svako": "svaki", "svakog": "svaki", "svakoga": "svaki", "svakom": "svaki", "svakome": "svaki", "svaku": "svaki", "svakoj": "svaki", "svakim": "svaki", "svakih": "svaki",
    "neki": "neki", "neka": "neki", "neko": "neki", "neke": "neki", "nekog": "neki", "nekoga": "neki", "nekom": "neki", "nekome": "neki", "neku": "neki", "nekoj": "neki", "nekim": "neki", "nekima": "neki", "nekih": "neki",
    "nitko": "nitko", "niko": "niko", "nikoga": "nitko", "nikome": "nitko", "nikom": "nitko", "nikim": "nitko",
    "ništa": "ništa", "ničega": "ništa", "ničemu": "ništa", "ničim": "ništa",
}

# 66 canonical Protestant Bible books — localized Croatian & Bosnian names
BOOKS_HR: List[Tuple[str, str, str]] = [
    ("gn", "Postanak", "Genesis"), ("ex", "Izlazak", "Exodus"), ("lv", "Levitski zakonik", "Leviticus"),
    ("nm", "Brojevi", "Numbers"), ("dt", "Ponovljeni zakon", "Deuteronomy"), ("js", "Jošua", "Joshua"),
    ("jz", "Suci", "Judges"), ("rt", "Ruta", "Ruth"), ("1sm", "1. Samuelova", "1 Samuel"),
    ("2sm", "2. Samuelova", "2 Samuel"), ("1rs", "1. Kraljevima", "1 Kings"), ("2rs", "2. Kraljevima", "2 Kings"),
    ("1cr", "1. Ljetopisa", "1 Chronicles"), ("2cr", "2. Ljetopisa", "2 Chronicles"), ("ed", "Ezra", "Ezra"),
    ("ne", "Nehemija", "Nehemiah"), ("et", "Estera", "Esther"), ("job", "Job", "Job"),
    ("sl", "Psalmi", "Psalms"), ("pv", "Mudre izreke", "Proverbs"), ("ec", "Propovjednik", "Ecclesiastes"),
    ("ct", "Pjesma nad pjesmama", "Song of Solomon"), ("is", "Izaija", "Isaiah"), ("jr", "Jeremija", "Jeremiah"),
    ("lm", "Tužaljke", "Lamentations"), ("ez", "Ezekiel", "Ezekiel"), ("dn", "Daniel", "Daniel"),
    ("os", "Hošea", "Hosea"), ("jl", "Joel", "Joel"), ("am", "Amos", "Amos"),
    ("ob", "Obadija", "Obadiah"), ("jn", "Jona", "Jonah"), ("mq", "Mihej", "Micah"),
    ("na", "Nahum", "Nahum"), ("hc", "Habakuk", "Habakkuk"), ("sf", "Sefanija", "Zephaniah"),
    ("ag", "Hagaj", "Haggai"), ("zc", "Zaharija", "Zechariah"), ("ml", "Malahija", "Malachi"),
    ("mt", "Matej", "Matthew"), ("mc", "Marko", "Mark"), ("lc", "Luka", "Luke"),
    ("jo", "Ivan", "John"), ("atos", "Djela apostolska", "Acts"), ("rm", "Rimljanima", "Romans"),
    ("1co", "1. Korinćanima", "1 Corinthians"), ("2co", "2. Korinćanima", "2 Corinthians"), ("gl", "Galaćanima", "Galatians"),
    ("ef", "Efežanima", "Ephesians"), ("fp", "Filipljanima", "Philippians"), ("cl", "Kološanima", "Colossians"),
    ("1ts", "1. Solunjanima", "1 Thessalonians"), ("2ts", "2. Solunjanima", "2 Thessalonians"),
    ("1tm", "1. Timoteju", "1 Timothy"), ("2tm", "2. Timoteju", "2 Timothy"), ("tt", "Titu", "Titus"),
    ("fm", "Filemonu", "Philemon"), ("hb", "Hebrejima", "Hebrews"), ("tg", "Jakov", "James"),
    ("1pe", "1. Petrova", "1 Peter"), ("2pe", "2. Petrova", "2 Peter"), ("1jo", "1. Ivanova", "1 John"),
    ("2jo", "2. Ivanova", "2 John"), ("3jo", "3. Ivanova", "3 John"), ("jd", "Juda", "Jude"),
    ("ap", "Otkrivenje", "Revelation"),
]

BOOKS_BS: List[Tuple[str, str, str]] = [
    ("gn", "Prva knjiga Mojsijeva (Postanak)", "Genesis"), ("ex", "Druga knjiga Mojsijeva (Izlazak)", "Exodus"),
    ("lv", "Treća knjiga Mojsijeva (Levitska)", "Leviticus"), ("nm", "Četvrta knjiga Mojsijeva (Brojevi)", "Numbers"),
    ("dt", "Peta knjiga Mojsijeva (Ponovljeni zakon)", "Deuteronomy"), ("js", "Knjiga Isusa Navina", "Joshua"),
    ("jz", "Knjiga o sudijama", "Judges"), ("rt", "Knjiga o Ruti", "Ruth"), ("1sm", "Prva knjiga Samuilova", "1 Samuel"),
    ("2sm", "Druga knjiga Samuilova", "2 Samuel"), ("1rs", "Prva knjiga o carevima", "1 Kings"),
    ("2rs", "Druga knjiga o carevima", "2 Kings"), ("1cr", "Prva knjiga dnevnika", "1 Chronicles"),
    ("2cr", "Druga knjiga dnevnika", "2 Chronicles"), ("ed", "Knjiga Jezdrina", "Ezra"),
    ("ne", "Knjiga Nemijina", "Nehemiah"), ("et", "Knjiga o Jestiri", "Esther"), ("job", "Knjiga o Jovu", "Job"),
    ("sl", "Psalmi", "Psalms"), ("pv", "Priče Solomonove", "Proverbs"), ("ec", "Knjiga propovjednikova", "Ecclesiastes"),
    ("ct", "Pjesma nad pjesmama", "Song of Solomon"), ("is", "Knjiga proroka Isaije", "Isaiah"),
    ("jr", "Knjiga proroka Jeremije", "Jeremiah"), ("lm", "Plač Jeremijin", "Lamentations"),
    ("ez", "Knjiga proroka Jezekilja", "Ezekiel"), ("dn", "Knjiga proroka Danila", "Daniel"),
    ("os", "Knjiga proroka Osije", "Hosea"), ("jl", "Knjiga proroka Joila", "Joel"), ("am", "Knjiga proroka Amosa", "Amos"),
    ("ob", "Knjiga proroka Avdije", "Obadiah"), ("jn", "Knjiga proroka Jone", "Jonah"), ("mq", "Knjiga proroka Miheja", "Micah"),
    ("na", "Knjiga proroka Nauma", "Nahum"), ("hc", "Knjiga proroka Avakuma", "Habakkuk"),
    ("sf", "Knjiga proroka Sofonije", "Zephaniah"), ("ag", "Knjiga proroka Ageja", "Haggai"),
    ("zc", "Knjiga proroka Zaharije", "Zechariah"), ("ml", "Knjiga proroka Malahije", "Malachi"),
    ("mt", "Jevanđelje po Mateju", "Matthew"), ("mc", "Jevanđelje po Marku", "Mark"), ("lc", "Jevanđelje po Luki", "Luke"),
    ("jo", "Jevanđelje po Jovanu", "John"), ("atos", "Djela apostolska", "Acts"), ("rm", "Poslanica Rimljanima", "Romans"),
    ("1co", "Prva poslanica Korinćanima", "1 Corinthians"), ("2co", "Druga poslanica Korinćanima", "2 Corinthians"),
    ("gl", "Poslanica Galatima", "Galatians"), ("ef", "Poslanica Efescima", "Ephesians"),
    ("fp", "Poslanica Filipljanima", "Philippians"), ("cl", "Poslanica Kološanima", "Colossians"),
    ("1ts", "Prva poslanica Solunjanima", "1 Thessalonians"), ("2ts", "Druga poslanica Solunjanima", "2 Thessalonians"),
    ("1tm", "Prva poslanica Timotiju", "1 Timothy"), ("2tm", "Druga poslanica Timotiju", "2 Timothy"),
    ("tt", "Poslanica Titu", "Titus"), ("fm", "Poslanica Filimonu", "Philemon"), ("hb", "Poslanica Jevrejima", "Hebrews"),
    ("tg", "Poslanica Jakovljeva", "James"), ("1pe", "Prva poslanica Petrova", "1 Peter"),
    ("2pe", "Druga poslanica Petrova", "2 Peter"), ("1jo", "Prva poslanica Jovanova", "1 John"),
    ("2jo", "Druga poslanica Jovanova", "2 John"), ("3jo", "Treća poslanica Jovanova", "3 John"),
    ("jd", "Poslanica Judina", "Jude"), ("ap", "Otkrivenje", "Revelation"),
]


# ─── Shared BHS NLP + UniMorph + Kaikki Morphological Resources ──────────────

_BHS_RES: Dict[str, tuple] = {}
_NLP = None
_UM_LOADED = None


def get_unimorph_bhs():
    global _UM_LOADED
    if _UM_LOADED is not None:
        return _UM_LOADED
    valid_verbs: Set[str] = set(HIGH_FREQ_VERBS.values())
    verb_form_to_lemmas: Dict[str, Set[str]] = {}
    pass_part_to_lemmas: Dict[str, Set[str]] = {}
    noun_form_to_lemmas: Dict[str, Set[str]] = {}
    adj_form_to_lemmas: Dict[str, Set[str]] = {}
    singular_nouns: Set[str] = set()
    base_adjs: Set[str] = set()

    um_path = RAW_DIR / "unimorph" / "hbs.tsv"
    if um_path.exists():
        with open(um_path, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\r\n").split("\t")
                if len(p) < 3:
                    continue
                lem = strip_pitch(p[0]).lower()
                form = strip_pitch(p[1]).lower()
                feat = p[2]
                if not BHS_WORD_RE.match(lem):
                    continue
                top = feat.split(";", 1)[0]
                if top == "V":
                    valid_verbs.add(lem)
                    # Register single-word finite forms & short infinitives (e.g. "radit" from "radit ću")
                    toks = form.split()
                    if len(toks) == 1 and BHS_WORD_RE.match(toks[0]):
                        verb_form_to_lemmas.setdefault(toks[0], set()).add(lem)
                    elif len(toks) == 2 and toks[1] in ("ću", "ćeš", "će", "ćemo", "ćete") and BHS_WORD_RE.match(toks[0]):
                        verb_form_to_lemmas.setdefault(toks[0], set()).add(lem)
                elif top == "V.PTCP":
                    valid_verbs.add(lem)
                    if " " not in form and BHS_WORD_RE.match(form):
                        if "PASS" in feat:
                            pass_part_to_lemmas.setdefault(form, set()).add(lem)
                        else:
                            verb_form_to_lemmas.setdefault(form, set()).add(lem)
                elif top == "N":
                    singular_nouns.add(lem)
                    if " " not in form and BHS_WORD_RE.match(form) and form != lem:
                        noun_form_to_lemmas.setdefault(form, set()).add(lem)
                elif top == "ADJ":
                    base_adjs.add(lem)
                    if " " not in form and BHS_WORD_RE.match(form) and form != lem:
                        adj_form_to_lemmas.setdefault(form, set()).add(lem)

    # Also add Kaikki exact 14-case noun tables (catches kahva/vlak/kruh/tisuća/avlija/čaršija!)
    ki_path = RAW_DIR / "lexicons" / "bhs_kaikki_infl.json"
    if ki_path.exists():
        ki: Dict[str, dict] = json.loads(ki_path.read_text(encoding="utf-8"))
        for k_str, tbl in ki.items():
            if "|" not in k_str:
                continue
            lem, k = k_str.split("|", 1)
            if k == "n" and "s" in tbl:
                singular_nouns.add(lem)
                for f_val in (tbl.get("s") or []) + (tbl.get("p") or []):
                    fl = f_val.lower()
                    if fl and fl != lem and BHS_WORD_RE.match(fl):
                        noun_form_to_lemmas.setdefault(fl, set()).add(lem)

    _UM_LOADED = (
        valid_verbs, verb_form_to_lemmas, pass_part_to_lemmas,
        noun_form_to_lemmas, adj_form_to_lemmas, singular_nouns, base_adjs
    )
    return _UM_LOADED


def get_bhs_resources(lang: str):
    global _NLP
    if _NLP is None:
        _NLP = spacy.load("hr_core_news_lg", disable=["ner", "parser"])
    if lang in _BHS_RES:
        return _BHS_RES[lang]

    um_bundle = get_unimorph_bhs()
    valid_verbs = set(um_bundle[0])
    singular_nouns = set(um_bundle[5])

    freq_map: Dict[str, int] = {}
    fp = RAW_DIR / "freq" / f"{lang}_50k.txt"
    if fp.exists():
        for line in fp.read_text(encoding="utf-8", errors="ignore").splitlines():
            p = line.split()
            if len(p) >= 2 and p[1].isdigit():
                freq_map[p[0].lower()] = max(freq_map.get(p[0].lower(), 0), int(p[1]))

    # POS-prioritized inline Quiz glossary (v > a > r > n so verbs never get shadowed by rare nouns!)
    pos_prio = {"v": 0, "a": 1, "r": 2, "n": 3}
    gloss_map: Dict[str, str] = {}
    gloss_prio: Dict[str, int] = {}
    lex_path = RAW_DIR / "lexicons" / f"{lang}.json"
    if lex_path.exists():
        raw_lex: Dict[str, list] = json.loads(lex_path.read_text(encoding="utf-8"))
        for key_str, val in raw_lex.items():
            if "|" not in key_str:
                continue
            lem, k = key_str.split("|", 1)
            if k == "v":
                valid_verbs.add(lem)
            elif k == "n":
                singular_nouns.add(lem)
            gloss = str(val[0]) if val else ""
            if gloss:
                gloss = re.sub(r"\s*\([^)]*$", "", gloss).strip(" ;,:-")
                # Drop any stray unmatched ')' left when Wiktionary glosses are split mid-parenthetical
                out_c: List[str] = []
                dep = 0
                for ch in gloss:
                    if ch == "(":
                        dep += 1
                        out_c.append(ch)
                    elif ch == ")":
                        if dep > 0:
                            dep -= 1
                            out_c.append(ch)
                    else:
                        out_c.append(ch)
                gloss = "".join(out_c).strip(" ;,:-")
            if gloss:
                gloss_map[f"{lem}|{k}"] = gloss
                pr = pos_prio.get(k, 9)
                if lem not in gloss_map or pr < gloss_prio.get(lem, 99):
                    gloss_map[lem] = gloss
                    gloss_prio[lem] = pr

    # Crisp pronoun & homograph overrides
    for pr_lem, pr_g in [
        ("ja", "I"), ("ti", "you (sg.)"), ("on", "he, she, it, they"), ("mi", "we"),
        ("vi", "you (pl./formal)"), ("sebe", "oneself"), ("moj", "my"), ("tvoj", "your (sg.)"),
        ("svoj", "one's own"), ("naš", "our"), ("vaš", "your (pl.)"), ("njegov", "his"),
        ("njezin", "her"), ("njen", "her"), ("njihov", "their"), ("ovaj", "this"),
        ("taj", "that"), ("onaj", "that (over there)"), ("koji", "which, who"),
        ("tko", "who"), ("ko", "who"), ("što", "what"), ("šta", "what"), ("sav", "all, whole"),
        ("kuga", "plague, pestilence"), ("kuga|n", "plague, pestilence"),
    ]:
        gloss_map[pr_lem] = pr_g
        if "|" not in pr_lem and f"{pr_lem}|r" in gloss_map and pr_lem != "kuga":
            gloss_map[f"{pr_lem}|r"] = pr_g

    res = (_NLP, freq_map, valid_verbs, um_bundle[1], um_bundle[2], um_bundle[3], um_bundle[4], singular_nouns, gloss_map)
    _BHS_RES[lang] = res
    return res


def _is_valid_bhs_infinitive(lem: str, valid_verbs: Set[str]) -> bool:
    if not lem or len(lem) < 3 or not BHS_WORD_RE.match(lem):
        return False
    if lem in valid_verbs:
        return True
    return lem.endswith(("ti", "ći"))


def _derive_bhs_verb_lemma(s_low: str, valid_verbs: Set[str]) -> str:
    """Deterministically recover infinitives for regular BHS Aorist, Imperfect, and Bosnian fused Future I forms."""
    # 1. Bosnian/Serbian fused Future I: pisaću -> pisati, čuće -> čuti, spašće -> spasiti, propašće -> propasti
    if len(s_low) >= 4 and not s_low.startswith(("hoć", "neć")):
        for clit in ("ćemo", "ćete", "ćeš", "ću", "će"):
            if s_low.endswith(clit):
                st = s_low[: -len(clit)]
                if len(st) >= 2:
                    if (st + "ti") in valid_verbs:
                        return st + "ti"
                    if st.endswith("š"):
                        for suf in ("siti", "sti"):
                            if (st[:-1] + suf) in valid_verbs:
                                return st[:-1] + suf
                    if st.endswith("i") and (st[:-1] + "jeti") in valid_verbs:
                        return st[:-1] + "jeti"
                break

    # 2. Vowel-stem Aorist & Imperfect (-še, -smo, -ste, -hu, -h)
    for suf in ("ijasmo", "ijaste", "ijaše", "ijahu", "ijah", "asmo", "aste", "aše", "ahu", "ismo", "iste", "iše", "usmo", "uste", "uše", "esmo", "este", "eše"):
        if s_low.endswith(suf) and len(s_low) > len(suf) + 1:
            if suf.startswith("ija"):
                base = s_low[: -len(suf)]
                for cand in (base + "iti", base + "jeti", base + "ati"):
                    if cand in valid_verbs:
                        return cand
            else:
                vow = suf[0]
                stem = s_low[: -len(suf)] + vow
                if (stem + "ti") in valid_verbs:
                    return stem + "ti"
                if vow == "a":
                    # Imperfect of -iti/-jeti verbs (e.g. govoraše -> govoriti, nosaše -> nositi)
                    bare = s_low[: -len(suf)]
                    for cand in (bare + "iti", bare + "jeti"):
                        if cand in valid_verbs:
                            return cand
                if vow == "e" and stem.endswith("je") and (stem + "ti") in valid_verbs:
                    return stem + "ti"
            break

    # 3. Consonant-stem Aorist (-oh, -osmo, -oste, -oše: odnesoše, izvedoše, dođoše, padoše)
    for suf in ("osmo", "oste", "oše", "oh"):
        if s_low.endswith(suf) and len(s_low) > len(suf) + 2:
            st = s_low[: -len(suf)]
            if st.endswith(("d", "t", "s", "z")):
                for cand in (st[:-1] + "sti", st[:-1] + "ti", st + "iti"):
                    if cand in valid_verbs:
                        return cand
            if st.endswith(("k", "g", "h", "đ")):
                if (st[:-1] + "ći") in valid_verbs:
                    return st[:-1] + "ći"
            break

    # 4. Short vowel-stem 1sg Aorist (-ah, -ih, -uh, -eh), 3sg -jeti Aorist (-je), & 3sg -nuti Aorist (-nu)
    if len(s_low) >= 4 and s_low.endswith(("ah", "ih", "uh", "eh")):
        stem = s_low[:-1]
        if (stem + "ti") in valid_verbs:
            return stem + "ti"
        if s_low.endswith("ah") and (s_low[:-2] + "iti") in valid_verbs:
            return s_low[:-2] + "iti"
    if len(s_low) >= 5 and s_low.endswith(("je", "nu")) and (s_low + "ti") in valid_verbs:
        return s_low + "ti"

    # 5. Present & past transgressives (-ajući -> -ati, -ujući -> -ovati/-ivati, -eći -> -iti/-jeti/-ati, -avši/-ivši/-evši)
    if len(s_low) >= 6:
        if s_low.endswith("ajući"):
            cand = s_low[:-5] + "ati"
            if cand in valid_verbs:
                return cand
        elif s_low.endswith("ujući"):
            base = s_low[:-5]
            for suf in ("ovati", "ivati", "evati", "uti"):
                if (base + suf) in valid_verbs:
                    return base + suf
        elif s_low.endswith("eći"):
            base = s_low[:-3]
            for suf in ("iti", "jeti", "ati", "eti"):
                if (base + suf) in valid_verbs:
                    return base + suf
        elif s_low.endswith(("avši", "ivši", "evši", "uvši")):
            cand = s_low[:-3] + "ti"
            if cand in valid_verbs:
                return cand

    return ""


def _resolve_verb_lemma(
    s_low: str,
    raw_lem: str,
    is_pass: bool,
    valid_verbs: Set[str],
    verb_form_to_lemmas: Dict[str, Set[str]],
    pass_part_to_lemmas: Dict[str, Set[str]],
    freq_map: Dict[str, int],
) -> str:
    if s_low in HIGH_FREQ_VERBS:
        return HIGH_FREQ_VERBS[s_low]
    if is_pass:
        cands = pass_part_to_lemmas.get(s_low)
        if cands:
            if raw_lem in cands:
                return raw_lem
            return max(cands, key=lambda l: (freq_map.get(l, 0), -len(l)))
    cands = verb_form_to_lemmas.get(s_low)
    if cands:
        if raw_lem in cands:
            return raw_lem
        return max(cands, key=lambda l: (freq_map.get(l, 0), -len(l)))
    # Short future infinitive: "pisat" + "ću" -> "pisati"
    if s_low.endswith("t") and (s_low + "i") in valid_verbs:
        return s_low + "i"
    if raw_lem in valid_verbs:
        return raw_lem
    # Deterministic Aorist / Imperfect / Fused-Future derivation beats spaCy's hallucinated -ti lemmas (čušiti, činišeti, imašiti)
    derived = _derive_bhs_verb_lemma(s_low, valid_verbs)
    if derived:
        return derived
    if _is_valid_bhs_infinitive(raw_lem, valid_verbs):
        return raw_lem
    return ""


def _clause_has_l_participle(doc, idx: int) -> bool:
    for j in range(max(0, idx - 5), min(len(doc), idx + 6)):
        if j == idx:
            continue
        t = doc[j]
        if t.is_punct and t.text in (".", "!", "?", ";", ":"):
            continue
        if "Part" in t.morph.get("VerbForm") and "Act" in t.morph.get("Voice"):
            return True
        tl = t.text.lower()
        if tl in HIGH_FREQ_VERBS and tl.endswith(("ao", "io", "eo", "la", "lo", "li", "le")):
            return True
    return False


def tag_bhs_sentences(texts: List[str], lang: str) -> List[List[list]]:
    """Tag Croatian/Bosnian sentences into VERBA spans [start, end, lemma, kind, (1 if isBase)]."""
    (
        nlp, freq_map, valid_verbs, verb_form_to_lemmas, pass_part_to_lemmas,
        noun_form_to_lemmas, adj_form_to_lemmas, singular_nouns, _
    ) = get_bhs_resources(lang)
    all_spans: List[List[list]] = []

    for doc in nlp.pipe(texts, batch_size=512):
        spans: List[list] = []
        for tok in doc:
            surf = tok.text
            if not BHS_WORD_RE.match(surf):
                continue
            start, end = tok.idx, tok.idx + len(surf)
            pos = tok.pos_
            s_low = surf.lower()
            raw_lem = strip_pitch(tok.lemma_).lower().strip()
            vf = tok.morph.get("VerbForm")
            voice = tok.morph.get("Voice")

            # Fix spaCy false-positive non-verbs (leviti, salo, ama, zbogom, kano, nemilo, jali)
            if s_low in NON_VERB_OVERRIDES:
                ov = NON_VERB_OVERRIDES[s_low]
                if ov is not None:
                    ov_lem, ov_kind = ov
                    is_base = ov_lem == s_low
                    spans.append([start, end, ov_lem, ov_kind, 1] if is_base else [start, end, ov_lem, ov_kind])
                continue

            # Fix spaCy bug 1: "si" is 2sg present of "biti" ("you are") unless another non-2sg auxiliary/copula is in the same local clause
            if s_low == "si":
                local_other_aux = False
                other_aux_set = ("sam", "je", "smo", "ste", "su", "nisam", "nije", "nismo", "niste", "nisu", "bih", "bismo", "biste", "ću", "će", "ćemo", "ćete")
                for j in range(tok.i - 1, max(-1, tok.i - 4), -1):
                    if doc[j].is_punct and doc[j].text in (".", "!", "?", ";", ":", ","):
                        break
                    if doc[j].text.lower() in other_aux_set:
                        local_other_aux = True
                        break
                if not local_other_aux:
                    for j in range(tok.i + 1, min(len(doc), tok.i + 4)):
                        if doc[j].is_punct and doc[j].text in (".", "!", "?", ";", ":", ","):
                            break
                        if doc[j].text.lower() in other_aux_set:
                            local_other_aux = True
                            break
                if pos == "AUX" or _clause_has_l_participle(doc, tok.i) or not local_other_aux:
                    spans.append([start, end, "biti", "v"])
                    continue

            # Fix spaCy bug 1b: unambiguous literary imperfects of biti & passive participles like nabodeni
            if s_low in ("bijah", "bijaše", "bijasmo", "bijaste", "bijahu", "bjeh", "bje", "bješe", "bjesmo", "bjeste", "bjehu"):
                spans.append([start, end, "biti", "v"])
                continue
            if s_low in ("naboden", "nabodena", "nabodeno", "nabodeni", "nabodene"):
                spans.append([start, end, "nabosti", "p"])
                continue
            # Contextual verb-vs-noun & adj-vs-noun disambiguations (da ne hule -> huliti, zavodi ih -> zavoditi, si spor -> spor adj)
            prev_low_bhs = doc[tok.i - 1].text.lower() if tok.i > 0 else ""
            nxt_low_bhs = doc[tok.i + 1].text.lower() if tok.i + 1 < len(doc) else ""
            if s_low == "hule" and prev_low_bhs in ("ne", "da", "se", "oni", "te", "ga", "je", "ih"):
                spans.append([start, end, "huliti", "v"])
                continue
            if s_low == "zavodi" and (nxt_low_bhs in ("ih", "ga", "je", "me", "te", "nas", "vas", "se") or prev_low_bhs in ("ne", "se", "da")):
                spans.append([start, end, "zavoditi", "v"])
                continue
            if s_low == "spor" and prev_low_bhs in ("sam", "si", "je", "bio", "budi", "bude", "nije", "nisi", "nisam", "tako", "vrlo", "veoma"):
                spans.append([start, end, "spor", "a", 1])
                continue
            if s_low == "sjaše" and (prev_low_bhs in ("nek", "neka", "da", "pa", "i", "kad") or "uzjaš" in doc.text.lower() or "konj" in doc.text.lower()):
                spans.append([start, end, "sjahati", "v"])
                continue
            if s_low in ("vama", "nama") and pos == "NOUN":
                spans.append([start, end, "vi" if s_low == "vama" else "mi", "r"])
                continue

            # Fix spaCy bug 2: "jela/jelo/jeli" after sam/si/je/smo/ste/su is past of "jesti", NOT noun "jelo"
            if s_low in ("jela", "jelo", "jeli", "jele") and tok.i > 0 and doc[tok.i - 1].text.lower() in BHS_AUX_SET:
                spans.append([start, end, "jesti", "v"])
                continue

            # Fix spaCy bug 2b: "posta" is 3sg Aorist of "postati" ("became") except after genitive fasting prepositions/phrases ("od posta", "na dan posta")
            if s_low == "posta":
                prev_tok = doc[tok.i - 1].text.lower() if tok.i > 0 else ""
                prev2_tok = doc[tok.i - 2].text.lower() if tok.i > 1 else ""
                is_fasting_gen = (
                    prev_tok in ("od", "bez", "poslije", "prije", "nakon", "tokom", "vrijeme", "radi", "zbog", "kraj")
                    or (prev_tok in ("dan", "dana", "dane", "dani") and prev2_tok in ("na", "u", "za", "od"))
                )
                if is_fasting_gen:
                    spans.append([start, end, "post", "n"])
                else:
                    spans.append([start, end, "postati", "v"])
                continue

            # Fix spaCy bug 2b2: Bosnian "biće" is 3sg fused Future I of "biti" ("will be") except after a neuter sg modifier ("živo biće", "ljudsko biće", "svako biće")
            if s_low == "biće" and lang == "bs":
                prev_tok = doc[tok.i - 1].text.lower() if tok.i > 0 else ""
                prev_m = doc[tok.i - 1].morph if tok.i > 0 else None
                is_creature_n = (
                    prev_tok in ("živo", "ljudsko", "svako", "jedno", "malo", "slabo", "ovakvo", "takvo", "neko", "drugo", "božje", "razumno", "duhovno", "nejako", "nevino", "nesretno", "drago", "svoje", "moje", "tvoje", "njegovo", "kakvo", "čije")
                    or (
                        tok.i > 0
                        and doc[tok.i - 1].pos_ == "ADJ"
                        and "Neut" in prev_m.get("Gender")
                        and "Sing" in prev_m.get("Number")
                    )
                )
                if is_creature_n:
                    spans.append([start, end, "biće", "n", 1])
                else:
                    spans.append([start, end, "biti", "v"])
                continue

            # Fix spaCy bug 2c: "Gospodnji/a/e/...", "Jahvin/a/o/..." possessive adjectives, "pun" (full), "sluzi" (Dat of sluga 'servant', NOT sluz 'mucus'), "crni" (crn, NOT cran), plus Lijepa/Čudan/siti/moji mis-tagged as NOUN
            if s_low in ("gospodnji", "gospodnja", "gospodnje", "gospodnjeg", "gospodnjega", "gospodnjem", "gospodnjemu", "gospodnjoj", "gospodnju", "gospodnjim", "gospodnjima", "gospodnjih", "gospodnjom"):
                is_base = s_low == "gospodnji"
                spans.append([start, end, "gospodnji", "a", 1] if is_base else [start, end, "gospodnji", "a"])
                continue
            if s_low in ("jahvin", "jahvina", "jahvino", "jahvinog", "jahvinoga", "jahvinom", "jahvinome", "jahvinoj", "jahvinu", "jahvinim", "jahvinih", "jahvini", "jahvine"):
                is_base = s_low == "jahvin"
                spans.append([start, end, "jahvin", "a", 1] if is_base else [start, end, "jahvin", "a"])
                continue
            if s_low == "sluzi":
                spans.append([start, end, "sluga", "n"])
                continue
            if s_low in ("crni", "crna", "crno", "crne", "crnog", "crnoga", "crnom", "crnome", "crnoj", "crnu", "crnim", "crnih", "crnima"):
                spans.append([start, end, "crn", "a"])
                continue
            if s_low == "pun" and pos == "NOUN":
                spans.append([start, end, "pun", "a", 1])
                continue
            if pos == "NOUN" and s_low == "moji":
                spans.append([start, end, "moj", "r"])
                continue
            if pos == "NOUN" and s_low in ("lijep", "lijepa", "lijepo", "lijepi", "lijepe", "čudan", "čudna", "čudno", "čudni", "čudne", "sit", "sita", "sito", "siti", "site"):
                base_a = "lijep" if s_low.startswith("lijep") else ("čudan" if s_low.startswith("čud") else "sit")
                spans.append([start, end, base_a, "a", 1] if s_low == base_a else [start, end, base_a, "a"])
                continue

            # Fix spaCy bug 3: unambiguous oblique / 19th-c. Ijekavian pronouns mis-tagged as NOUN/ADJ (tobom, meni, svijem, onijeh...)
            if pos in ("NOUN", "ADJ", "PROPN", "X") and s_low in (
                "tobom", "meni", "tebi", "mnom", "mnome", "sobom",
                "svijem", "svijeh", "onijeh", "onijem", "ovijeh", "ovijem", "tijeh", "tijem",
                "kojijeh", "kojijem", "njegovijem", "njegovijeh", "njenijem", "njenijeh",
                "njihovijem", "njihovijeh", "mojijem", "mojijeh", "tvojijem", "tvojijeh",
                "svojijem", "svojijeh", "našijem", "našijeh", "vašijem", "vašijeh",
            ):
                spans.append([start, end, PRONOUN_LEMMAS[s_low], "r"])
                continue

            # Fix spaCy bug 4: literary Aorists, Imperfects, Bosnian fused Futures & sentence-initial verbs/transgressives mis-tagged as ADJ/NOUN/PROPN/X
            # (e.g. vjerovaše -> ADJ, čuše -> čušiti, govorahu -> NOUN, spašće -> NOUN, uplaših -> ADJ, Znamo/Pokupivši -> PROPN)
            is_mid_propn = (
                surf[0].isupper()
                and pos == "PROPN"
                and tok.i > 0
                and doc[tok.i - 1].text not in (":", "—", "–", "-", '"', "„", "“", "«", "(", ".")
            )
            if pos in ("ADJ", "NOUN", "PROPN", "X") and not is_mid_propn:
                if s_low.endswith(("avši", "ivši", "evši", "uvši")) and len(s_low) >= 6:
                    lem_t = _resolve_verb_lemma(s_low, raw_lem, False, valid_verbs, verb_form_to_lemmas, pass_part_to_lemmas, freq_map)
                    if lem_t:
                        spans.append([start, end, lem_t, "t"])
                        continue
                if s_low in HIGH_FREQ_VERBS and s_low not in singular_nouns:
                    lem = HIGH_FREQ_VERBS[s_low]
                    kind = "t" if s_low.endswith(("ući", "eći", "avši", "ivši", "evši")) else "v"
                    spans.append([start, end, lem, kind])
                    continue
                if (
                    s_low not in singular_nouns
                    and (
                        s_low.endswith(("še", "ahu", "jah", "jaše", "jahu", "osmo", "oste", "oše", "ću", "ćeš", "će", "ćemo", "ćete"))
                        or (
                            raw_lem == s_low
                            and s_low.endswith(("ah", "ih", "uh", "eh", "oh", "je", "nu"))
                            and s_low not in adj_form_to_lemmas
                            and s_low not in noun_form_to_lemmas
                        )
                    )
                ):
                    cands = verb_form_to_lemmas.get(s_low)
                    rescued = (
                        max(cands, key=lambda l: (freq_map.get(l, 0), -len(l)))
                        if cands
                        else _derive_bhs_verb_lemma(s_low, valid_verbs)
                    )
                    if rescued:
                        spans.append([start, end, rescued, "v"])
                        continue

            # 1. Verbal adverbs / Transgressives (-ući / -eći / -ajući / -ujući / -vši; NEVER -ići which are infinitives like podići/stići/dostići!)
            if ("Conv" in vf and not s_low.endswith("ići")) or (pos in ("ADV", "VERB") and s_low.endswith(("ujući", "ajući", "eći", "avši", "ivši", "evši")) and s_low not in ("reći", "leći", "peći", "teći", "seći", "sjeći", "veći", "treći", "pobjeći", "izbjeći", "odreći", "steći", "uteći", "oteći", "nateći", "ispeći", "presjeći", "rasjeći", "zasjeći", "odvući", "navući", "izvući", "povući", "uvući", "pomoći", "moći", "smjeti")):
                lem = _resolve_verb_lemma(s_low, raw_lem, False, valid_verbs, verb_form_to_lemmas, pass_part_to_lemmas, freq_map)
                if lem:
                    spans.append([start, end, lem, "t"])
                continue

            # 2. Passive past participles (Voice=Pass)
            if ("Part" in vf and "Pass" in voice) or (pos == "ADJ" and s_low in pass_part_to_lemmas and raw_lem in valid_verbs):
                lem = _resolve_verb_lemma(s_low, raw_lem, True, valid_verbs, verb_form_to_lemmas, pass_part_to_lemmas, freq_map)
                if lem:
                    spans.append([start, end, lem, "p"])
                continue

            # 3. Finite verbs, auxiliaries, active l-participles, infinitives
            if pos in ("VERB", "AUX"):
                # Never hallucinate non-existent verbs from mid-sentence capitalized proper names (e.g. Luje -> lovati)
                if tok.i > 0 and surf[0].isupper() and raw_lem not in valid_verbs and s_low not in HIGH_FREQ_VERBS and s_low not in verb_form_to_lemmas:
                    continue
                is_inf = "Inf" in vf
                if s_low in ("živim", "živi", "žive"):
                    lem = "živjeti"
                elif s_low == "gori":
                    lem = "gorjeti"
                elif s_low in ("mila", "milo", "mile") and raw_lem == "miti":
                    spans.append([start, end, "mio", "a"])
                    continue
                else:
                    lem = _resolve_verb_lemma(s_low, raw_lem, False, valid_verbs, verb_form_to_lemmas, pass_part_to_lemmas, freq_map)
                if not lem:
                    continue
                is_base = (is_inf and lem == s_low) or (lem == s_low and s_low.endswith(("ti", "ći")))
                spans.append([start, end, lem, "v", 1] if is_base else [start, end, lem, "v"])
                continue

            # 4. Pronouns & pronominal determiners
            if pos in ("PRON", "DET"):
                if s_low == "je" and pos == "AUX":
                    spans.append([start, end, "biti", "v"])
                    continue
                # Disambiguate "ti" (2sg pronoun "you" vs m.pl demonstrative "taj") & "te" (2sg acc clitic vs f.pl/f.gen demonstrative)
                nxt = doc[tok.i + 1] if tok.i + 1 < len(doc) else None
                if s_low == "ti":
                    is_dem_ti = (
                        pos == "DET"
                        and nxt is not None
                        and nxt.pos_ in ("NOUN", "ADJ")
                        and nxt.text.lower() not in BHS_AUX_SET
                        and "Plur" in nxt.morph.get("Number")
                        and "Masc" in nxt.morph.get("Gender")
                    )
                    lem = "taj" if is_dem_ti else "ti"
                elif s_low == "te":
                    is_dem_te = (
                        pos == "DET"
                        and nxt is not None
                        and nxt.pos_ in ("NOUN", "ADJ")
                        and nxt.text.lower() not in BHS_AUX_SET
                        and ("Fem" in nxt.morph.get("Gender") or "Plur" in nxt.morph.get("Number"))
                    )
                    lem = "taj" if is_dem_te else "ti"
                elif s_low == "mi":
                    # Nominative plural "mi" ("we") when clause-initial or followed by 1pl verb/aux, else dative of "ja" ("to me")
                    after_mi = doc.text[end : end + 35].lower()
                    before_mi = doc.text[:start].strip().lower()
                    is_nom_we = (
                        (start == 0 or before_mi.endswith((",", ".", "!", "?", ";", ":", "—", "–", "-", "i", "a", "ali", "da", "jer", "kad", "ako")))
                        and bool(re.search(r"\b(?:smo|nismo|jesmo|ćemo|nećemo|bismo|možemo|imamo|nemamo|hoćemo|znamo|vidimo|idemo)\b", after_mi))
                    )
                    lem = "mi" if is_nom_we else "ja"
                elif s_low == "koga":
                    lem = "ko" if lang == "bs" else "tko"
                elif s_low == "nikoga":
                    lem = "niko" if lang == "bs" else "nitko"
                elif s_low in ("čega", "čemu", "čim", "čime"):
                    lem = "šta" if lang == "bs" else "što"
                else:
                    lem = PRONOUN_LEMMAS.get(s_low) or (raw_lem if raw_lem in PRONOUN_LEMMAS else "")
                if lem:
                    is_base = lem == s_low
                    spans.append([start, end, lem, "r", 1] if is_base else [start, end, lem, "r"])
                continue

            # 5. Adjectives
            if pos == "ADJ":
                if len(s_low) < 2:
                    continue
                if s_low in adj_form_to_lemmas:
                    cands = adj_form_to_lemmas[s_low]
                    lem = raw_lem if raw_lem in cands else max(cands, key=lambda l: (freq_map.get(l, 0), -len(l)))
                else:
                    lem = raw_lem
                if not BHS_WORD_RE.match(lem) or len(lem) < 2:
                    continue
                is_base = lem == s_low
                spans.append([start, end, lem, "a", 1] if is_base else [start, end, lem, "a"])
                continue

            # 6. Nouns (non-proper)
            if pos == "NOUN":
                if len(s_low) < 2:
                    continue
                if s_low in singular_nouns and ("Nom" in tok.morph.get("Case") and "Sing" in tok.morph.get("Number")):
                    lem = s_low
                elif s_low in noun_form_to_lemmas and s_low not in singular_nouns:
                    cands = noun_form_to_lemmas[s_low]
                    lem = raw_lem if raw_lem in cands else max(cands, key=lambda l: (freq_map.get(l, 0), -len(l)))
                elif raw_lem in singular_nouns:
                    lem = raw_lem
                elif s_low in noun_form_to_lemmas:
                    cands = noun_form_to_lemmas[s_low]
                    lem = raw_lem if raw_lem in cands else max(cands, key=lambda l: (freq_map.get(l, 0), -len(l)))
                else:
                    # Handle regional Bosnian/Croatian -a fem nouns declined -u/-e/-i/-om (e.g. kahvu -> kahva)
                    lem = raw_lem
                    if lem == s_low and len(s_low) >= 4 and s_low.endswith(("u", "e", "i")):
                        cand_a = s_low[:-1] + "a"
                        if cand_a in singular_nouns:
                            lem = cand_a
                if not BHS_WORD_RE.match(lem) or len(lem) < 2:
                    continue
                is_base = lem == s_low
                spans.append([start, end, lem, "n", 1] if is_base else [start, end, lem, "n"])

        all_spans.append(spans)
    return all_spans


# ─── Local GPU South Slavic -> English Translator (opus-mt-tc-big-zls-en) ────

_MARIAN = None


def get_marian_zls_en():
    global _MARIAN
    if _MARIAN is not None:
        return _MARIAN
    import torch
    from transformers import MarianMTModel, MarianTokenizer

    model_name = "Helsinki-NLP/opus-mt-tc-big-zls-en"
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = MarianTokenizer.from_pretrained(model_name)
    mod = MarianMTModel.from_pretrained(model_name)
    mod = (mod.half() if device == "cuda" else mod).to(device).eval()
    _MARIAN = (tok, mod, device)
    return _MARIAN


def translate_bhs_list(texts: List[str], batch_size: int = 80) -> List[str]:
    if not texts:
        return []
    import torch

    tok, mod, device = get_marian_zls_en()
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


# ─── Sentence Splitter & Glossary Writer ─────────────────────────────────────

BHS_ABBREV_RE = re.compile(
    r"\b(?:g|gdje|gosp|gđa|gđica|dr|prof|sv|tj|npr|itd|str|br|ul|sl|v|gl|st|god|st|sv|n|o|p|pr|I|II|III|IV|V|VI|VII|VIII|IX|X|[A-ZČĆĐŠŽ])\.$"
)


def split_bhs_sentences(paragraph: str) -> List[str]:
    text = normalize_bhs_text(paragraph)
    if not text:
        return []
    out: List[str] = []
    start = 0
    for m in re.finditer(r"([.!?…]+[\u00bb\u201d\"'\)\]]*)\s+(?=[A-ZČĆĐŠŽ«„\"'—–-])", text):
        cand = text[start : m.end(1)].strip()
        if BHS_ABBREV_RE.search(cand):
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


def is_valid_quiz_sentence(s: str) -> bool:
    if not (20 <= len(s) <= 340) or len(s.split()) < 4:
        return False
    if s.lstrip().startswith("* [") or any(tok in s for tok in ("|", "{{", "}}", "[[", "]]", "http://", "https://", "www.")):
        return False
    alphas = sum(c.isalpha() for c in s)
    if alphas < 14:
        return False
    uppers = sum(c.isupper() for c in s)
    if uppers / alphas > 0.45:
        return False
    return True


def write_corpus_glossary(out_dir: Path, lemmas: Set[str], lang: str) -> None:
    gloss_map = get_bhs_resources(lang)[8]
    gl: Dict[str, str] = {}
    for lem in sorted(lemmas):
        if lem in gloss_map:
            gl[lem] = gloss_map[lem]
        for k in ("v", "n", "a", "r"):
            pk = f"{lem}|{k}"
            if pk in gloss_map and gloss_map[pk] != gl.get(lem):
                gl[pk] = gloss_map[pk]
    (out_dir / "glossary.json").write_text(
        json.dumps(gl, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


# ─── 1. Build Bibles (hr-bible-cro & bs-bible-dk1867) ────────────────────────

def build_bhs_bible(
    lang: str,
    corpus_id: str,
    src_json: Path,
    title: str,
    subtitle: str,
    translation_source: str,
    books_meta: List[Tuple[str, str, str]],
    transliterate_cyr: bool = False,
) -> None:
    t0 = time.time()
    out_dir = DATA_DIR / corpus_id
    chunks_dir = out_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    for p in chunks_dir.glob("*.json"):
        p.unlink()

    print(f"Building [{corpus_id}] ({title})...", flush=True)
    src = json.loads(src_json.read_text(encoding="utf-8"))
    bsb = json.loads(BSB_PATH.read_text(encoding="utf-8"))
    assert len(src["books"]) == 66 and len(bsb["books"]) == 66

    bsb_ch_map: Dict[Tuple[int, int], Dict[int, str]] = {}
    for bi, b in enumerate(bsb["books"]):
        for ch in b["chapters"]:
            bsb_ch_map[(bi, int(ch["chapter"]))] = {
                int(v["verse"]): " ".join(v["text"].strip().split())
                for v in ch["verses"]
            }

    cache_path = RAW_DIR / f"translations_{corpus_id}.json"
    tr_cache: Dict[str, str] = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    flat_items: List[Tuple[int, int, int, str, str, Optional[str]]] = []
    need_mt: List[Tuple[str, str]] = []

    for bi, b in enumerate(src["books"]):
        book_id = books_meta[bi][0]
        for ch in b["chapters"]:
            ci = int(ch["chapter"])
            verses = ch["verses"]
            bsb_vs = bsb_ch_map.get((bi, ci), {})
            aligned = len(verses) == len(bsb_vs) and all(int(v["verse"]) in bsb_vs for v in verses)
            for v in verses:
                vi = int(v["verse"])
                txt = normalize_bhs_text(cyr_to_lat(v["text"]) if transliterate_cyr else v["text"])
                if not txt:
                    continue
                key = f"{book_id}:{ci}:{vi}"
                if aligned:
                    en_txt = bsb_vs[vi]
                elif key in tr_cache:
                    en_txt = tr_cache[key]
                else:
                    en_txt = None
                    need_mt.append((key, txt))
                flat_items.append((bi, ci, vi, key, txt, en_txt))

    if need_mt:
        print(f"  Translating {len(need_mt):,} verse-offset {lang} Bible verses on GPU...", flush=True)
        mt_out = translate_bhs_list([x[1] for x in need_mt])
        for (key, _), en in zip(need_mt, mt_out):
            tr_cache[key] = en
        cache_path.write_text(json.dumps(tr_cache, ensure_ascii=False), encoding="utf-8")

    print(f"  Tagging {len(flat_items):,} {lang} Bible verses...", flush=True)
    all_spans = tag_bhs_sentences([x[4] for x in flat_items], lang)

    by_book: List[List[dict]] = [[] for _ in range(66)]
    all_lemmas: Set[str] = set()
    total_verses = 0
    quiz_verses = 0
    total_verbs = 0

    for (bi, ci, vi, key, orig_txt, en_opt), spans in zip(flat_items, all_spans):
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
        by_book[bi].append({"c": ci, "v": vi, "o": orig_txt, "t": en_txt, "m": spans})

    books_manifest = []
    for bi, (bid, native_name, en_name) in enumerate(books_meta):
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
        "id": corpus_id,
        "language": lang,
        "title": title,
        "subtitle": subtitle,
        "translationSource": translation_source,
        "unit": "verse",
        "totalVerses": total_verses,
        "quizVerses": quiz_verses,
        "totalVerbs": total_verbs,
        "books": books_manifest,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    write_corpus_glossary(out_dir, all_lemmas, lang)
    print(f"  [OK] {corpus_id}: {quiz_verses:,} quiz verses, {total_verbs:,} verbs ({time.time() - t0:.1f}s)", flush=True)


# ─── 2. Build Classic Croatian & Bosnian Books ───────────────────────────────

BHS_BOOK_SPECS = [
    # Croatian (9 books)
    ("hr", "hr-brlic-hlapic", "Čudnovate zgode šegrta Hlapića", "The Brave Adventures of Lapitch", "Ivana Brlić-Mažuranić", "HLAPIĆ", "hr_brlic_hlapic.json"),
    ("hr", "hr-brlic-price", "Priče iz davnine", "Croatian Tales of Long Ago", "Ivana Brlić-Mažuranić", "PRIČE", "hr_brlic_price.json"),
    ("hr", "hr-senoa-zlato", "Zlatarevo zlato", "The Goldsmith's Gold", "August Šenoa", "ŠENOA", "hr_senoa_zlato.json"),
    ("hr", "hr-senoa-buna", "Seljačka buna", "The Peasants' Revolt", "August Šenoa", "ŠENOA", "hr_senoa_buna.json"),
    ("hr", "hr-senoa-lovro", "Prijan Lovro", "Friend Lovro", "August Šenoa", "ŠENOA", "hr_senoa_lovro.json"),
    ("hr", "hr-kovacic-registratura", "U registraturi", "In the Registry", "Ante Kovačić", "KOVAČIĆ", "hr_kovacic_registratura.json"),
    ("hr", "hr-novak-stipancici", "Posljednji Stipančići", "The Last Stipančići", "Vjenceslav Novak", "NOVAK", "hr_novak_stipancici.json"),
    ("hr", "hr-kozarac-tena", "Tena i Mrtvi kapitali", "Tena & Dead Capitals", "Josip Kozarac", "KOZARAC", "hr_kozarac_tena.json"),
    ("hr", "hr-simunovic-alkar", "Alkar", "Alkar", "Dinko Šimunović", "ŠIMUNOVIĆ", "hr_simunovic_alkar.json"),
    # Bosnian (6 books)
    ("bs", "bs-osmanaziz-beznade", "Bez nade", "Without Hope", "Osman-Aziz", "OSMAN-AZIZ", "bs_osmanaziz_beznade.json"),
    ("bs", "bs-corovic-mostar", "Đul-begova Zejna i priče iz Mostara", "Đul-beg's Zejna & Mostar Tales", "Svetozar Ćorović", "ĆOROVIĆ", "bs_corovic_mostar.json"),
    ("bs", "bs-corovic-pripovijetke", "Hercegovačke pripovijetke", "Herzegovinian Stories", "Svetozar Ćorović", "ĆOROVIĆ", "bs_corovic_pripovijetke.json"),
    ("bs", "bs-corovic-mahmutbeg", "Mahmut-beg i priče iz mahale", "Mahmut-beg & Mahala Tales", "Svetozar Ćorović", "ĆOROVIĆ", "bs_corovic_mahmutbeg.json"),
    ("bs", "bs-kocic-planine", "S planine i ispod planine", "From the Mountain and Below", "Petar Kočić", "KOČIĆ", "bs_kocic_planine.json"),
    ("bs", "bs-kocic-jazavac", "Jazavac pred sudom i Simeun Đak", "The Badger on Trial & Simeun Đak", "Petar Kočić", "KOČIĆ", "bs_kocic_jazavac.json"),
]


def build_bhs_book(
    lang: str,
    corpus_id: str,
    title: str,
    en_title: str,
    author: str,
    short_label: str,
    filename: str,
) -> None:
    t0 = time.time()
    src_path = RAW_DIR / "books" / "bhs" / filename
    if not src_path.exists():
        print(f"  [SKIP] missing {src_path}", flush=True)
        return

    print(f"Building [{corpus_id}] ({title})...", flush=True)
    raw_chs = json.loads(src_path.read_text(encoding="utf-8"))

    # Extract clean single sentences per chapter; split giant chapters (> 350 sentences) for snappy lazy chunks
    chapters: List[Tuple[str, List[str]]] = []
    for ch in raw_chs:
        ch_title = ch["title"]
        sents: List[str] = []
        for p in ch["paragraphs"]:
            for s in split_bhs_sentences(p):
                if is_valid_quiz_sentence(s):
                    sents.append(s)
        if not sents:
            continue
        if len(sents) > 350:
            step = 200
            for k in range(0, len(sents), step):
                part = sents[k : k + step]
                if len(part) >= 8:
                    chapters.append((f"{ch_title} ({k // step + 1})", part))
        else:
            chapters.append((ch_title, sents))

    flat: List[Tuple[int, int, str, str, str]] = []
    for ci, (_, sents) in enumerate(chapters, start=1):
        for si, s in enumerate(sents, start=1):
            hkey = "h:" + hashlib.sha1(s.encode("utf-8")).hexdigest()[:16]
            lkey = f"ch{ci}:{si}"
            flat.append((ci, si, hkey, lkey, s))

    print(f"  Extracted {len(chapters)} chapters, {len(flat):,} sentences", flush=True)

    cache_path = RAW_DIR / f"translations_{corpus_id}.json"
    tr_cache: Dict[str, str] = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    # Safely migrate legacy ch{ci}:{si} keys to content-hash keys ONLY when chapter sentence count matches 1-to-1
    ch_counts = {ci: len(sents) for ci, (_, sents) in enumerate(chapters, start=1)}
    legacy_ch_counts: Dict[int, int] = {}
    for k in tr_cache:
        if k.startswith("ch") and ":" in k:
            try:
                c_num, s_num = k[2:].split(":", 1)
                c_i, s_i = int(c_num), int(s_num)
                if s_i > legacy_ch_counts.get(c_i, 0):
                    legacy_ch_counts[c_i] = s_i
            except ValueError:
                pass

    migrated = False
    need_mt: List[Tuple[str, str]] = []
    seen_need: Set[str] = set()
    for ci, si, hkey, lkey, txt in flat:
        if hkey in tr_cache:
            continue
        if lkey in tr_cache and legacy_ch_counts.get(ci) == ch_counts.get(ci):
            tr_cache[hkey] = tr_cache[lkey]
            migrated = True
        elif hkey not in seen_need:
            seen_need.add(hkey)
            need_mt.append((hkey, txt))

    if need_mt:
        print(f"  Translating {len(need_mt):,} uncached sentences on GPU...", flush=True)
        mt_out = translate_bhs_list([x[1] for x in need_mt])
        for (hkey, _), en in zip(need_mt, mt_out):
            tr_cache[hkey] = en
        cache_path.write_text(json.dumps(tr_cache, ensure_ascii=False), encoding="utf-8")
    elif migrated:
        cache_path.write_text(json.dumps(tr_cache, ensure_ascii=False), encoding="utf-8")

    all_spans = tag_bhs_sentences([x[4] for x in flat], lang)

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

    for (ci, si, hkey, _lkey, orig_txt), spans in zip(flat, all_spans):
        en_txt = tr_cache.get(hkey, "")
        if not en_txt:
            continue
        total_verses += 1
        if spans:
            quiz_verses += 1
            for sp in spans:
                all_lemmas.add(sp[2])
                if sp[3] == "v":
                    total_verbs += 1
        by_ch.setdefault(ci, []).append({"c": ci, "v": si, "o": orig_txt, "t": en_txt, "m": spans})

    books_manifest = []
    for idx, (ci, entries) in enumerate(sorted(by_ch.items())):
        ch_title = chapters[ci - 1][0]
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
        "language": lang,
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
    write_corpus_glossary(out_dir, all_lemmas, lang)
    print(f"  [OK] {corpus_id}: {quiz_verses:,} quiz sentences, {total_verbs:,} verbs ({time.time() - t0:.1f}s)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", help="Optional corpus IDs to build")
    parser.add_argument("--test-tag", action="store_true", help="Quickly test tagger on sample Croatian & Bosnian sentences")
    args = parser.parse_args()

    if args.test_tag:
        for lang, s in [
            ("hr", 'Jahve, Bog, reče ženi: "Što si to učinila?" "Zmija me prevarila pa sam jela", odgovori žena.'),
            ("bs", "A Gospod Bog reče ženi: zašto si to učinila? A žena odgovori: zmija me prevari, te jedoh."),
            ("hr", "Pisat ću pismo radeći polako, a rekavši to otišao je u kuću koja je bila otvorena."),
            ("bs", "Šta ćeš raditi sutra kad dođeš u Sarajevo i popiješ kahvu?"),
        ]:
            sp = tag_bhs_sentences([s], lang)[0]
            print(f"[{lang}] {s}")
            print("  ->", [(s[x[0]:x[1]], x[2], x[3], x[4] if len(x) > 4 else 0) for x in sp])
        return

    wanted = set(args.only) if args.only else None

    if wanted is None or "hr-bible-cro" in wanted:
        build_bhs_bible(
            "hr",
            "hr-bible-cro",
            RAW_DIR / "hr_bible_croatia.json",
            "Biblija (Hrvatski)",
            "Hrvatska Biblija · Berean Standard Bible",
            "BSB / HR → EN",
            BOOKS_HR,
            transliterate_cyr=False,
        )
    if wanted is None or "bs-bible-dk1867" in wanted:
        build_bhs_bible(
            "bs",
            "bs-bible-dk1867",
            RAW_DIR / "bs_bible_dk1867.json",
            "Biblija (Daničić–Karadžić, ijekavski)",
            "Daničić–Karadžić (1867, ijekavski) · Berean Standard Bible",
            "BSB / DK1867 → EN",
            BOOKS_BS,
            transliterate_cyr=True,
        )
    for spec in BHS_BOOK_SPECS:
        if wanted is None or spec[1] in wanted:
            build_bhs_book(*spec)


if __name__ == "__main__":
    main()
