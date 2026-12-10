"""
Deterministic, idempotent corpus & glossary polish pass for VERBA across
German (de), Czech (cs), Polish (pl), and Spanish (es).

Fixes verified tagging, lemmatization, and POS-homograph gloss issues without
re-translating cached corpora:
  - German: POS-specific homograph glosses (sein|r 'his, its', ihr|r, ein|d, Laut|n),
            pflegen gloss, separable zu-infinitive lemma normalization (vorzulesen -> vorlesen),
            separable past participle kind='p' (angezündet -> anzünden), Robinson quote cleanup.
  - Czech:  obyčej gloss ('custom, habit', not 'face'), duši -> duše ('soul', not duch),
            archaic -ti infinitives mis-tagged as nouns -> verbs, pan gloss.
  - Polish: pan ('Mr., sir; lord'), duży ('big, large'), mały ('small, little'), odeprzeć glosses.
  - Spanish: 'la porta' (noun, not verb portar), risueña -> risueño (adj), haber & encarnado glosses,
             Ecclesiastes 11:1 missed imperative 'Echa'.
"""

from __future__ import annotations

import glob
import json
import re
from pathlib import Path
from typing import Dict, Set

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "public" / "data"
RAW_DIR = ROOT / "raw_data"

DE_SEP_PREFIXES = sorted(
    [
        "zusammen", "entgegen", "hinunter", "herunter", "hinüber", "herüber",
        "zurück", "voraus", "vorbei", "vorher", "hinweg", "hervor", "herbei",
        "heraus", "hinaus", "herein", "hinein", "herauf", "hinauf", "nieder",
        "weiter", "wieder", "empor", "herab", "heran", "hinab", "hinzu",
        "beisammen", "dazwischen", "gegenüber", "darüber", "darunter", "dagegen",
        "daneben", "entlang", "überein", "vorüber", "zurecht", "zuwider",
        "dabei", "dafür", "daher", "dahin", "daran", "darauf", "daraus",
        "darin", "darum", "davon", "davor", "dazu", "durch", "gegen", "gleich",
        "offen", "preis", "recht", "sicher", "stand", "still", "umher", "umhin",
        "voran", "vorauf", "zuvor", "statt", "unter", "wider", "über", "fort",
        "nach", "teil", "fehl", "fern", "fest", "frei", "heim", "hoch", "inne",
        "klar", "kurz", "leer", "lieb", "rein", "rund", "voll", "wach", "wahr",
        "warm", "weis", "weit", "wohl", "aus", "auf", "bei", "dar", "ein",
        "her", "hin", "los", "mit", "tot", "vor", "weg", "ab", "an", "um", "zu",
    ],
    key=len,
    reverse=True,
)


def load_de_valid_verbs() -> Set[str]:
    verbs: Set[str] = set()
    de_lex = RAW_DIR / "lexicons" / "de.json"
    if de_lex.exists():
        raw = json.loads(de_lex.read_text(encoding="utf-8"))
        for k in raw:
            if k.endswith("|v"):
                verbs.add(k.split("|", 1)[0].lower())
    um = RAW_DIR / "unimorph" / "deu.tsv"
    if um.exists():
        with open(um, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\r\n").split("\t")
                if len(p) >= 3 and p[2].startswith("V"):
                    verbs.add(p[0].lower())
    return verbs


def strip_de_zu_infinitive(word_low: str, valid_verbs: Set[str]) -> str | None:
    if not word_low.endswith(("en", "ern", "eln", "tun", "sein")):
        return None
    for pref in DE_SEP_PREFIXES:
        marker = pref + "zu"
        if word_low.startswith(marker):
            rest = word_low[len(marker):]
            if len(rest) >= 3 and rest.endswith(("en", "ern", "eln", "tun", "sein")):
                cand = pref + rest
                if cand in valid_verbs or rest in valid_verbs:
                    return cand
    return None


def is_de_sep_past_participle(surf_low: str, lem_low: str) -> bool:
    if surf_low == lem_low:
        return False
    for pref in DE_SEP_PREFIXES:
        marker = pref + "ge"
        if surf_low.startswith(marker) and lem_low.startswith(pref):
            rest_s = surf_low[len(marker):]
            if len(rest_s) >= 3 and rest_s.endswith(("t", "en")):
                return True
    return False


def polish_de() -> None:
    valid_verbs = load_de_valid_verbs()
    zu_fixed = 0
    pp_fixed = 0
    quote_fixed = 0

    de_gloss_overrides: Dict[str, str] = {
        "sein|r": "his, its",
        "sein|v": "to be",
        "ihr|r": "you (pl.); her, their",
        "ein|d": "a, an; one",
        "ein|r": "one, a",
        "Laut|n": "sound, tone",
        "laut|n": "sound, tone",
        "laut|a": "loud",
        "alt|a": "old",
        "gut|a": "good",
        "Gut|n": "goods, property, estate",
        "Recht|n": "right, law, justice",
        "recht|a": "right, proper",
        "Weide": "pasture, meadow; willow",
        "anlegen": "to lay out; to dock, land; to put on",
        "pflegen": "to care for; to be accustomed to",
        "pflegen|v": "to care for; to be accustomed to",
        "aufhalten": "to hold up, restrain; to stay",
        "reden": "to speak, talk",
        "halten": "to hold, keep, stop",
        "leugnen": "to deny",
        "erkennen": "to recognize, perceive, realize",
        "davonlaufen": "to run away",
        "vollkommen": "perfect, complete",
        "Bande": "band, gang; bonds",
    }
    de_verse_prefix_re = re.compile(r"^\(\d+-\d+\)\s+")
    pref_stripped = 0
    thun_fixed = 0
    cmp_fixed = 0

    for mf in sorted(glob.glob(str(DATA_DIR / "de-*" / "manifest.json"))):
        cdir = Path(mf).parent
        m = json.loads(Path(mf).read_text(encoding="utf-8"))
        g_path = cdir / "glossary.json"
        glossary: Dict[str, str] = json.loads(g_path.read_text(encoding="utf-8"))
        # Strip any blanket Wiktionary POS keys that shadowed clean flat glosses
        glossary = {k: v for k, v in glossary.items() if "|" not in k or k in de_gloss_overrides}

        for b in m["books"]:
            cp = cdir / b["chunkFile"]
            entries = json.loads(cp.read_text(encoding="utf-8"))
            dirty = False
            for e in entries:
                if m["id"] == "de-bible-sch1951":
                    pm = de_verse_prefix_re.match(e["o"])
                    if pm:
                        shift = pm.end()
                        e["o"] = e["o"][shift:]
                        e["t"] = de_verse_prefix_re.sub("", e["t"])
                        new_m = []
                        for sp in e["m"]:
                            if sp[0] >= shift:
                                sp[0] -= shift
                                sp[1] -= shift
                                new_m.append(sp)
                        e["m"] = new_m
                        pref_stripped += 1
                        dirty = True
                if m["id"] == "de-defoe-robinson" and b["id"] == "ch28" and e["v"] == 185 and ">O!<" in e["t"]:
                    e["t"] = e["t"].replace(">O!<", '"O!"')
                    quote_fixed += 1
                    dirty = True
                o = e["o"]
                for sp in e["m"]:
                    s, en, lem = sp[0], sp[1], sp[2]
                    k = sp[3] if len(sp) > 3 else "v"
                    surf_low = o[s:en].lower()
                    if k == "n" and surf_low == "thun":
                        sp[3] = "v"
                        if len(sp) > 4:
                            sp[4] = 1
                        else:
                            sp.append(1)
                        thun_fixed += 1
                        dirty = True
                    elif k == "a" and lem.lower() == "vollkommener":
                        sp[2] = "vollkommen"
                        cmp_fixed += 1
                        dirty = True
                    elif k == "a" and lem.lower() == "verherrlich" and surf_low == "verherrliche":
                        sp[2] = "verherrlichen"
                        sp[3] = "v"
                        dirty = True
                    elif k == "v" and lem.lower() == "rauchten" and surf_low == "rauchten":
                        sp[2] = "rauchen"
                        dirty = True
                    elif k == "v" and lem.lower() == "beschäftigten" and surf_low == "beschäftigten":
                        sp[2] = "beschäftigen"
                        dirty = True
                    elif k == "v" and surf_low == "tut" and len(sp) > 5 and sp[5] == "2p":
                        prev_ctx = o[:s].lower()
                        if "ihr " not in prev_ctx[-25:]:
                            del sp[5:]
                            dirty = True
                    elif k == "v":
                        if surf_low == lem.lower():
                            stripped = strip_de_zu_infinitive(surf_low, valid_verbs)
                            if stripped and stripped != lem.lower():
                                old_g = glossary.get(lem) or glossary.get(lem.lower())
                                sp[2] = stripped
                                if len(sp) > 4:
                                    sp[4] = 0
                                if old_g and stripped not in glossary:
                                    glossary[stripped] = old_g
                                zu_fixed += 1
                                dirty = True
                        elif is_de_sep_past_participle(surf_low, lem.lower()):
                            sp[3] = "p"
                            pp_fixed += 1
                            dirty = True
            if dirty:
                cp.write_text(json.dumps(entries, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        for k_g, v_g in de_gloss_overrides.items():
            glossary[k_g] = v_g
        g_path.write_text(json.dumps(glossary, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(f"  [de] Fixed {pref_stripped:,} verse prefixes, {zu_fixed:,} zu-infinitives, {pp_fixed:,} sep participles, {thun_fixed} thun, {cmp_fixed} cmp, {quote_fixed} quotes")


def polish_cs() -> None:
    dusi_fixed = 0
    inf_fixed = 0
    ud_fixed = 0
    cs_gloss_overrides: Dict[str, str] = {
        "obyčej": "custom, habit, practice",
        "duše": "soul",
        "pan": "Mr., sir; lord, master",
        "úd": "member, limb (of the body)",
        "list": "letter, epistle; leaf, sheet",
        "odbyt": "sales, demand, market; dismissal",
        "ostříhat": "to observe, keep, guard; to shear",
        "posilnit": "to strengthen, fortify",
        "stát|n": "state, country",
        "stát|v": "to stand; to cost; to happen (se)",
        "moc|n": "power, might",
    }

    for mf in sorted(glob.glob(str(DATA_DIR / "cs-*" / "manifest.json"))):
        cdir = Path(mf).parent
        m = json.loads(Path(mf).read_text(encoding="utf-8"))
        g_path = cdir / "glossary.json"
        glossary: Dict[str, str] = json.loads(g_path.read_text(encoding="utf-8"))
        glossary = {k: v for k, v in glossary.items() if "|" not in k or k in cs_gloss_overrides}

        for b in m["books"]:
            cp = cdir / b["chunkFile"]
            entries = json.loads(cp.read_text(encoding="utf-8"))
            dirty = False
            for e in entries:
                if e["o"].startswith("+ "):
                    e["o"] = e["o"][2:]
                    e["m"] = [[sp[0] - 2, sp[1] - 2, *sp[2:]] for sp in e["m"] if sp[0] >= 2]
                    dirty = True
                o = e["o"]
                if m["id"] == "es-bible-rv1909":
                    # Drop proper name "Harán" mis-tagged as 3pl future of "hacer"
                    before_len = len(e["m"])
                    e["m"] = [
                        sp for sp in e["m"]
                        if not (o[sp[0]:sp[1]] == "Harán" and sp[2] == "hacer" and sp[0] > 0)
                    ]
                    if len(e["m"]) != before_len:
                        dirty = True
                for sp in e["m"]:
                    s, en, lem = sp[0], sp[1], sp[2]
                    k = sp[3] if len(sp) > 3 else "v"
                    surf_low = o[s:en].lower()
                    # Fix "duši" (soul) wrongly lemmatized to "duch" (spirit)
                    if k == "n" and lem == "duch" and surf_low in ("duši", "duše", "duší", "dušemi", "duších", "duším"):
                        sp[2] = "duše"
                        dusi_fixed += 1
                        dirty = True
                    # Fix archaic biblical pl "údové" wrongly lemmatized as adj "údový"
                    elif k == "a" and lem == "údový" and surf_low == "údové":
                        sp[2] = "úd"
                        sp[3] = "n"
                        ud_fixed += 1
                        dirty = True
                    # Fix archaic 2sg imperative "posilň" mis-tagged as noun
                    elif k == "n" and surf_low == "posilň":
                        sp[2] = "posilnit"
                        sp[3] = "v"
                        del sp[4:]
                        sp.extend([0, "2s"])
                        inf_fixed += 1
                        dirty = True
                    # Fix Czech demonstrative "ty" (ten) wrongly given 2s pronoun cue
                    elif k == "r" and lem == "ten" and surf_low == "ty" and len(sp) > 5 and sp[5] == "2s":
                        del sp[5:]
                        dirty = True
                    # Fix archaic -ti infinitives mis-tagged as nouns (obřezovati, plésati, přisahati...)
                    elif (
                        k == "n"
                        and surf_low.endswith(("ati", "iti", "ěti", "eti", "uti", "yti", "ýti"))
                        and surf_low != "niti"
                        and surf_low[:-1] == lem.lower()
                    ):
                        sp[3] = "v"
                        if len(sp) > 4:
                            sp[4] = 1
                        else:
                            sp.append(1)
                        inf_fixed += 1
                        dirty = True
            if dirty:
                cp.write_text(json.dumps(entries, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        for k_g, v_g in cs_gloss_overrides.items():
            glossary[k_g] = v_g
        g_path.write_text(json.dumps(glossary, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(f"  [cs] Fixed {dusi_fixed:,} duši->duše, {ud_fixed} údové->úd, {inf_fixed:,} archaic -ti infinitives, and glosses")


def polish_pl() -> None:
    krew_fixed = 0
    potwor_fixed = 0
    nim_fixed = 0
    pl_preps_before_nim = {"z", "ze", "przed", "przede", "nad", "nade", "pod", "pode", "za", "między", "pomiędzy", "o", "w", "we", "po", "na", "przy", "ku", "przeciw", "przeciwko", "wbrew"}
    pl_gloss_overrides: Dict[str, str] = {
        "pan": "Mr., sir; lord, master",
        "duży": "big, large, great",
        "mały": "small, little",
        "wielki": "great, big, large",
        "odeprzeć": "to reply, retort; to repel, ward off",
        "stać": "to stand; to become, happen (się)",
        "zajść": "to happen, occur; to drop by; to set",
        "zawodzić": "to wail, lament; to fail, disappoint",
        "krew": "blood",
        "potwór": "monster",
        "moc|n": "power, might",
    }
    for mf in sorted(glob.glob(str(DATA_DIR / "pl-*" / "manifest.json"))):
        cdir = Path(mf).parent
        m = json.loads(Path(mf).read_text(encoding="utf-8"))
        g_path = cdir / "glossary.json"
        glossary: Dict[str, str] = json.loads(g_path.read_text(encoding="utf-8"))
        glossary = {k: v for k, v in glossary.items() if "|" not in k or k in pl_gloss_overrides}
        for b in m["books"]:
            cp = cdir / b["chunkFile"]
            entries = json.loads(cp.read_text(encoding="utf-8"))
            dirty = False
            for e in entries:
                if e["o"].startswith("+ "):
                    e["o"] = e["o"][2:]
                    e["m"] = [[sp[0] - 2, sp[1] - 2, *sp[2:]] for sp in e["m"] if sp[0] >= 2]
                    dirty = True
                o = e["o"]
                if m["id"] == "es-bible-rv1909":
                    # Drop proper name "Harán" mis-tagged as 3pl future of "hacer"
                    before_len = len(e["m"])
                    e["m"] = [
                        sp for sp in e["m"]
                        if not (o[sp[0]:sp[1]] == "Harán" and sp[2] == "hacer" and sp[0] > 0)
                    ]
                    if len(e["m"]) != before_len:
                        dirty = True
                new_m = []
                for sp in e["m"]:
                    surf_low = o[sp[0]:sp[1]].lower()
                    if sp[2] == "krewa" and surf_low in ("krew", "krwi", "krwią"):
                        sp[2] = "krew"
                        if len(sp) > 4:
                            sp[4] = 1 if surf_low == "krew" else 0
                        krew_fixed += 1
                        dirty = True
                    elif sp[2] == "potwora" and surf_low in ("potwór", "potwora", "potworowi", "potworem", "potworze", "potwory", "potworów", "potworom", "potworami", "potworach"):
                        sp[2] = "potwór"
                        if len(sp) > 4:
                            sp[4] = 1 if surf_low == "potwór" else 0
                        potwor_fixed += 1
                        dirty = True
                    elif sp[2] == "kapitana" and surf_low == "kapitan":
                        sp[2] = "kapitan"
                        if len(sp) > 4:
                            sp[4] = 1
                        dirty = True
                    elif sp[2] == "żyto" and surf_low == "życie":
                        sp[2] = "życie"
                        if len(sp) > 4:
                            sp[4] = 1
                        dirty = True
                    elif sp[2] == "namiota" and surf_low == "namiot":
                        sp[2] = "namiot"
                        if len(sp) > 4:
                            sp[4] = 1
                        dirty = True
                    elif sp[2] == "dzienia" and surf_low == "dzień":
                        sp[2] = "dzień"
                        if len(sp) > 4:
                            sp[4] = 1
                        dirty = True
                    elif surf_low == "nim" and sp[2] == "on" and sp[3] == "r":
                        prev = o[:sp[0]].strip().split()[-1].lower().strip(",.;:!?—–-\"„»«()") if o[:sp[0]].strip() else ""
                        if prev not in pl_preps_before_nim:
                            nim_fixed += 1
                            dirty = True
                            continue
                    new_m.append(sp)
                if len(new_m) != len(e["m"]):
                    e["m"] = new_m
            if dirty:
                cp.write_text(json.dumps(entries, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        for k_g, v_g in pl_gloss_overrides.items():
            if k_g in glossary or k_g in ("krew", "potwór", "moc|n"):
                glossary[k_g] = v_g
        g_path.write_text(json.dumps(glossary, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  [pl] Fixed {krew_fixed} krewa->krew, {potwor_fixed} potwora->potwór, {nim_fixed} conjunction nim, and glosses across 11 corpora")


def load_es_valid_verbs() -> tuple[Dict[str, str], Dict[str, str]]:
    """Map Spanish preterite 3sg (-ó/-ió) & future subjunctive (-ares/-ieres) to valid infinitives, plus glosses."""
    verbs: Set[str] = set()
    form_to_lem: Dict[str, str] = {}
    gloss_map: Dict[str, str] = {}
    es_lex = RAW_DIR / "lexicons" / "es.json"
    if es_lex.exists():
        raw = json.loads(es_lex.read_text(encoding="utf-8"))
        for k, v in raw.items():
            if k.endswith("|v"):
                lem = k.split("|", 1)[0].lower()
                verbs.add(lem)
                if v and v[0]:
                    gloss_map[lem] = str(v[0])
    um = RAW_DIR / "unimorph" / "spa.tsv"
    if um.exists():
        with open(um, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\r\n").split("\t")
                if len(p) >= 3 and p[2].startswith("V"):
                    lem, frm = p[0].lower(), p[1].lower()
                    if " " not in lem and " " not in frm:
                        verbs.add(lem)
                        if frm.endswith(("ó", "ares", "ieres", "yeres")) and frm not in form_to_lem:
                            form_to_lem[frm] = lem
    # Irregular future subjunctives often absent or mis-lemmatized
    for f_irr, l_irr in [
        ("quisieres", "querer"), ("tuvieres", "tener"), ("anduvieres", "andar"),
        ("hicieres", "hacer"), ("dieres", "dar"), ("oyeres", "oír"),
        ("pusieres", "poner"), ("supieres", "saber"), ("vinieres", "venir"),
        ("pudieres", "poder"), ("estuvieres", "estar"), ("hubieres", "haber"),
        ("dijeres", "decir"), ("trajeres", "traer"), ("fueres", "ser"),
        ("vieres", "ver"), ("engendró", "engendrar"), ("espiró", "espirar"),
        ("rempujó", "rempujar"), ("desjarretó", "desjarretar"),
        ("decendió", "descender"), ("abominó", "abominar"), ("amontonó", "amontonar"),
        ("recojió", "recoger"), ("engedró", "engendrar"), ("resoñó", "resonar"),
    ]:
        form_to_lem[f_irr] = l_irr
    return form_to_lem, gloss_map


ES_REAL_ARES_NOUNS = {
    "mares", "lugares", "altares", "millares", "pares", "centenares", "olivares",
    "pulgares", "collares", "hogares", "palmares", "pilares", "telares", "ejemplares",
    "familiares", "escolares", "militares", "seculares", "singulares", "particulares",
    "populares", "regulares", "celulares", "solares", "lunares", "manjares", "pesares",
    "azares", "cantares", "bazares", "zaguán", "paladares", "pajares", "villares",
    "encinares", "pinares", "cañaverales", "arenales", "jarales", "matorrales",
}


def polish_es() -> None:
    es_vmap, es_vgloss = load_es_valid_verbs()
    es_vset = set(es_vmap.values())
    porta_fixed = 0
    risuena_fixed = 0
    echa_fixed = 0
    pret_fixed = 0
    fsubj_fixed = 0
    falta_fixed = 0
    orden_fixed = 0
    criado_fixed = 0
    es_gloss_overrides: Dict[str, str] = {
        "haber": "to have (aux.); there is/are",
        "ser": "to be",
        "encarnado": "red, crimson; incarnate",
        "porta|n": "port, hatch, gunport",
        "falta|n": "fault, lack, offense",
        "largo|a": "long",
        "criado|n": "servant",
        "poder|n": "power, authority",
        "deber|n": "duty, obligation",
        "saber|n": "knowledge, wisdom",
        "ser|n": "being, creature",
        "moro|n": "Moor",
        "tarar": "to tare (weigh a container)",
        "tiritar": "to shiver, tremble",
        "orden": "order, command; row",
        "codo": "elbow; cubit",
        "señor": "sir, Mr., gentleman; Lord, master",
        "risueño": "smiling, cheerful, merry",
        "echar": "to cast, throw, pour",
        "engendrar": "to beget, engender",
        "espirar": "to breathe out, expire",
        "rempujar": "to push, thrust",
        "desjarretar": "to hamstring",
    }
    for mf in sorted(glob.glob(str(DATA_DIR / "es-*" / "manifest.json"))):
        cdir = Path(mf).parent
        m = json.loads(Path(mf).read_text(encoding="utf-8"))
        g_path = cdir / "glossary.json"
        glossary: Dict[str, str] = json.loads(g_path.read_text(encoding="utf-8"))
        glossary = {k: v for k, v in glossary.items() if "|" not in k or k in es_gloss_overrides}

        for b in m["books"]:
            cp = cdir / b["chunkFile"]
            entries = json.loads(cp.read_text(encoding="utf-8"))
            dirty = False
            for e in entries:
                if e["o"].startswith("+ "):
                    e["o"] = e["o"][2:]
                    e["m"] = [[sp[0] - 2, sp[1] - 2, *sp[2:]] for sp in e["m"] if sp[0] >= 2]
                    dirty = True
                o = e["o"]
                if m["id"] == "es-bible-rv1909":
                    # Drop proper name "Harán" mis-tagged as 3pl future of "hacer"
                    before_len = len(e["m"])
                    e["m"] = [
                        sp for sp in e["m"]
                        if not (o[sp[0]:sp[1]] == "Harán" and sp[2] == "hacer" and sp[0] > 0)
                    ]
                    if len(e["m"]) != before_len:
                        dirty = True
                if m["id"] == "es-bible-rv1909" and b["id"] == "ec" and e["c"] == 11 and e["v"] == 1:
                    if o.startswith("Echa ") and not any(sp[0] == 0 for sp in e["m"]):
                        e["m"].insert(0, [0, 4, "echar", "v", 0, "2s"])
                        echa_fixed += 1
                        dirty = True

                for sp in e["m"]:
                    s, en, lem = sp[0], sp[1], sp[2]
                    k = sp[3] if len(sp) > 3 else "v"
                    surf_low = o[s:en].lower()
                    prev = o[:s].strip().split()[-1].lower().strip("¡¿(,.;:") if o[:s].strip() else ""
                    if lem == "órden":
                        sp[2] = "orden"
                        orden_fixed += 1
                        dirty = True
                    elif lem == "tiritear" and surf_low.startswith("tirit"):
                        sp[2] = "tiritar"
                        dirty = True
                    elif k == "a" and surf_low in ("criado", "criada", "criados", "criadas") and prev in ("el", "al", "del", "un", "la", "una", "los", "las", "unos", "unas", "su", "sus", "mi", "mis", "tu", "tus", "este", "ese", "aquel"):
                        sp[2] = "criado"
                        sp[3] = "n"
                        criado_fixed += 1
                        dirty = True
                    elif k == "v" and lem == "portar" and surf_low in ("porta", "portas"):
                        if prev in ("la", "las", "una", "unas"):
                            sp[2] = "porta"
                            sp[3] = "n"
                            del sp[4:]
                            if surf_low == "porta":
                                sp.append(1)
                            else:
                                sp.extend([0, "pl"])
                            porta_fixed += 1
                            dirty = True
                    elif k == "v" and lem == "faltar" and surf_low == "falta" and prev in ("ni", "o", "sin", "una", "la", "su", "alguna", "ninguna"):
                        sp[2] = "falta"
                        sp[3] = "n"
                        del sp[4:]
                        sp.append(1)
                        falta_fixed += 1
                        dirty = True
                    elif k == "n" and surf_low in ("risueña", "risueñas", "risueño", "risueños"):
                        sp[2] = "risueño"
                        sp[3] = "a"
                        del sp[4:]
                        if surf_low == "risueño":
                            sp.append(1)
                        else:
                            cue_r = "f.sg" if surf_low == "risueña" else ("f.pl" if surf_low == "risueñas" else "m.pl")
                            sp.extend([0, cue_r])
                        risuena_fixed += 1
                        dirty = True
                    elif k in ("a", "n") and surf_low == lem.lower() and surf_low.endswith("ó") and len(surf_low) >= 4 and prev not in ("el", "un", "al", "del"):
                        v_lem = es_vmap.get(surf_low)
                        if not v_lem and surf_low.endswith("ió") and (surf_low[:-2] + "er") in es_vset:
                            v_lem = surf_low[:-2] + "er"
                        if v_lem:
                            sp[2] = v_lem
                            sp[3] = "v"
                            del sp[4:]
                            sp.extend([0, "3s"])
                            if v_lem not in glossary and v_lem in es_vgloss:
                                glossary[v_lem] = es_vgloss[v_lem]
                            pret_fixed += 1
                            dirty = True
                    elif k == "n" and surf_low.endswith(("ares", "ieres", "yeres")) and surf_low not in ES_REAL_ARES_NOUNS:
                        v_lem = es_vmap.get(surf_low)
                        if v_lem:
                            sp[2] = v_lem
                            sp[3] = "v"
                            del sp[4:]
                            sp.extend([0, "2s"])
                            if v_lem not in glossary and v_lem in es_vgloss:
                                glossary[v_lem] = es_vgloss[v_lem]
                            fsubj_fixed += 1
                            dirty = True
            if dirty:
                cp.write_text(json.dumps(entries, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

        for k_g, v_g in es_gloss_overrides.items():
            glossary[k_g] = v_g
        g_path.write_text(json.dumps(glossary, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    print(
        f"  [es] Fixed {pret_fixed} -ó preterites, {fsubj_fixed} future subjunctives, "
        f"{orden_fixed} órden->orden, {criado_fixed} criado|n, {falta_fixed} falta, {porta_fixed} porta, {risuena_fixed} risueño"
    )


def polish_bhs_transgressives() -> None:
    """Resolve unlemmatized BHS transgressives (-ajući/-ujući/-eći/-vši) & add Round 6 curated BHS glosses."""
    extra_gloss: Dict[str, str] = {
        "stražariti": "to stand guard, keep watch",
        "zaljubljen": "in love, enamored",
        "primetnuti": "to remark, add (a comment)",
        "poletjeti": "to fly off, dart off; to take off",
        "zovnuti": "to call, summon",
        "halaliti": "to forgive, absolve, give blessing",
        "povikati": "to cry out, shout",
    }
    for lang in ("hr", "bs"):
        lex_p = RAW_DIR / "lexicons" / f"{lang}.json"
        if not lex_p.exists():
            continue
        raw_lex: Dict[str, list] = json.loads(lex_p.read_text(encoding="utf-8"))
        valid_verbs: Set[str] = set()
        v_gloss: Dict[str, str] = {}
        for k_str, val in raw_lex.items():
            if k_str.endswith("|v"):
                lem = k_str.split("|", 1)[0]
                valid_verbs.add(lem)
                if val and val[0]:
                    v_gloss[lem] = str(val[0])
        um_p = RAW_DIR / "unimorph" / "hbs.tsv"
        if um_p.exists():
            with open(um_p, encoding="utf-8") as f:
                for line in f:
                    p = line.rstrip("\r\n").split("\t")
                    if len(p) >= 3 and p[2].startswith("V"):
                        valid_verbs.add(p[0].lower())

        def derive_t(s_low: str) -> str:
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

        t_fixed = 0
        prim_fixed = 0
        for mf in sorted(glob.glob(str(DATA_DIR / f"{lang}-*" / "manifest.json"))):
            cdir = Path(mf).parent
            m = json.loads(Path(mf).read_text(encoding="utf-8"))
            g_path = cdir / "glossary.json"
            glossary: Dict[str, str] = json.loads(g_path.read_text(encoding="utf-8"))
            g_dirty = False
            for b in m["books"]:
                cp = cdir / b["chunkFile"]
                entries = json.loads(cp.read_text(encoding="utf-8"))
                dirty = False
                for e in entries:
                    o = e["o"]
                    new_m = []
                    for sp in e["m"]:
                        s, en, lem = sp[0], sp[1], sp[2]
                        k = sp[3] if len(sp) > 3 else "v"
                        sl = o[s:en].lower()
                        if sl == "noćas" and k == "n":
                            dirty = True
                            continue
                        if k == "t" and lem.endswith(("ći", "vši")):
                            d = derive_t(sl)
                            if d and d != lem:
                                sp[2] = d
                                if d not in glossary and d in v_gloss:
                                    glossary[d] = v_gloss[d]
                                    g_dirty = True
                                t_fixed += 1
                                dirty = True
                        elif k == "a" and sl == "primetnu" and lem == "primetan":
                            sp[2] = "primetnuti"
                            sp[3] = "v"
                            prim_fixed += 1
                            dirty = True
                        elif k == "n" and sl == "povikah":
                            sp[2] = "povikati"
                            sp[3] = "v"
                            if len(sp) > 4:
                                sp[4] = 0
                            dirty = True
                        elif k == "p" and sl == "zaklonim" and lem == "zakloniti":
                            sp[3] = "v"
                            dirty = True
                        elif k == "r" and sl == "mi" and lem == "ja":
                            # Nominative plural "mi" ("we") when clause-initial or paired with 1pl verb/aux ("mi smo", "i mi ... smo")
                            after_ctx = o[en:en + 35].lower()
                            before_ctx = o[:s].strip().lower()
                            if (
                                (s == 0 or before_ctx.endswith((",", ".", "!", "?", ";", ":", "—", "–", "-", "i", "a", "ali", "da", "jer", "kad", "ako")))
                                and re.search(r"\b(?:smo|nismo|jesmo|ćemo|nećemo|bismo|možemo|imamo|nemamo|hoćemo|znamo|vidimo|idemo)\b", after_ctx)
                            ):
                                sp[2] = "mi"
                                if len(sp) > 4:
                                    sp[4] = 1
                                dirty = True
                        new_m.append(sp)
                    if len(new_m) != len(e["m"]):
                        e["m"] = new_m
                if dirty:
                    cp.write_text(json.dumps(entries, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            for ek, ev in extra_gloss.items():
                if glossary.get(ek) != ev:
                    glossary[ek] = ev
                    g_dirty = True
            if g_dirty:
                g_path.write_text(json.dumps(glossary, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"  [{lang}] Fixed {t_fixed:,} unlemmatized transgressives, {prim_fixed} primetnu, and glosses")


def main() -> None:
    polish_de()
    polish_cs()
    polish_pl()
    polish_es()
    polish_bhs_transgressives()


if __name__ == "__main__":
    main()
