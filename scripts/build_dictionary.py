"""
Build sharded offline morphological dictionaries for VERBA's Words tab across all
4 supported languages (Polish, German, Czech, Spanish):

  public/data/dict/{lang}/
    index.json          -> [[lemma, kind, gloss, bucket, tag], ...] sorted by corpus freq
    entries/{a..z}.json -> {"lemma|kind": compact_paradigm, ...}
    rev/{a..z}.json     -> {"folded_surface": ["lemma|kind", ...], ...}

Sources (100% open & deterministic):
  - Polish  (pl): Morfeusz2 (SGJP morphological generator) + corpus attestations
  - Czech   (cs): MorphoDiTa / MorfFlex CZ 2.0 morphological generator + corpus attestations
  - German  (de): UniMorph deu + separable/inseparable prefix & compound head decomposition
                  + deterministic weak verb/adj rules + hand-verified closed-class tables
  - Spanish (es): UniMorph spa + complete Spanish verb conjugator & noun/adj inflector
                  (cross-checked with corpus attestations) + closed-class tables
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "public" / "data"
RAW_DIR = ROOT / "raw_data"
DICT_ROOT = DATA_DIR / "dict"


def fold_ascii(text: str) -> str:
    """Fold diacritics and special Latin letters (ł->l, đ->d, ß->ss, œ->oe, æ->ae) to plain lowercase ASCII."""
    s = text.strip().lower()
    s = s.replace("ł", "l").replace("đ", "d").replace("ß", "ss").replace("ẞ", "ss").replace("œ", "oe").replace("æ", "ae")
    nfd = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


def bucket_of(word: str) -> str:
    f = fold_ascii(word)
    for ch in f:
        if "a" <= ch <= "z":
            return ch
    return "_"


def load_glossary(lang: str) -> Dict[str, str]:
    p = RAW_DIR / f"glossary_{lang}.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    out: Dict[str, str] = {}
    for gf in sorted(DATA_DIR.glob(f"{lang}-*/glossary.json")):
        out.update(json.loads(gf.read_text(encoding="utf-8")))
    return out


MAX_EXTRA_MODERN = 35000


def pick_entry_gloss(
    lemma: str,
    kind: str,
    modern_gloss: Dict[Tuple[str, str], str],
    corpus_gloss: Dict[str, str],
) -> str:
    """Prefer POS-specific modern gloss (prevents homograph noun/verb collisions like Fr. être/bon/aller), falling back to corpus gloss."""
    raw = (
        modern_gloss.get((lemma, kind))
        or modern_gloss.get((lemma.lower(), kind))
        or corpus_gloss.get(lemma)
        or corpus_gloss.get(lemma.lower())
        or ""
    )
    return polish_gloss(raw)


def polish_gloss(raw: str) -> str:
    """Clean Wiktionary glosses into crisp dictionary definitions (strip verbose/truncated parentheticals)."""
    g = raw.strip()
    if not g:
        return ""
    # Strip trailing unclosed parenthetical from length truncation: "dumpling (ball of dough..." -> "dumpling"
    g = re.sub(r"\s*\([^)]*$", "", g).strip()
    # Strip long parenthetical explanations (>= 16 chars inside parens): "computer (programmable...)" -> "computer"
    g = re.sub(r"\s*\([^)]{16,}\)", "", g).strip()
    # Deduplicate repeated semicolon clauses ("child; child" -> "child", "man; man; mankind" -> "man; mankind")
    parts: List[str] = []
    seen_parts: Set[str] = set()
    for p in g.split(";"):
        p_clean = re.sub(r"\s+", " ", p).strip(" ;,:-")
        if p_clean and p_clean.lower() not in seen_parts:
            seen_parts.add(p_clean.lower())
            parts.append(p_clean)
    g = "; ".join(parts)
    if not g:
        g = raw.strip()
    if len(g) > 64:
        cut = g[:64]
        for sep in ("; ", ", "):
            idx = cut.rfind(sep)
            if idx >= 16:
                cut = cut[:idx]
                break
        g = cut.rstrip(" ;,:-")
    return g


CORE_INVARIABLES: Dict[str, Dict[Tuple[str, str], Tuple[str, str, int]]] = {
    "pl": {
        ("i", "x"): ("and; also, even", "conj.", 500000),
        ("a", "x"): ("and, whereas, but", "conj.", 400000),
        ("dlaczego", "b"): ("why", "adv.", 200000),
        ("czemu", "b"): ("why", "adv.", 120000),
        ("skąd", "b"): ("from where, whence", "adv.", 120000),
        ("ile", "x"): ("how much, how many", "num.", 150000),
    },
    "cs": {
        ("a", "x"): ("and", "conj.", 500000),
        ("i", "x"): ("and, also, even", "conj.", 400000),
        ("proč", "b"): ("why", "adv.", 200000),
        ("kde", "b"): ("where", "adv.", 200000),
        ("kdy", "b"): ("when", "adv.", 200000),
        ("jak", "b"): ("how; as", "adv.", 300000),
        ("kolik", "x"): ("how much, how many", "num.", 120000),
    },
    "de": {
        ("und", "x"): ("and", "conj.", 500000),
        ("oder", "x"): ("or", "conj.", 300000),
        ("nicht", "x"): ("not", "particle", 500000),
        ("ja", "x"): ("yes; indeed (modal particle)", "particle", 400000),
        ("nein", "x"): ("no", "particle", 300000),
        ("warum", "b"): ("why", "adv.", 200000),
        ("wo", "b"): ("where", "adv.", 250000),
        ("wann", "b"): ("when", "adv.", 200000),
        ("wie", "b"): ("how; as, like", "adv.", 350000),
    },
    "es": {
        ("y", "x"): ("and", "conj.", 500000),
        ("e", "x"): ("and (before i-/hi-)", "conj.", 150000),
        ("o", "x"): ("or", "conj.", 350000),
        ("u", "x"): ("or (before o-/ho-)", "conj.", 120000),
        ("no", "b"): ("no, not", "adv.", 500000),
        ("sí", "b"): ("yes; indeed", "adv.", 400000),
        ("cómo", "b"): ("how", "adv.", 250000),
        ("dónde", "b"): ("where", "adv.", 250000),
        ("cuándo", "b"): ("when", "adv.", 250000),
        ("porque", "x"): ("because", "conj.", 300000),
    },
    "fr": {
        ("et", "x"): ("and", "conj.", 500000),
        ("ou", "x"): ("or", "conj.", 350000),
        ("où", "b"): ("where", "adv.", 300000),
        ("mais", "x"): ("but; however", "conj.", 450000),
        ("donc", "x"): ("so, therefore", "conj.", 250000),
        ("car", "x"): ("for, because", "conj.", 200000),
        ("ni", "x"): ("neither, nor", "conj.", 200000),
        ("ne", "b"): ("not (paired with pas/plus/jamais)", "adv.", 500000),
        ("pas", "b"): ("not; step", "adv.", 500000),
        ("non", "b"): ("no", "adv.", 400000),
        ("oui", "b"): ("yes", "adv.", 400000),
        ("pourquoi", "b"): ("why", "adv.", 250000),
        ("quand", "b"): ("when", "adv.", 300000),
        ("comment", "b"): ("how", "adv.", 250000),
        ("combien", "b"): ("how much, how many", "adv.", 200000),
        ("seulement", "b"): ("only, just", "adv.", 300000),
        ("déjà", "b"): ("already", "adv.", 300000),
        ("encore", "b"): ("still, again, yet", "adv.", 350000),
        ("toujours", "b"): ("always, still", "adv.", 350000),
        ("jamais", "b"): ("never, ever", "adv.", 300000),
        ("très", "b"): ("very", "adv.", 400000),
        ("beaucoup", "b"): ("much, a lot, many", "adv.", 350000),
    },
    "hr": {
        ("i", "x"): ("and; also", "conj.", 500000),
        ("a", "x"): ("and, whereas, but", "conj.", 450000),
        ("ali", "x"): ("but, however", "conj.", 450000),
        ("ili", "x"): ("or", "conj.", 350000),
        ("jer", "x"): ("because, for", "conj.", 350000),
        ("da", "x"): ("that; yes", "conj. / particle", 500000),
        ("ne", "x"): ("no, not", "particle", 500000),
        ("li", "x"): ("interrogative particle (whether)", "particle", 400000),
        ("zar", "x"): ("really? (rhetorical question particle)", "particle", 250000),
        ("samo", "x"): ("only, just, merely", "particle / conj.", 400000),
        ("već", "b"): ("already; rather, but", "adv. / conj.", 350000),
        ("još", "b"): ("still, yet, more", "adv.", 350000),
        ("uvijek", "b"): ("always", "adv.", 300000),
        ("nikad", "b"): ("never", "adv.", 250000),
        ("nikada", "b"): ("never", "adv.", 250000),
        ("ovdje", "b"): ("here", "adv.", 300000),
        ("tamo", "b"): ("there", "adv.", 300000),
        ("gdje", "b"): ("where", "adv.", 350000),
        ("kada", "b"): ("when", "adv. / conj.", 350000),
        ("kad", "b"): ("when", "adv. / conj.", 350000),
        ("kako", "b"): ("how; as", "adv. / conj.", 350000),
        ("zašto", "b"): ("why", "adv.", 300000),
        ("zato", "b"): ("therefore, that is why", "adv.", 280000),
        ("koliko", "b"): ("how much, how many", "adv.", 250000),
        ("također", "b"): ("also, too", "adv.", 250000),
        ("ipak", "b"): ("still, nevertheless, yet", "adv.", 250000),
        ("možda", "b"): ("maybe, perhaps", "adv.", 280000),
        ("baš", "x"): ("just, really, precisely", "particle", 260000),
        ("čak", "x"): ("even", "particle", 260000),
    },
    "bs": {
        ("i", "x"): ("and; also", "conj.", 500000),
        ("a", "x"): ("and, whereas, but", "conj.", 450000),
        ("ali", "x"): ("but, however", "conj.", 450000),
        ("ili", "x"): ("or", "conj.", 350000),
        ("jer", "x"): ("because, for", "conj.", 350000),
        ("da", "x"): ("that; yes (also forms da + present)", "conj. / particle", 500000),
        ("ne", "x"): ("no, not", "particle", 500000),
        ("li", "x"): ("interrogative particle (whether)", "particle", 400000),
        ("zar", "x"): ("really? (rhetorical question particle)", "particle", 250000),
        ("samo", "x"): ("only, just, merely", "particle / conj.", 400000),
        ("već", "b"): ("already; rather, but", "adv. / conj.", 350000),
        ("još", "b"): ("still, yet, more", "adv.", 350000),
        ("uvijek", "b"): ("always", "adv.", 300000),
        ("nikad", "b"): ("never", "adv.", 250000),
        ("nikada", "b"): ("never", "adv.", 250000),
        ("ovdje", "b"): ("here", "adv.", 300000),
        ("tamo", "b"): ("there", "adv.", 300000),
        ("gdje", "b"): ("where", "adv.", 350000),
        ("kada", "b"): ("when", "adv. / conj.", 350000),
        ("kad", "b"): ("when", "adv. / conj.", 350000),
        ("kako", "b"): ("how; as", "adv. / conj.", 350000),
        ("zašto", "b"): ("why", "adv.", 300000),
        ("zato", "b"): ("therefore, that is why", "adv.", 280000),
        ("koliko", "b"): ("how much, how many", "adv.", 250000),
        ("također", "b"): ("also, too", "adv.", 250000),
        ("ipak", "b"): ("still, nevertheless, yet", "adv.", 250000),
        ("možda", "b"): ("maybe, perhaps", "adv.", 280000),
        ("baš", "x"): ("just, really, precisely", "particle", 260000),
        ("čak", "x"): ("even", "particle", 260000),
        ("lahko", "b"): ("easily, lightly (Bosnian h-form of lako)", "adv.", 220000),
        ("bujrum", "x"): ("welcome, please come in / help yourself", "interj.", 200000),
    },
}

DE_PREP_INFO: Dict[str, Tuple[List[str], List[str]]] = {
    "durch": (["Acc."], ["durchs (durch das)"]),
    "für": (["Acc."], ["fürs (für das)"]),
    "gegen": (["Acc."], []),
    "ohne": (["Acc."], []),
    "um": (["Acc."], ["ums (um das)"]),
    "bis": (["Acc."], []),
    "entlang": (["Acc.", "Dat."], []),
    "aus": (["Dat."], []),
    "außer": (["Dat."], []),
    "bei": (["Dat."], ["beim (bei dem)"]),
    "gegenüber": (["Dat."], []),
    "mit": (["Dat."], []),
    "nach": (["Dat."], []),
    "seit": (["Dat."], []),
    "von": (["Dat."], ["vom (von dem)"]),
    "zu": (["Dat."], ["zum (zu dem)", "zur (zu der)"]),
    "an": (["Acc. (motion)", "Dat. (location)"], ["am (an dem)", "ans (an das)"]),
    "auf": (["Acc. (motion)", "Dat. (location)"], ["aufs (auf das)"]),
    "hinter": (["Acc. (motion)", "Dat. (location)"], ["hinters (hinter das)"]),
    "in": (["Acc. (motion)", "Dat. (location)"], ["im (in dem)", "ins (in das)"]),
    "neben": (["Acc. (motion)", "Dat. (location)"], []),
    "über": (["Acc. (motion)", "Dat. (location)"], ["übers (über das)"]),
    "unter": (["Acc. (motion)", "Dat. (location)"], ["unters (unter das)"]),
    "vor": (["Acc. (motion)", "Dat. (location)"], ["vors (vor das)"]),
    "zwischen": (["Acc. (motion)", "Dat. (location)"], []),
    "wegen": (["Gen."], []),
    "während": (["Gen."], []),
    "trotz": (["Gen."], []),
    "statt": (["Gen."], []),
    "anstatt": (["Gen."], []),
    "innerhalb": (["Gen."], []),
    "außerhalb": (["Gen."], []),
    "oberhalb": (["Gen."], []),
    "unterhalb": (["Gen."], []),
    "jenseits": (["Gen."], []),
    "diesseits": (["Gen."], []),
    "aufgrund": (["Gen."], []),
}

ES_PREP_VARIANTS: Dict[str, List[str]] = {
    "a": ["al (a + el)"],
    "de": ["del (de + el)"],
}

FR_PREP_VARIANTS: Dict[str, List[str]] = {
    "à": ["au (à + le)", "aux (à + les)"],
    "de": ["du (de + le)", "des (de + les)", "d' (before vowel/mute h)"],
}

BHS_PREP_INFO: Dict[str, Tuple[List[str], List[str]]] = {
    "u": (["Loc. (location)", "Acc. (motion into)", "Gen. (possession/literary)"], []),
    "na": (["Loc. (location on)", "Acc. (motion onto)"], []),
    "o": (["Loc. (about)", "Acc. (against)"], []),
    "po": (["Loc. (around / according to)", "Acc. (for / to fetch)"], []),
    "pri": (["Loc."], []),
    "bez": (["Gen."], []),
    "od": (["Gen."], []),
    "do": (["Gen."], []),
    "iz": (["Gen."], []),
    "kod": (["Gen."], []),
    "zbog": (["Gen."], []),
    "radi": (["Gen."], []),
    "poslije": (["Gen."], []),
    "prije": (["Gen."], []),
    "oko": (["Gen."], []),
    "ispod": (["Gen."], []),
    "iznad": (["Gen."], []),
    "ispred": (["Gen."], []),
    "iza": (["Gen."], []),
    "između": (["Gen."], []),
    "protiv": (["Gen."], []),
    "osim": (["Gen."], []),
    "pokraj": (["Gen."], []),
    "pored": (["Gen."], []),
    "umjesto": (["Gen."], []),
    "putem": (["Gen."], []),
    "k": (["Dat."], ["ka (before k/g/h)"]),
    "ka": (["Dat."], ["k"]),
    "prema": (["Dat."], []),
    "nasuprot": (["Dat."], []),
    "uprkos": (["Dat."], []),
    "usprkos": (["Dat."], []),
    "kroz": (["Acc."], ["kroza"]),
    "niz": (["Acc."], ["niza"]),
    "uz": (["Acc."], ["uza"]),
    "za": (["Acc. (for)", "Inst. (behind / during)", "Gen. (during)"], []),
    "s": (["Inst. (with)", "Gen. (down from)"], ["sa (before s/š/z/ž/clusters)"]),
    "sa": (["Inst. (with)", "Gen. (down from)"], ["s"]),
    "pred": (["Acc. (motion)", "Inst. (location)"], ["preda"]),
    "nad": (["Acc. (motion)", "Inst. (location)"], ["nada"]),
    "pod": (["Acc. (motion)", "Inst. (location)"], ["poda"]),
    "među": (["Acc. (motion)", "Inst. (location)"], []),
}

PL_CASE_LABELS = {"nom": "Nom.", "gen": "Gen.", "dat": "Dat.", "acc": "Acc.", "inst": "Inst.", "loc": "Loc.", "voc": "Voc."}
CS_CASE_LABELS = {"1": "Nom.", "2": "Gen.", "3": "Dat.", "4": "Acc.", "5": "Voc.", "6": "Loc.", "7": "Inst."}


def merge_modern_lexicon(
    lang: str,
    freq: Counter,
    glossary: Dict[str, str],
) -> Tuple[Counter, Dict[Tuple[str, str], str], Dict[str, str], Dict[Tuple[str, str], dict]]:
    """
    Merge modern everyday lemmas, English glosses, Wiktionary gender hints, and
    extra POS (adverbs, prepositions, conjunctions, particles, numerals, interjections)
    from raw_data/lexicons/{lang}.json and {lang}_extra.json.
    """
    lex_path = RAW_DIR / "lexicons" / f"{lang}.json"
    extra_path = RAW_DIR / "lexicons" / f"{lang}_extra.json"
    modern_gloss: Dict[Tuple[str, str], str] = {}
    modern_gender: Dict[str, str] = {}
    extra_meta: Dict[Tuple[str, str], dict] = {}

    # Rescale corpus frequencies cleanly so high-frequency modern words blend naturally
    blended: Counter = Counter()
    for key, cnt in freq.items():
        blended[key] = cnt * 20

    if lex_path.exists():
        raw_lex: Dict[str, list] = json.loads(lex_path.read_text(encoding="utf-8"))
        extras: List[Tuple[int, int, int, int, Tuple[str, str]]] = []
        for key_str, val in raw_lex.items():
            if "|" not in key_str or len(val) < 4:
                continue
            lem, kind = key_str.split("|", 1)
            gloss = polish_gloss(str(val[0]))
            mod_freq, g_hint, senses = int(val[1]), str(val[2]), int(val[3])
            key = (lem, kind)
            if gloss:
                modern_gloss[key] = gloss
            if g_hint and kind == "n" and lem not in modern_gender:
                modern_gender[lem] = g_hint

            if key in blended:
                blended[key] += min(mod_freq, 500000) // 100
            else:
                extras.append((1 if mod_freq > 0 else 0, mod_freq, senses, -len(lem), key))

        extras.sort(reverse=True)
        for _, mod_freq, senses, _, key in extras[:MAX_EXTRA_MODERN]:
            blended[key] = max(1, min(mod_freq, 200000) // 100 + senses)

    if extra_path.exists():
        raw_extra: Dict[str, list] = json.loads(extra_path.read_text(encoding="utf-8"))
        for key_str, val in raw_extra.items():
            if "|" not in key_str or len(val) < 4:
                continue
            lem, kind = key_str.split("|", 1)
            gloss = polish_gloss(str(val[0]))
            mod_freq, subtag, senses = int(val[1]), str(val[2]), int(val[3])
            cmp_pair = val[4] if len(val) >= 5 else None
            key = (lem, kind)
            if gloss:
                modern_gloss[key] = gloss
            extra_meta[key] = {"subtag": subtag, "cmp": cmp_pair}
            score = max(2, min(mod_freq, 500000) // 80 + senses * 2)
            blended[key] = max(blended.get(key, 0), score)

    # Ensure core essential function words are always present with clean glosses
    for key, (gloss, subtag, score) in CORE_INVARIABLES.get(lang, {}).items():
        if key not in extra_meta:
            extra_meta[key] = {"subtag": subtag, "cmp": None}
        if key not in modern_gloss or key[0] in ("skąd", "ile", "i", "a", "dlaczego"):
            modern_gloss[key] = gloss
        blended[key] = max(blended.get(key, 0), score // 80)

    return blended, modern_gloss, modern_gender, extra_meta


def collect_corpus_vocab(lang: str) -> Tuple[Counter, Dict[Tuple[str, str], Counter]]:
    """Collect (lemma, kind) frequencies and attested lowercase surfaces from all corpora of `lang`."""
    freq: Counter = Counter()
    attested: Dict[Tuple[str, str], Counter] = defaultdict(Counter)
    kind_map = {"v": "v", "p": "v", "g": "v", "t": "v", "n": "n", "a": "a", "r": "r", "d": "d"}

    for mf in sorted(DATA_DIR.glob(f"{lang}-*/manifest.json")):
        m = json.loads(mf.read_text(encoding="utf-8"))
        cdir = mf.parent
        for b in m["books"]:
            entries = json.loads((cdir / b["chunkFile"]).read_text(encoding="utf-8"))
            for e in entries:
                o = e["o"]
                for sp in e["m"]:
                    s, en_i, lem = sp[0], sp[1], sp[2]
                    raw_k = sp[3] if len(sp) > 3 else "v"
                    k = kind_map.get(raw_k, "n")
                    surf = o[s:en_i]
                    if not lem or not surf:
                        continue
                    # Normalize verb/adj/pronoun lemmas lowercase (keep German nouns & proper nouns capitalized)
                    if k != "n":
                        lem = lem.lower()
                    key = (lem, k)
                    freq[key] += 1
                    attested[key][surf if (lang == "de" and k == "n") else surf.lower()] += 1
    return freq, attested


def add_rev_forms(
    rev: Dict[str, List[str]],
    key_str: str,
    lemma: str,
    forms: List[str],
) -> None:
    lem_fold = fold_ascii(lemma)
    seen: Set[str] = set()
    for raw in forms:
        if not raw or raw == "—":
            continue
        # Handle slash/space variants like "chciał / chciałem" or "mówić"
        for tok in re.split(r"\s*/\s*", raw):
            tok = tok.strip()
            if not tok or tok == "—":
                continue
            # Also index individual main word if multi-word like "komme auf" or "am besten"
            cand_list = [tok]
            parts = tok.split()
            if len(parts) == 2 and parts[0] in ("am", "nie", "no", "się", "se"):
                cand_list.append(parts[1])
            for c in cand_list:
                fl = fold_ascii(c)
                if not fl or fl == lem_fold or fl in seen:
                    continue
                seen.add(fl)
                arr = rev.setdefault(fl, [])
                if key_str not in arr and len(arr) < 5:
                    arr.append(key_str)


# =============================================================================
# CLOSED-CLASS PRONOUN & ARTICLE TABLES (HAND-VERIFIED FOR ALL 4 LANGUAGES)
# =============================================================================

CLOSED_TABLES: Dict[str, Dict[Tuple[str, str], dict]] = {
    "pl": {
        ("ja", "r"): {
            "t": "1sg pron.",
            "tbl": [["Declension", ["Case", "Form"], [["Nom", "ja"], ["Gen", "mnie"], ["Dat", "mi / mnie"], ["Acc", "mnie / mię"], ["Inst", "mną"], ["Loc", "mnie"]]]],
        },
        ("ty", "r"): {
            "t": "2sg pron.",
            "tbl": [["Declension", ["Case", "Form"], [["Nom", "ty"], ["Gen", "ciebie / cię"], ["Dat", "ci / tobie"], ["Acc", "cię / ciebie"], ["Inst", "tobą"], ["Loc", "tobie"]]]],
        },
        ("on", "r"): {
            "t": "3rd pron.",
            "tbl": [["Singular & Plural", ["Case", "on (m.)", "ono (n.)", "ona (f.)", "oni / one (pl.)"], [
                ["Nom", "on", "ono", "ona", "oni / one"],
                ["Gen", "go / jego / niego", "go / jego / niego", "jej / niej", "ich / nich"],
                ["Dat", "mu / jemu / niemu", "mu / jemu / niemu", "jej / niej", "im / nim"],
                ["Acc", "go / jego / niego", "je / nie", "ją / nią", "ich / nich · je / nie"],
                ["Inst", "nim", "nim", "nią", "nimi"],
                ["Loc", "nim", "nim", "niej", "nich"],
            ]]],
        },
        ("my", "r"): {
            "t": "1pl pron.",
            "tbl": [["Declension", ["Case", "Form"], [["Nom", "my"], ["Gen", "nas"], ["Dat", "nam"], ["Acc", "nas"], ["Inst", "nami"], ["Loc", "nas"]]]],
        },
        ("wy", "r"): {
            "t": "2pl pron.",
            "tbl": [["Declension", ["Case", "Form"], [["Nom", "wy"], ["Gen", "was"], ["Dat", "wam"], ["Acc", "was"], ["Inst", "wami"], ["Loc", "was"]]]],
        },
        ("siebie", "r"): {
            "t": "refl. pron.",
            "tbl": [["Declension", ["Case", "Form"], [["Gen", "siebie"], ["Dat", "sobie"], ["Acc", "się / siebie"], ["Inst", "sobą"], ["Loc", "sobie"]]]],
        },
        ("kto", "r"): {
            "t": "interr. pron.",
            "tbl": [["Declension", ["Case", "Form"], [["Nom", "kto"], ["Gen", "kogo"], ["Dat", "komu"], ["Acc", "kogo"], ["Inst", "kim"], ["Loc", "kim"]]]],
        },
        ("co", "r"): {
            "t": "interr. pron.",
            "tbl": [["Declension", ["Case", "Form"], [["Nom", "co"], ["Gen", "czego"], ["Dat", "czemu"], ["Acc", "co"], ["Inst", "czym"], ["Loc", "czym"]]]],
        },
        ("ten", "r"): {
            "t": "dem. pron.",
            "tbl": [["Declension", ["Case", "m.sg.", "n.sg.", "f.sg.", "m.pl.", "non-m.pl."], [
                ["Nom", "ten", "to", "ta", "ci", "te"],
                ["Gen", "tego", "tego", "tej", "tych", "tych"],
                ["Dat", "temu", "temu", "tej", "tym", "tym"],
                ["Acc", "tego / ten", "to", "tę / tą", "tych", "te"],
                ["Inst", "tym", "tym", "tą", "tymi", "tymi"],
                ["Loc", "tym", "tym", "tej", "tych", "tych"],
            ]]],
        },
        ("mój", "r"): {
            "t": "poss. pron.",
            "tbl": [["Declension", ["Case", "m.sg.", "n.sg.", "f.sg.", "m.pl.", "non-m.pl."], [
                ["Nom", "mój", "moje / me", "moja / ma", "moi", "moje / me"],
                ["Gen", "mojego / mego", "mojego / mego", "mojej / mej", "moich / mych", "moich / mych"],
                ["Dat", "mojemu / memu", "mojemu / memu", "mojej / mej", "moim / mym", "moim / mym"],
                ["Acc", "mojego / mój", "moje / me", "moją / mą", "moich / mych", "moje / me"],
                ["Inst", "moim / mym", "moim / mym", "moją / mą", "moimi / mymi", "moimi / mymi"],
                ["Loc", "moim / mym", "moim / mym", "mojej / mej", "moich / mych", "moich / mych"],
            ]]],
        },
        ("twój", "r"): {
            "t": "poss. pron.",
            "tbl": [["Declension", ["Case", "m.sg.", "n.sg.", "f.sg.", "m.pl.", "non-m.pl."], [
                ["Nom", "twój", "twoje / twe", "twoja / twa", "twoi", "twoje / twe"],
                ["Gen", "twojego / twego", "twojego / twego", "twojej / twej", "twoich / twych", "twoich / twych"],
                ["Dat", "twojemu / twemu", "twojemu / twemu", "twojej / twej", "twoim / twym", "twoim / twym"],
                ["Acc", "twojego / twój", "twoje / twe", "twoją / twą", "twoich / twych", "twoje / twe"],
                ["Inst", "twoim / twym", "twoim / twym", "twoją / twą", "twoimi / twymi", "twoimi / twymi"],
                ["Loc", "twoim / twym", "twoim / twym", "twojej / twej", "twoich / twych", "twoich / twych"],
            ]]],
        },
        ("swój", "r"): {
            "t": "refl. poss.",
            "tbl": [["Declension", ["Case", "m.sg.", "n.sg.", "f.sg.", "m.pl.", "non-m.pl."], [
                ["Nom", "swój", "swoje / swe", "swoja / swa", "swoi", "swoje / swe"],
                ["Gen", "swojego / swego", "swojego / swego", "swojej / swej", "swoich / swych", "swoich / swych"],
                ["Dat", "swojemu / swemu", "swojemu / swemu", "swojej / swej", "swoim / swym", "swoim / swym"],
                ["Acc", "swojego / swój", "swoje / swe", "swoją / swą", "swoich / swych", "swoje / swe"],
                ["Inst", "swoim / swym", "swoim / swym", "swoją / swą", "swoimi / swymi", "swoimi / swymi"],
                ["Loc", "swoim / swym", "swoim / swym", "swojej / swej", "swoich / swych", "swoich / swych"],
            ]]],
        },
        ("wszystek", "r"): {
            "t": "quantifier",
            "tbl": [["Declension", ["Case", "m.sg.", "n.sg.", "f.sg.", "m.pl.", "non-m.pl."], [
                ["Nom", "wszystek", "wszystko", "wszystka", "wszyscy", "wszystkie"],
                ["Gen", "wszystkiego", "wszystkiego", "wszystkiej", "wszystkich", "wszystkich"],
                ["Dat", "wszystkiemu", "wszystkiemu", "wszystkiej", "wszystkim", "wszystkim"],
                ["Acc", "wszystkiego / wszystek", "wszystko", "wszystką", "wszystkich", "wszystkie"],
                ["Inst", "wszystkim", "wszystkim", "wszystką", "wszystkimi", "wszystkimi"],
                ["Loc", "wszystkim", "wszystkim", "wszystkiej", "wszystkich", "wszystkich"],
            ]]],
        },
    },
    "de": {
        ("der", "d"): {
            "t": "def. art.",
            "tbl": [["Definite Article", ["Case", "Masc.", "Fem.", "Neut.", "Plural"], [
                ["Nom", "der", "die", "das", "die"],
                ["Acc", "den", "die", "das", "die"],
                ["Dat", "dem", "der", "dem", "den"],
                ["Gen", "des", "der", "des", "der"],
            ]]],
        },
        ("der", "r"): {
            "t": "rel./dem. pron.",
            "tbl": [["Relative / Demonstrative Pronoun", ["Case", "Masc.", "Fem.", "Neut.", "Plural"], [
                ["Nom", "der", "die", "das", "die"],
                ["Acc", "den", "die", "das", "die"],
                ["Dat", "dem", "der", "dem", "denen"],
                ["Gen", "dessen", "deren", "dessen", "deren"],
            ]]],
        },
        ("ein", "d"): {
            "t": "indef. art.",
            "tbl": [["Indefinite Article", ["Case", "Masc.", "Fem.", "Neut."], [
                ["Nom", "ein", "eine", "ein"],
                ["Acc", "einen", "eine", "ein"],
                ["Dat", "einem", "einer", "einem"],
                ["Gen", "eines", "einer", "eines"],
            ]]],
        },
        ("ein", "r"): {
            "t": "indef. pron.",
            "tbl": [["Indefinite Pronoun (one)", ["Case", "Masc.", "Fem.", "Neut."], [
                ["Nom", "einer", "eine", "eines / eins"],
                ["Acc", "einen", "eine", "eines / eins"],
                ["Dat", "einem", "einer", "einem"],
                ["Gen", "eines", "einer", "eines"],
            ]]],
        },
        ("was", "r"): {
            "t": "interr./rel. pron.",
            "tbl": [["Declension", ["Case", "Form"], [["Nom", "was"], ["Acc", "was"], ["Dat", "— (womit / wozu)"], ["Gen", "wessen"]]]],
        },
        ("kein", "r"): {
            "t": "neg. det.",
            "tbl": [["Declension", ["Case", "Masc.", "Fem.", "Neut.", "Plural"], [
                ["Nom", "kein", "keine", "kein", "keine"],
                ["Acc", "keinen", "keine", "kein", "keine"],
                ["Dat", "keinem", "keiner", "keinem", "keinen"],
                ["Gen", "keines", "keiner", "keines", "keiner"],
            ]]],
        },
        ("ich", "r"): {"t": "1sg pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "ich"], ["Acc", "mich"], ["Dat", "mir"], ["Gen", "meiner"]]]]},
        ("du", "r"): {"t": "2sg pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "du"], ["Acc", "dich"], ["Dat", "dir"], ["Gen", "deiner"]]]]},
        ("er", "r"): {"t": "3sg m. pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "er"], ["Acc", "ihn"], ["Dat", "ihm"], ["Gen", "seiner"]]]]},
        ("sie", "r"): {"t": "3rd / formal pron.", "tbl": [["Declension", ["Case", "she (3sg)", "they (3pl)", "you (formal)"], [["Nom", "sie", "sie", "Sie"], ["Acc", "sie", "sie", "Sie"], ["Dat", "ihr", "ihnen", "Ihnen"], ["Gen", "ihrer", "ihrer", "Ihrer"]]]]},
        ("es", "r"): {"t": "3sg n. pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "es"], ["Acc", "es"], ["Dat", "ihm"], ["Gen", "seiner"]]]]},
        ("wir", "r"): {"t": "1pl pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "wir"], ["Acc", "uns"], ["Dat", "uns"], ["Gen", "unser"]]]]},
        ("ihr", "r"): {"t": "2pl / poss. pron.", "tbl": [["Personal (2pl)", ["Case", "Form"], [["Nom", "ihr"], ["Acc", "euch"], ["Dat", "euch"], ["Gen", "euer"]]], ["Possessive (her / their / formal Your)", ["Case", "Masc.", "Fem.", "Neut.", "Plural"], [["Nom", "ihr", "ihre", "ihr", "ihre"], ["Acc", "ihren", "ihre", "ihr", "ihre"], ["Dat", "ihrem", "ihrer", "ihrem", "ihren"], ["Gen", "ihres", "ihrer", "ihres", "ihrer"]]]]},
        ("wer", "r"): {"t": "interr. pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "wer"], ["Acc", "wen"], ["Dat", "wem"], ["Gen", "wessen"]]]]},
    },
    "cs": {
        ("já", "r"): {"t": "1sg pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "já"], ["Gen", "mě / mne"], ["Dat", "mi / mně"], ["Acc", "mě / mne"], ["Loc", "mně"], ["Inst", "mnou"]]]]},
        ("ty", "r"): {"t": "2sg pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "ty"], ["Gen", "tě / tebe"], ["Dat", "ti / tobě"], ["Acc", "tě / tebe"], ["Loc", "tobě"], ["Inst", "tebou"]]]]},
        ("on", "r"): {"t": "3rd pron.", "tbl": [["Singular & Plural", ["Case", "on (m.)", "ono (n.)", "ona (f.)", "oni / ony (pl.)"], [
            ["Nom", "on", "ono", "ona", "oni / ony / ona"],
            ["Gen", "ho / jeho / něho", "ho / jeho / něho", "jí / ní", "jich / nich"],
            ["Dat", "mu / jemu / němu", "mu / jemu / němu", "jí / ní", "jim / nim"],
            ["Acc", "ho / jeho / něho", "je / ho / ně", "ji / ni", "je / ně"],
            ["Loc", "něm", "něm", "ní", "nich"],
            ["Inst", "jím / ním", "jím / ním", "jí / ní", "jimi / nimi"],
        ]]]},
        ("my", "r"): {"t": "1pl pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "my"], ["Gen", "nás"], ["Dat", "nám"], ["Acc", "nás"], ["Loc", "nás"], ["Inst", "námi"]]]]},
        ("vy", "r"): {"t": "2pl/formal pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "vy"], ["Gen", "vás"], ["Dat", "vám"], ["Acc", "vás"], ["Loc", "vás"], ["Inst", "vámi"]]]]},
        ("se", "r"): {"t": "refl. pron.", "tbl": [["Declension", ["Case", "Form"], [["Gen", "sebe"], ["Dat", "si / sobě"], ["Acc", "se / sebe"], ["Loc", "sobě"], ["Inst", "sebou"]]]]},
        ("kdo", "r"): {"t": "interr. pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "kdo"], ["Gen", "koho"], ["Dat", "komu"], ["Acc", "koho"], ["Loc", "kom"], ["Inst", "kým"]]]]},
        ("co", "r"): {"t": "interr. pron.", "tbl": [["Declension", ["Case", "Form"], [["Nom", "co"], ["Gen", "čeho"], ["Dat", "čemu"], ["Acc", "co"], ["Loc", "čem"], ["Inst", "čím"]]]]},
    },
    "es": {
        ("el", "d"): {"t": "def. art.", "tbl": [["Definite Article", ["Number", "Masculine", "Feminine", "Neuter"], [["Singular", "el", "la", "lo"], ["Plural", "los", "las", "—"]]]]},
        ("un", "d"): {"t": "indef. art.", "tbl": [["Indefinite Article", ["Number", "Masculine", "Feminine"], [["Singular", "un", "una"], ["Plural", "unos", "unas"]]]]},
        ("yo", "r"): {"t": "1sg pron.", "tbl": [["Forms", ["Function", "Form"], [["Subject", "yo"], ["Direct / Indirect / Refl.", "me"], ["After preposition", "mí / conmigo"]]]]},
        ("tú", "r"): {"t": "2sg pron.", "tbl": [["Forms", ["Function", "Form"], [["Subject", "tú"], ["Direct / Indirect / Refl.", "te"], ["After preposition", "ti / contigo"]]]]},
        ("él", "r"): {"t": "3rd pron.", "tbl": [["Forms", ["Function", "Masc.", "Fem.", "Neuter"], [["Subject sg.", "él", "ella", "ello"], ["Subject pl.", "ellos", "ellas", "—"], ["Direct obj.", "lo / los", "la / las", "lo"], ["Indirect obj.", "le / les (se)", "le / les (se)", "le (se)"]]]]},
        ("nosotros", "r"): {"t": "1pl pron.", "tbl": [["Forms", ["Function", "Form"], [["Subject", "nosotros / nosotras"], ["Object / Refl.", "nos"]]]]},
        ("vosotros", "r"): {"t": "2pl pron.", "tbl": [["Forms", ["Function", "Form"], [["Subject", "vosotros / vosotras"], ["Object / Refl.", "os"]]]]},
        ("usted", "r"): {"t": "formal pron.", "tbl": [["Forms", ["Number", "Form"], [["Singular", "usted"], ["Plural", "ustedes"]]]]},
        ("se", "r"): {"t": "refl. pron.", "tbl": [["Forms", ["Function", "Form"], [["Clitic", "se"], ["After preposition", "sí / consigo"]]]]},
        ("este", "r"): {"t": "dem. pron.", "tbl": [["Forms", ["Number", "Masc.", "Fem.", "Neuter"], [["Singular", "este / éste", "esta / ésta", "esto"], ["Plural", "estos / éstos", "estas / éstas", "—"]]]]},
        ("ese", "r"): {"t": "dem. pron.", "tbl": [["Forms", ["Number", "Masc.", "Fem.", "Neuter"], [["Singular", "ese / ése", "esa / ésa", "eso"], ["Plural", "esos / ésos", "esas / ésas", "—"]]]]},
        ("aquel", "r"): {"t": "dem. pron.", "tbl": [["Forms", ["Number", "Masc.", "Fem.", "Neuter"], [["Singular", "aquel / aquél", "aquella / aquélla", "aquello"], ["Plural", "aquellos / aquéllos", "aquellas / aquéllas", "—"]]]]},
    },
    "fr": {
        ("le", "d"): {"t": "def. art.", "tbl": [["Definite Article", ["Number", "Masculine", "Feminine", "Before vowel / mute h"], [["Singular", "le", "la", "l'"], ["Plural", "les", "les", "les"], ["With à", "au", "à la", "à l' / aux (pl.)"], ["With de", "du", "de la", "de l' / des (pl.)"]]]]},
        ("un", "d"): {"t": "indef. art.", "tbl": [["Indefinite Article", ["Number", "Masculine", "Feminine"], [["Singular", "un", "une"], ["Plural", "des", "des"], ["After negation", "de / d'", "de / d'"]]]]},
        ("du", "d"): {"t": "part. art.", "tbl": [["Partitive Article", ["Number", "Masculine", "Feminine", "Before vowel / mute h"], [["Singular", "du", "de la", "de l'"], ["Plural", "des", "des", "des"], ["After negation", "de / d'", "de / d'", "d'"]]]]},
        ("je", "r"): {"t": "1sg pron.", "tbl": [["Forms", ["Function", "Form"], [["Subject", "je / j'"], ["Direct / Indirect / Refl.", "me / m'"], ["Tonic (stressed / after prep.)", "moi"]]]]},
        ("tu", "r"): {"t": "2sg pron.", "tbl": [["Forms", ["Function", "Form"], [["Subject", "tu"], ["Direct / Indirect / Refl.", "te / t'"], ["Tonic (stressed / after prep.)", "toi"]]]]},
        ("il", "r"): {"t": "3rd pron.", "tbl": [["Forms", ["Function", "Masc.", "Fem."], [["Subject sg.", "il", "elle"], ["Subject pl.", "ils", "elles"], ["Direct obj. sg. / pl.", "le (l') / les", "la (l') / les"], ["Indirect obj. sg. / pl.", "lui / leur", "lui / leur"], ["Tonic sg. / pl.", "lui / eux", "elle / elles"]]]]},
        ("on", "r"): {"t": "indef. pron.", "tbl": [["Forms", ["Function", "Form"], [["Subject (3sg verb)", "on"], ["Reflexive", "se / s'"], ["Tonic", "soi"]]]]},
        ("nous", "r"): {"t": "1pl pron.", "tbl": [["Forms", ["Function", "Form"], [["Subject / Object / Tonic", "nous"]]]]},
        ("vous", "r"): {"t": "2pl / formal pron.", "tbl": [["Forms", ["Function", "Form"], [["Subject / Object / Tonic", "vous"]]]]},
        ("se", "r"): {"t": "refl. pron.", "tbl": [["Forms", ["Function", "Form"], [["Clitic", "se / s'"], ["Tonic (after prep.)", "soi"]]]]},
        ("mon", "r"): {"t": "poss. det.", "tbl": [["Possessive (my)", ["Masc. sg. / vowel", "Fem. sg.", "Plural"], [["mon", "ma (mon + vowel)", "mes"]]]]},
        ("ton", "r"): {"t": "poss. det.", "tbl": [["Possessive (your, sg.)", ["Masc. sg. / vowel", "Fem. sg.", "Plural"], [["ton", "ta (ton + vowel)", "tes"]]]]},
        ("son", "r"): {"t": "poss. det.", "tbl": [["Possessive (his / her / its)", ["Masc. sg. / vowel", "Fem. sg.", "Plural"], [["son", "sa (son + vowel)", "ses"]]]]},
        ("notre", "r"): {"t": "poss. det.", "tbl": [["Possessive (our)", ["Singular", "Plural"], [["notre", "nos"]]]]},
        ("votre", "r"): {"t": "poss. det.", "tbl": [["Possessive (your, pl./formal)", ["Singular", "Plural"], [["votre", "vos"]]]]},
        ("leur", "r"): {"t": "poss. / obj. pron.", "tbl": [["Forms", ["Singular", "Plural"], [["Possessive det. (their)", "leur", "leurs"], ["Indirect object (to them)", "leur", "—"]]]]},
        ("ce", "r"): {"t": "dem. det.", "tbl": [["Demonstrative", ["Masc. sg.", "Masc. + vowel/h", "Fem. sg.", "Plural"], [["ce", "cet", "cette", "ces"]]]]},
        ("celui", "r"): {"t": "dem. pron.", "tbl": [["Demonstrative Pronoun", ["Number", "Masculine", "Feminine"], [["Singular", "celui (-ci / -là)", "celle (-ci / -là)"], ["Plural", "ceux (-ci / -là)", "celles (-ci / -là)"]]]]},
        ("lequel", "r"): {"t": "rel./interr. pron.", "tbl": [["Declension", ["Form", "Masc. sg.", "Fem. sg.", "Masc. pl.", "Fem. pl."], [["Base", "lequel", "laquelle", "lesquels", "lesquelles"], ["With à", "auquel", "à laquelle", "auxquels", "auxquelles"], ["With de", "duquel", "de laquelle", "desquels", "desquelles"]]]]},
    },
}

# Add German possessive & der-word templates dynamically
for _stem, _tag in [
    ("mein", "poss. pron."), ("dein", "poss. pron."), ("sein", "poss. pron."), ("unser", "poss. pron."), ("euer", "poss. pron."),
]:
    _base = "eur" if _stem == "euer" else _stem
    CLOSED_TABLES["de"][(_stem, "r")] = {
        "t": _tag,
        "tbl": [["Declension", ["Case", "Masc.", "Fem.", "Neut.", "Plural"], [
            ["Nom", _stem, f"{_base}e", _stem, f"{_base}e"],
            ["Acc", f"{_base}en", f"{_base}e", _stem, f"{_base}e"],
            ["Dat", f"{_base}em", f"{_base}er", f"{_base}em", f"{_base}en"],
            ["Gen", f"{_base}es", f"{_base}er", f"{_base}es", f"{_base}er"],
        ]]],
    }
for _lem, _stem, _tag in [
    ("dieser", "dies", "dem. pron."), ("jeder", "jed", "indef. pron."), ("welcher", "welch", "interr./rel."),
    ("jener", "jen", "dem. pron."), ("mancher", "manch", "indef. pron."), ("solcher", "solch", "dem. pron."),
    ("all", "all", "quantifier"),
]:
    CLOSED_TABLES["de"][(_lem, "r")] = {
        "t": _tag,
        "tbl": [["Declension", ["Case", "Masc.", "Fem.", "Neut.", "Plural"], [
            ["Nom", f"{_stem}er", f"{_stem}e", f"{_stem}es", f"{_stem}e"],
            ["Acc", f"{_stem}en", f"{_stem}e", f"{_stem}es", f"{_stem}e"],
            ["Dat", f"{_stem}em", f"{_stem}er", f"{_stem}em", f"{_stem}en"],
            ["Gen", f"{_stem}es", f"{_stem}er", f"{_stem}es", f"{_stem}er"],
        ]]],
    }


# =============================================================================
# 1. POLISH BUILDER (Morfeusz2 SGJP)
# =============================================================================

PL_CASES = ["nom", "gen", "dat", "acc", "inst", "loc", "voc"]
PL_ADJ_CASES = ["nom", "gen", "dat", "acc", "inst", "loc", "voc"]


def build_polish(
    freq: Counter,
    attested: Dict[Tuple[str, str], Counter],
    glossary: Dict[str, str],
    modern_gloss: Dict[Tuple[str, str], str],
    modern_gender: Dict[str, str],
    extra_meta: Dict[Tuple[str, str], dict],
):
    import morfeusz2
    morf = morfeusz2.Morfeusz()
    entries: Dict[str, dict] = {}
    rev: Dict[str, List[str]] = {}
    index_rows: List[list] = []

    # Ensure all closed pronouns are included
    for key in CLOSED_TABLES["pl"]:
        freq[key] = max(freq[key], 5000)

    for (lemma, kind), cnt in freq.most_common():
        key_str = f"{lemma}|{kind}"
        gloss = pick_entry_gloss(lemma, kind, modern_gloss, glossary)
        att_forms = [w for w, _ in attested.get((lemma, kind), Counter()).most_common(40)]

        if (lemma, kind) in CLOSED_TABLES["pl"]:
            entry = dict(CLOSED_TABLES["pl"][(lemma, kind)])
            entries[key_str] = entry
            all_f = list(att_forms)
            for _, _, rows in entry["tbl"]:
                for row in rows:
                    all_f.extend(row[1:])
            add_rev_forms(rev, key_str, lemma, all_f)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])
            continue

        gen = morf.generate(lemma)
        # Filter to exact lemma (strip Morfeusz homonym ":v1" suffix)
        lem_low = lemma.lower()
        gen_exact = [g for g in gen if g[1].split(":")[0].lower() == lem_low]
        if not gen_exact:
            gen_exact = gen

        entry: Optional[dict] = None
        rev_forms: List[str] = list(att_forms)

        if kind == "v":
            pr = [""] * 6
            fu = [""] * 6
            pa_nagl_m = ""
            pa_agl_m = ""
            pa_f = ""
            pa_n = ""
            pa_mp = ""
            pa_fp = ""
            im = [""] * 3
            pt = [""] * 6  # [pact, ppas, pcon, pant, imps, ger]
            aspect = ""

            for form, _, tag, qualifiers, _ in gen_exact:
                # Skip archaic/colloquial qualifiers when standard form exists
                is_std = not qualifiers or "pot." not in qualifiers
                parts = tag.split(":")
                pos = parts[0]
                if not aspect:
                    if "perf" in parts:
                        aspect = "perf."
                    elif "imperf" in parts:
                        aspect = "impf."

                if pos == "fin" and len(parts) >= 3:
                    idx = {"sg:pri": 0, "sg:sec": 1, "sg:ter": 2, "pl:pri": 3, "pl:sec": 4, "pl:ter": 5}.get(f"{parts[1]}:{parts[2]}")
                    if idx is not None and (not pr[idx] or is_std):
                        pr[idx] = form
                elif pos == "bedzie" and len(parts) >= 3:
                    idx = {"sg:pri": 0, "sg:sec": 1, "sg:ter": 2, "pl:pri": 3, "pl:sec": 4, "pl:ter": 5}.get(f"{parts[1]}:{parts[2]}")
                    if idx is not None and not fu[idx]:
                        fu[idx] = form
                elif pos == "praet" and len(parts) >= 3:
                    num, g = parts[1], parts[2]
                    if num == "sg":
                        if "m1" in g:
                            if "agl" in parts and not pa_agl_m:
                                pa_agl_m = form
                            elif "nagl" in parts and not pa_nagl_m:
                                pa_nagl_m = form
                            elif "agl" not in parts and not pa_nagl_m:
                                pa_nagl_m = form
                        elif g == "f" and not pa_f:
                            pa_f = form
                        elif g == "n" and not pa_n:
                            pa_n = form
                    elif num == "pl":
                        if g == "m1" and not pa_mp:
                            pa_mp = form
                        elif ("f" in g or "m2" in g) and not pa_fp:
                            pa_fp = form
                elif pos == "impt" and len(parts) >= 3:
                    idx = {"sg:sec": 0, "pl:pri": 1, "pl:sec": 2}.get(f"{parts[1]}:{parts[2]}")
                    if idx is not None and not im[idx]:
                        im[idx] = form
                elif pos == "pact" and "sg" in parts and "nom" in tag and "m1" in tag and "aff" in parts and not pt[0]:
                    pt[0] = form
                elif pos == "ppas" and "sg" in parts and "nom" in tag and "m1" in tag and "aff" in parts and not pt[1]:
                    pt[1] = form
                elif pos == "pcon" and not pt[2]:
                    pt[2] = form
                elif pos == "pant" and not pt[3]:
                    pt[3] = form
                elif pos == "imps" and not pt[4]:
                    pt[4] = form
                elif pos == "ger" and "sg" in parts and "nom" in tag and "aff" in parts and not pt[5]:
                    pt[5] = form

            if any(pr) or pa_nagl_m or pa_f:
                pa_m_stem = pa_agl_m or pa_nagl_m
                pa = [pa_nagl_m, pa_m_stem, pa_f, pa_n, pa_mp, pa_fp]
                entry = {"k": "v", "pr": pr, "pa": pa, "im": im, "pt": pt}
                if aspect:
                    entry["t"] = aspect
                if any(fu):
                    entry["fu"] = fu
                rev_forms.extend(pr + fu + im + pt)
                # Also index fused past forms so reverse-lookup finds chciałem/chciałaś/chcieliśmy/mógł/mogłem!
                if pa_nagl_m:
                    rev_forms.append(pa_nagl_m)
                if pa_m_stem:
                    rev_forms.extend([pa_m_stem + "em", pa_m_stem + "eś", pa_m_stem + "bym", pa_m_stem + "byś", pa_m_stem + "by"])
                if pa_f:
                    rev_forms.extend([pa_f, pa_f + "m", pa_f + "ś", pa_f + "bym", pa_f + "byś", pa_f + "by"])
                if pa_n:
                    rev_forms.extend([pa_n, pa_n + "by"])
                if pa_mp:
                    rev_forms.extend([pa_mp, pa_mp + "śmy", pa_mp + "ście", pa_mp + "byśmy", pa_mp + "byście", pa_mp + "by"])
                if pa_fp:
                    rev_forms.extend([pa_fp, pa_fp + "śmy", pa_fp + "ście", pa_fp + "byśmy", pa_fp + "byście", pa_fp + "by"])

        elif kind == "n":
            # Disambiguate Morfeusz2 noun homonyms (e.g. pies:Sm2 'dog' vs pies:Sm1 slang 'cop',
            # kot:Sm2 'cat' vs kot:Sm1, król:Sm1 'king' vs król:Sm2 'chess king') using corpus form frequencies!
            att_counter = attested.get((lemma, kind), Counter())
            by_hom: Dict[str, List[tuple]] = defaultdict(list)
            for item in gen_exact:
                parts = item[2].split(":")
                if parts[0] != "subst" or len(parts) < 4:
                    continue
                if "depr" in parts or (item[3] and "przest." in item[3]):
                    continue
                by_hom[item[1]].append(item)

            chosen_items = gen_exact
            g_hint = modern_gender.get(lemma, "")
            hint_code = {"m.pers.": "m1", "m.anim.": "m2", "m.inan.": "m3", "f.": "f", "n.": "n"}.get(g_hint, "")
            if len(by_hom) > 1:
                def _hom_score(hom_id: str, items: List[tuple]) -> Tuple[int, int, int, int]:
                    forms_set = {it[0].lower() for it in items}
                    att_hits = sum(c for w, c in att_counter.items() if w in forms_set)
                    # Distinguish specifically on plural/acc forms where m1 vs m2/m3 diverge
                    pl_forms = {it[0].lower() for it in items if ":pl:" in it[2]}
                    pl_hits = sum(c for w, c in att_counter.items() if w in pl_forms)
                    hint_match = 1 if (hint_code and any(f":{hint_code}" in it[2] for it in items)) else 0
                    # Mild tie-breaker: prefer standard m2/m3 over rare m1 homonyms when attested equally
                    is_m2_m3 = 1 if (":Sm2" in hom_id or ":Sm3" in hom_id) else 0
                    return (pl_hits, att_hits, hint_match, is_m2_m3)

                best_hom = max(by_hom.items(), key=lambda kv: _hom_score(kv[0], kv[1]))
                chosen_items = best_hom[1]
            elif len(by_hom) == 1:
                chosen_items = next(iter(by_hom.values()))

            # For dual-animacy nouns under one lemma (e.g. pieróg with both m2 & m3),
            # prioritize the Wiktionary-indicated animacy (m2 -> Acc sg 'pieroga') first!
            if hint_code and chosen_items:
                chosen_items = sorted(
                    chosen_items,
                    key=lambda it: 0
                    if (len(it[2].split(":")) >= 4 and hint_code in it[2].split(":")[3].split("."))
                    else 1,
                )

            sg = [""] * 7
            pl = [""] * 7
            gender = ""
            for form, _, tag, qualifiers, _ in chosen_items:
                parts = tag.split(":")
                if parts[0] != "subst" or len(parts) < 4:
                    continue
                if "depr" in parts or (qualifiers and "przest." in qualifiers):
                    continue
                num, case_str, g_str = parts[1], parts[2], parts[3]
                if not gender:
                    if "m1" in g_str:
                        gender = "m.pers."
                    elif "m2" in g_str:
                        gender = "m.anim."
                    elif "m3" in g_str:
                        gender = "m.inan."
                    elif "f" in g_str:
                        gender = "f."
                    elif "n" in g_str:
                        gender = "n."
                target = sg if num == "sg" else pl if num == "pl" else None
                if target is None:
                    continue
                for c_name in case_str.split("."):
                    if c_name in PL_CASES:
                        ci = PL_CASES.index(c_name)
                        if not target[ci]:
                            target[ci] = form
            if any(sg) or any(pl):
                entry = {"k": "n", "s": sg, "p": pl}
                if gender:
                    entry["t"] = gender
                rev_forms.extend(sg + pl)

        elif kind == "a":
            # 7 cases [N,G,D,A,I,L,V] x [m.sg., n.sg., f.sg., m.pl., non-m.pl.]
            grid = [[""] * 5 for _ in range(7)]
            acc_ms_anim = ""
            acc_ms_inan = ""
            cmp_form = ""
            sup_form = ""
            for form, _, tag, qualifiers, _ in gen_exact:
                parts = tag.split(":")
                if parts[0] != "adj" or len(parts) < 5:
                    continue
                num, case_str, g_str, deg = parts[1], parts[2], parts[3], parts[4]
                if deg == "com" and num == "sg" and "nom" in case_str and "m1" in g_str and not cmp_form:
                    cmp_form = form
                    continue
                if deg == "sup" and num == "sg" and "nom" in case_str and "m1" in g_str and not sup_form:
                    sup_form = form
                    continue
                if deg != "pos":
                    continue
                g_set = set(g_str.split("."))
                g_cols = []
                if num == "sg":
                    if g_set & {"m1", "m2", "m3"}:
                        g_cols.append(0)
                    if "n" in g_set:
                        g_cols.append(1)
                    if "f" in g_set:
                        g_cols.append(2)
                elif num == "pl":
                    if "m1" in g_set:
                        g_cols.append(3)
                    if "f" in g_set or "m2" in g_set:
                        g_cols.append(4)
                for c_name in case_str.split("."):
                    if c_name in PL_ADJ_CASES:
                        ci = PL_ADJ_CASES.index(c_name)
                        if num == "sg" and c_name == "acc":
                            if (g_set & {"m1", "m2"}) and not acc_ms_anim:
                                acc_ms_anim = form
                            if "m3" in g_set and not acc_ms_inan:
                                acc_ms_inan = form
                        for col in g_cols:
                            if not grid[ci][col]:
                                grid[ci][col] = form
            if acc_ms_anim and acc_ms_inan and acc_ms_anim != acc_ms_inan:
                grid[3][0] = f"{acc_ms_anim} / {acc_ms_inan}"
            elif acc_ms_anim or acc_ms_inan:
                grid[3][0] = acc_ms_anim or acc_ms_inan
            if any(any(r) for r in grid):
                entry = {"k": "a", "c": grid, "t": "adj."}
                if cmp_form or sup_form:
                    entry["cmp"] = [cmp_form, sup_form]
                    rev_forms.extend([cmp_form, sup_form])
                for r in grid:
                    for cell in r:
                        for part in cell.split("/"):
                            if part.strip():
                                rev_forms.append(part.strip())

        elif kind == "r":
            # Other pronouns (który, jaki, każdy, sam, nasz, wasz, żaden, etc.) decline like adj in Morfeusz2!
            grid = [[""] * 5 for _ in range(7)]
            acc_ms_anim = ""
            acc_ms_inan = ""
            for form, _, tag, _, _ in gen_exact:
                parts = tag.split(":")
                if parts[0] not in ("adj", "subst", "ppron12", "ppron3") or len(parts) < 4:
                    continue
                num, case_str, g_str = parts[1], parts[2], parts[3]
                g_set = set(g_str.split("."))
                g_cols = []
                if num == "sg":
                    if g_set & {"m1", "m2", "m3"}:
                        g_cols.append(0)
                    if "n" in g_set:
                        g_cols.append(1)
                    if "f" in g_set:
                        g_cols.append(2)
                elif num == "pl":
                    if "m1" in g_set:
                        g_cols.append(3)
                    if "f" in g_set or "m2" in g_set:
                        g_cols.append(4)
                for c_name in case_str.split("."):
                    if c_name in PL_ADJ_CASES:
                        ci = PL_ADJ_CASES.index(c_name)
                        if num == "sg" and c_name == "acc":
                            if (g_set & {"m1", "m2"}) and not acc_ms_anim:
                                acc_ms_anim = form
                            if "m3" in g_set and not acc_ms_inan:
                                acc_ms_inan = form
                        for col in g_cols:
                            if not grid[ci][col]:
                                grid[ci][col] = form
            if acc_ms_anim and acc_ms_inan and acc_ms_anim != acc_ms_inan:
                grid[3][0] = f"{acc_ms_anim} / {acc_ms_inan}"
            elif acc_ms_anim or acc_ms_inan:
                grid[3][0] = acc_ms_anim or acc_ms_inan
            if any(any(r) for r in grid):
                entry = {"k": "a", "c": grid, "t": "pron."}
                for r in grid:
                    for cell in r:
                        for part in cell.split("/"):
                            if part.strip():
                                rev_forms.append(part.strip())

        elif kind == "b":
            meta = extra_meta.get((lemma, kind), {})
            w_cmp = meta.get("cmp") or ["", ""]
            cmp_f, sup_f = "", ""
            for form, _, tag, _, _ in gen_exact:
                if tag == "adv:com" and not cmp_f:
                    cmp_f = form
                elif tag == "adv:sup" and not sup_f:
                    sup_f = form
            cmp_f = cmp_f or (w_cmp[0] if len(w_cmp) > 0 else "")
            sup_f = sup_f or (w_cmp[1] if len(w_cmp) > 1 else "")
            if cmp_f or sup_f:
                entry = {"k": "b", "cmp": [cmp_f, sup_f], "t": "adv."}
                rev_forms.extend([cmp_f, sup_f])
            else:
                entry = {"k": "b", "inv": 1, "t": "adv. · invariable"}

        elif kind == "x":
            meta = extra_meta.get((lemma, kind), {})
            subtag = meta.get("subtag") or "invariable"
            if subtag.startswith("prep."):
                cases_found: List[str] = []
                variants: List[str] = []
                for form, _, tag, _, _ in gen_exact:
                    parts = tag.split(":")
                    if parts[0] != "prep" or len(parts) < 2:
                        continue
                    for c_code in parts[1].split("."):
                        cl = PL_CASE_LABELS.get(c_code)
                        if cl and cl not in cases_found:
                            cases_found.append(cl)
                    if form.lower() != lemma.lower() and form.lower() not in variants:
                        variants.append(form.lower())
                tag_lbl = f"prep. · + {' / '.join(cases_found)}" if cases_found else subtag
                entry = {"k": "x", "inv": 1, "t": tag_lbl}
                if cases_found:
                    entry["gov"] = cases_found
                if variants:
                    entry["var"] = variants
                    rev_forms.extend(variants)
            elif subtag.startswith("num."):
                # Declined Polish cardinal numerals (dwa, trzy, cztery, pięć, sto...)
                pl_num_cases = ["nom", "gen", "dat", "acc", "inst", "loc"]
                pl_num_labels = ["Nom", "Gen", "Dat", "Acc", "Inst", "Loc"]
                m1_forms = [""] * 6
                non_m1_forms = [""] * 6
                for form, _, tag, _, _ in gen_exact:
                    parts = tag.split(":")
                    if parts[0] != "num" or len(parts) < 4 or "col" in parts:
                        continue
                    c_str, g_str = parts[2], parts[3]
                    g_set = set(g_str.split("."))
                    for c_code in c_str.split("."):
                        if c_code in pl_num_cases:
                            ci = pl_num_cases.index(c_code)
                            if "m1" in g_set and not m1_forms[ci]:
                                m1_forms[ci] = form
                            if (g_set & {"f", "m2", "m3", "n"}) and not non_m1_forms[ci]:
                                non_m1_forms[ci] = form
                if any(m1_forms) or any(non_m1_forms):
                    rows = [
                        [pl_num_labels[i], m1_forms[i] or "—", non_m1_forms[i] or "—"]
                        for i in range(6)
                    ]
                    entry = {"t": "num.", "tbl": [["Numeral Declension", ["Case", "m.pers.", "non-m.pers."], rows]]}
                    rev_forms.extend([f for f in m1_forms + non_m1_forms if f])
                else:
                    entry = {"k": "x", "inv": 1, "t": "num. · invariable"}
            else:
                entry = {"k": "x", "inv": 1, "t": subtag}

        if entry is None and att_forms:
            entry = {"k": kind, "att": att_forms[:24]}

        if entry is not None:
            entries[key_str] = entry
            add_rev_forms(rev, key_str, lemma, rev_forms)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])

    return index_rows, entries, rev


# =============================================================================
# 2. CZECH BUILDER (MorphoDiTa / MorfFlex CZ 2.0)
# =============================================================================

CS_TAGGER_PATH = (
    RAW_DIR
    / "morphodita-cs"
    / "czech-morfflex2.0-pdtc1.0-220710"
    / "czech-morfflex2.0-pdtc1.0-220710.tagger"
)

# Suppletive Czech adjective comparatives/superlatives stored under separate lemmas in MorfFlex CZ
CS_ADJ_CMP: Dict[str, List[str]] = {
    "dobrý": ["lepší", "nejlepší"],
    "špatný": ["horší / špatnější", "nejhorší / nejšpatnější"],
    "zlý": ["horší / zlejší", "nejhorší / nejzlejší"],
    "veliký": ["větší", "největší"],
}


def build_czech(
    freq: Counter,
    attested: Dict[Tuple[str, str], Counter],
    glossary: Dict[str, str],
    modern_gloss: Dict[Tuple[str, str], str],
    modern_gender: Dict[str, str],
    extra_meta: Dict[Tuple[str, str], dict],
):
    from ufal.morphodita import Tagger, TaggedLemmasForms
    tagger = Tagger.load(str(CS_TAGGER_PATH))
    morpho = tagger.getMorpho()

    entries: Dict[str, dict] = {}
    rev: Dict[str, List[str]] = {}
    index_rows: List[list] = []

    for key in CLOSED_TABLES["cs"]:
        freq[key] = max(freq[key], 5000)

    for (lemma, kind), cnt in freq.most_common():
        key_str = f"{lemma}|{kind}"
        gloss = pick_entry_gloss(lemma, kind, modern_gloss, glossary)
        att_forms = [w for w, _ in attested.get((lemma, kind), Counter()).most_common(40)]

        if (lemma, kind) in CLOSED_TABLES["cs"]:
            entry = dict(CLOSED_TABLES["cs"][(lemma, kind)])
            entries[key_str] = entry
            all_f = list(att_forms)
            for _, _, rows in entry["tbl"]:
                for row in rows:
                    all_f.extend(row[1:])
            add_rev_forms(rev, key_str, lemma, all_f)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])
            continue

        fl = TaggedLemmasForms()
        morpho.generate(lemma, "", morpho.NO_GUESSER, fl)
        all_gen: List[Tuple[str, str]] = []
        want_neg = False
        for lg in fl:
            short_l = re.split(r"[-_`^]", lg.lemma, maxsplit=1)[0]
            if short_l.lower() != lemma.lower():
                continue
            for f in lg.forms:
                all_gen.append((f.form, f.tag))

        # MorfFlex CZ stores negated nouns/adjectives (nepravost, nečistý) under the affirmative stem with tag[10]=='N'
        if not all_gen and lemma.lower().startswith("ne") and len(lemma) > 4:
            pos_stem = lemma[2:]
            fl2 = TaggedLemmasForms()
            morpho.generate(pos_stem, "", morpho.NO_GUESSER, fl2)
            for lg in fl2:
                short_l = re.split(r"[-_`^]", lg.lemma, maxsplit=1)[0]
                if short_l.lower() != pos_stem.lower():
                    continue
                for f in lg.forms:
                    if len(f.tag) >= 15 and f.tag[10] == "N":
                        all_gen.append((f.form, f.tag))
            if all_gen:
                want_neg = True
        neg_flag = "N" if want_neg else "A"

        entry: Optional[dict] = None
        rev_forms: List[str] = list(att_forms)

        if kind == "v":
            pr = [""] * 6
            fu = [""] * 6
            pa = [""] * 5  # [m.sg, f.sg, n.sg, m.pl, non-m.pl]
            im = [""] * 3
            pt = [""] * 6  # [ppas_m, ppas_f, ppas_n, pact, tr_pres, tr_past]
            aspect = ""

            # Prefer standard style (tag[14] == '-') and non-clitic (tag[13] == '-')
            sorted_gen = sorted(all_gen, key=lambda x: (0 if x[1][14] == "-" else 1, 0 if x[1][13] == "-" else 1))
            for form, tag in sorted_gen:
                if len(tag) < 15 or tag[10] != neg_flag:
                    continue
                t2 = tag[:2]
                if not aspect and tag[12] in ("P", "I"):
                    aspect = "perf." if tag[12] == "P" else "impf."

                if t2 == "VB" and tag[13] == "-":
                    idx = {"S1": 0, "S2": 1, "S3": 2, "P1": 3, "P2": 4, "P3": 5}.get(f"{tag[3]}{tag[7]}")
                    if idx is not None:
                        if tag[8] == "F":
                            if not fu[idx]:
                                fu[idx] = form
                        elif not pr[idx]:
                            pr[idx] = form
                elif t2 == "Vp" and tag[13] == "-":
                    g, num = tag[2], tag[3]
                    if num == "S" and g in ("Y", "M", "I") and not pa[0]:
                        pa[0] = form
                    elif g in ("Q", "F") and not pa[1]:
                        pa[1] = form
                    elif num == "S" and g == "N" and not pa[2]:
                        pa[2] = form
                    elif num == "P" and g == "M" and not pa[3]:
                        pa[3] = form
                    elif num == "P" and g in ("T", "F", "I") and not pa[4]:
                        pa[4] = form
                elif t2 == "Vi":
                    idx = {"S2": 0, "P1": 1, "P2": 2}.get(f"{tag[3]}{tag[7]}")
                    if idx is not None and not im[idx]:
                        im[idx] = form
                elif t2 == "Vs":
                    if tag[2] in ("Y", "M") and tag[3] == "S" and not pt[0]:
                        pt[0] = form
                    elif tag[2] in ("Q", "F") and not pt[1]:
                        pt[1] = form
                    elif tag[2] == "N" and tag[3] == "S" and not pt[2]:
                        pt[2] = form
                elif t2 == "Ve" and tag[2] in ("Y", "M") and tag[3] == "S" and not pt[4]:
                    pt[4] = form
                elif t2 == "Vm" and tag[2] in ("Y", "M") and tag[3] == "S" and not pt[5]:
                    pt[5] = form

            # Derive active adjectival participle (-ící/-oucí) from 3pl present if present
            if pr[5] and not pt[3]:
                p3 = pr[5]
                if p3.endswith(("í", "ou", "ají", "ějí", "ují")):
                    pt[3] = p3 + "cí"

            # Special-case 'být' present forms (jsem/jsi/je/jsme/jste/jsou)
            if lemma == "být":
                pr = ["jsem", "jsi", "je", "jsme", "jste", "jsou"]

            if any(pr) or any(pa):
                entry = {"k": "v", "pr": pr, "pa": pa, "im": im, "pt": pt}
                if aspect:
                    entry["t"] = aspect
                if any(fu) and lemma == "být":
                    entry["fu"] = fu
                rev_forms.extend(pr + fu + pa + im + pt)

        elif kind == "n":
            sg = [""] * 7  # 1..7: N,G,D,A,V,L,I
            pl = [""] * 7
            gender = ""
            sorted_gen = sorted(all_gen, key=lambda x: (0 if x[1][14] == "-" else 1))
            for form, tag in sorted_gen:
                if len(tag) < 15 or not tag.startswith("NN") or tag[10] != neg_flag:
                    continue
                g, num, c = tag[2], tag[3], tag[4]
                if not gender and num == "S":
                    gender = {"M": "m.anim.", "I": "m.inan.", "F": "f.", "N": "n."}.get(g, "")
                if c not in "1234567":
                    continue
                ci = int(c) - 1
                if num == "S" and not sg[ci]:
                    sg[ci] = form
                elif num == "P" and not pl[ci]:
                    pl[ci] = form
            if not gender:
                for _, tag in sorted_gen:
                    if tag.startswith("NN"):
                        gender = {"M": "m.anim.", "I": "m.inan.", "F": "f.", "N": "n."}.get(tag[2], "")
                        if gender:
                            break
            if any(sg) or any(pl):
                entry = {"k": "n", "s": sg, "p": pl}
                if gender:
                    entry["t"] = gender
                rev_forms.extend(sg + pl)

        elif kind in ("a", "r"):
            # 7 cases [1,2,3,4,5,6,7] x [m.sg, n.sg, f.sg, m.pl, non-m.pl]
            cs_case_map = {"1": 0, "2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "7": 6}
            grid = [[""] * 5 for _ in range(7)]
            acc_ms_anim = ""
            acc_ms_inan = ""
            cmp_form = ""
            sup_form = ""
            # Prefer standard style (tag[14] == '-') and non-clitic (tag[13] == '-')
            sorted_gen = sorted(
                all_gen,
                key=lambda x: (
                    0 if len(x[1]) >= 15 and x[1][14] == "-" else 1,
                    0 if len(x[1]) >= 15 and x[1][13] == "-" else 1,
                ),
            )
            # Detect target degree for adjective lemmas (positive '1', possessive '-', or comparative-only lemma like 'lepší' '2')
            has_pos_adj = any(len(t) >= 15 and t.startswith("AA") and t[10] == neg_flag and t[9] == "1" for _, t in sorted_gen)
            for form, tag in sorted_gen:
                if len(tag) < 15 or tag[13] != "-":
                    continue
                if kind == "a":
                    if tag.startswith("AA"):
                        if tag[10] != neg_flag:
                            continue
                    elif tag.startswith("AU"):
                        # Possessive adjectives (otcův, matčin) use '-' in tag[10]
                        if want_neg:
                            continue
                    else:
                        continue
                    deg = tag[9]
                    if tag.startswith("AA") and has_pos_adj:
                        if deg == "2" and tag[2] == "M" and tag[3] == "S" and tag[4] == "1" and not cmp_form:
                            cmp_form = form
                            continue
                        if deg == "3" and tag[2] == "M" and tag[3] == "S" and tag[4] == "1" and not sup_form:
                            sup_form = form
                            continue
                        if deg != "1":
                            continue
                    elif tag.startswith("AA") and not has_pos_adj:
                        if deg == "3" and tag[2] == "M" and tag[3] == "S" and tag[4] == "1" and not sup_form:
                            sup_form = form
                            continue
                        if deg != "2":
                            continue
                else:
                    if not tag.startswith(("P", "AO")):
                        continue

                g, num, c = tag[2], tag[3], tag[4]
                if c not in cs_case_map:
                    continue
                ci = cs_case_map[c]
                if num == "S":
                    if c == "4":
                        if g == "M" and not acc_ms_anim:
                            acc_ms_anim = form
                        if g in ("I", "Y", "Z") and not acc_ms_inan:
                            acc_ms_inan = form
                    if g in ("M", "I", "Y", "Z", "X") and not grid[ci][0]:
                        grid[ci][0] = form
                    if g in ("N", "Z", "H", "X") and not grid[ci][1]:
                        grid[ci][1] = form
                    if g in ("F", "Q", "H", "X") and not grid[ci][2]:
                        grid[ci][2] = form
                elif num == "P":
                    if g in ("M", "Y", "X") and not grid[ci][3]:
                        grid[ci][3] = form
                    if g in ("F", "I", "T", "H", "X") and not grid[ci][4]:
                        grid[ci][4] = form

            if acc_ms_anim and acc_ms_inan and acc_ms_anim != acc_ms_inan:
                grid[3][0] = f"{acc_ms_anim} / {acc_ms_inan}"
            elif acc_ms_anim or acc_ms_inan:
                grid[3][0] = acc_ms_anim or acc_ms_inan

            if kind == "a" and lemma.lower() in CS_ADJ_CMP:
                cmp_form, sup_form = CS_ADJ_CMP[lemma.lower()]

            if any(any(r) for r in grid):
                adj_tag = "poss. adj." if any(t.startswith("AU") for _, t in sorted_gen) else ("comp. adj." if (kind == "a" and not has_pos_adj) else "adj.")
                entry = {"k": "a", "c": grid, "t": adj_tag if kind == "a" else "pron."}
                if cmp_form or sup_form:
                    entry["cmp"] = [cmp_form, sup_form]
                    for cf in (cmp_form, sup_form):
                        for part in cf.split("/"):
                            if part.strip():
                                rev_forms.append(part.strip())
                for r in grid:
                    for cell in r:
                        for part in cell.split("/"):
                            if part.strip():
                                rev_forms.append(part.strip())
            elif kind == "r":
                # Numberless/single-column pronouns (nic, něco, někdo, nikdo, což, kdož)
                cs_p_names = [("1", "Nom"), ("2", "Gen"), ("3", "Dat"), ("4", "Acc"), ("6", "Loc"), ("7", "Inst")]
                p_forms: Dict[str, str] = {}
                for form, tag in sorted_gen:
                    if len(tag) >= 15 and tag[0] == "P" and tag[4] in "123467" and tag[4] not in p_forms:
                        p_forms[tag[4]] = form
                if p_forms:
                    rows = [[label, p_forms.get(code, "—")] for code, label in cs_p_names]
                    entry = {"t": "pron.", "tbl": [["Declension", ["Case", "Form"], rows]]}
                    rev_forms.extend(p_forms.values())

        elif kind == "b":
            meta = extra_meta.get((lemma, kind), {})
            w_cmp = meta.get("cmp") or ["", ""]
            cmp_f, sup_f = "", ""
            for form, tag in all_gen:
                if len(tag) >= 15 and tag.startswith("Dg") and tag[10] == neg_flag and tag[14] == "-":
                    if tag[9] == "2" and not cmp_f:
                        cmp_f = form
                    elif tag[9] == "3" and not sup_f:
                        sup_f = form
            cmp_f = (w_cmp[0] if len(w_cmp) > 0 and w_cmp[0] else "") or cmp_f
            sup_f = (w_cmp[1] if len(w_cmp) > 1 and w_cmp[1] else "") or sup_f
            if cmp_f or sup_f:
                entry = {"k": "b", "cmp": [cmp_f, sup_f], "t": "adv."}
                rev_forms.extend([cmp_f, sup_f])
            else:
                entry = {"k": "b", "inv": 1, "t": "adv. · invariable"}

        elif kind == "x":
            meta = extra_meta.get((lemma, kind), {})
            subtag = meta.get("subtag") or "invariable"
            if subtag.startswith("prep."):
                cases_found: List[str] = []
                variants: List[str] = []
                for form, tag in all_gen:
                    if len(tag) >= 5 and tag[:2] in ("RR", "RV"):
                        cl = CS_CASE_LABELS.get(tag[4])
                        if cl and cl not in cases_found:
                            cases_found.append(cl)
                        if form.lower() != lemma.lower() and form.lower() not in variants:
                            variants.append(form.lower())
                tag_lbl = f"prep. · + {' / '.join(cases_found)}" if cases_found else subtag
                entry = {"k": "x", "inv": 1, "t": tag_lbl}
                if cases_found:
                    entry["gov"] = cases_found
                if variants:
                    entry["var"] = variants
                    rev_forms.extend(variants)
            elif subtag.startswith("num."):
                cs_num_names = [("1", "1. Nom"), ("2", "2. Gen"), ("3", "3. Dat"), ("4", "4. Acc"), ("6", "6. Loc"), ("7", "7. Inst")]
                n_forms: Dict[str, str] = {}
                sorted_gen = sorted(all_gen, key=lambda x: (0 if len(x[1]) >= 15 and x[1][14] == "-" else 1))
                for form, tag in sorted_gen:
                    if len(tag) >= 5 and tag[0] == "C" and tag[4] in "123467" and tag[4] not in n_forms:
                        n_forms[tag[4]] = form
                if len(n_forms) >= 2 and len(set(n_forms.values())) > 1:
                    rows = [[label, n_forms.get(code, "—")] for code, label in cs_num_names]
                    entry = {"t": "num.", "tbl": [["Numeral Declension", ["Case", "Form"], rows]]}
                    rev_forms.extend(n_forms.values())
                else:
                    entry = {"k": "x", "inv": 1, "t": "num. · invariable"}
            else:
                entry = {"k": "x", "inv": 1, "t": subtag}

        if entry is None and att_forms:
            entry = {"k": kind, "att": att_forms[:24]}

        if entry is not None:
            entries[key_str] = entry
            add_rev_forms(rev, key_str, lemma, rev_forms)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])

    return index_rows, entries, rev


# =============================================================================
# 3. GERMAN BUILDER (UniMorph deu + Prefix/Compound Decomposition + Rules)
# =============================================================================

DE_SEP_PREFIXES = sorted(
    [
        "zurück", "zusammen", "entgegen", "herunter", "hinunter", "herüber", "hinüber",
        "heraus", "hinaus", "herein", "hinein", "herauf", "hinauf", "herab", "hinab",
        "herbei", "hervor", "herum", "hinweg", "voraus", "vorbei", "vorher", "weiter",
        "wieder", "nieder", "entlang", "empor", "voran", "fort", "nach", "über", "unter",
        "durch", "auf", "aus", "bei", "dar", "ein", "her", "hin", "los", "mit", "vor",
        "weg", "ab", "an", "um", "zu",
    ],
    key=len,
    reverse=True,
)
DE_INSEP_PREFIXES = ("miss", "emp", "ent", "ver", "zer", "be", "er", "ge")


def _de_weak_verb(lemma: str) -> dict:
    """Deterministic German weak verb conjugator fallback."""
    if lemma.endswith("eln"):
        stem = lemma[:-1]  # handeln -> handel, 1sg handle
        s1 = lemma[:-3] + "le"
        e_buf = ""
    elif lemma.endswith("ern"):
        stem = lemma[:-1]
        s1 = stem + "e"
        e_buf = ""
    elif lemma.endswith("en"):
        stem = lemma[:-2]
        s1 = stem + "e"
        e_buf = "e" if (stem.endswith(("t", "d")) or re.search(r"[^lr][mn]$", stem)) else ""
    else:
        stem = lemma[:-1]
        s1 = stem + "e"
        e_buf = ""

    sib = stem.endswith(("s", "ß", "x", "z"))
    pr = [
        s1,
        stem + ("t" if sib else e_buf + "st"),
        stem + e_buf + "t",
        lemma,
        stem + e_buf + "t",
        lemma,
    ]
    p_stem = stem + e_buf + "t"
    pa = [p_stem + "e", p_stem + "est", p_stem + "e", p_stem + "en", p_stem + "et", p_stem + "en"]
    k1 = [stem + "e", stem + "est", stem + "e", lemma, stem + "et", lemma]
    k2 = list(pa)
    im = [stem + ("e" if e_buf else ""), stem + e_buf + "t", f"{lemma} Sie"]
    no_ge = lemma.endswith("ieren") or any(lemma.startswith(p) and len(lemma) > len(p) + 3 for p in DE_INSEP_PREFIXES)
    pp = ("" if no_ge else "ge") + stem + e_buf + "t"
    return {"k": "v", "pr": pr, "pa": pa, "k1": k1, "k2": k2, "im": im, "pt": [lemma + "d", pp], "t": "weak"}


def _de_verb_from_um(forms_list: List[Tuple[str, str]], lemma: str) -> Optional[dict]:
    fmap: Dict[str, str] = {}
    for form, feat in forms_list:
        if feat not in fmap:
            fmap[feat] = form
    pr = [
        fmap.get("V;IND;SG;1;PRS", ""),
        fmap.get("V;IND;SG;2;PRS", ""),
        fmap.get("V;IND;SG;3;PRS", ""),
        fmap.get("V;IND;PL;1;PRS", ""),
        fmap.get("V;IND;PL;2;PRS", ""),
        fmap.get("V;IND;PL;3;PRS", ""),
    ]
    pa = [
        fmap.get("V;IND;SG;1;PST", ""),
        fmap.get("V;IND;SG;2;PST", ""),
        fmap.get("V;IND;SG;3;PST", ""),
        fmap.get("V;IND;PL;1;PST", ""),
        fmap.get("V;IND;PL;2;PST", ""),
        fmap.get("V;IND;PL;3;PST", ""),
    ]
    k1 = [
        fmap.get("V;SBJV;SG;1;PRS", ""),
        fmap.get("V;SBJV;SG;2;PRS", ""),
        fmap.get("V;SBJV;SG;3;PRS", ""),
        fmap.get("V;SBJV;PL;1;PRS", ""),
        fmap.get("V;SBJV;PL;2;PRS", ""),
        fmap.get("V;SBJV;PL;3;PRS", ""),
    ]
    k2 = [
        fmap.get("V;SBJV;SG;1;PST", ""),
        fmap.get("V;SBJV;SG;2;PST", ""),
        fmap.get("V;SBJV;SG;3;PST", ""),
        fmap.get("V;SBJV;PL;1;PST", ""),
        fmap.get("V;SBJV;PL;2;PST", ""),
        fmap.get("V;SBJV;PL;3;PST", ""),
    ]
    if not any(pr) and not any(pa):
        return None
    p1 = fmap.get("V.PTCP;PRS", lemma + "d")
    p2 = fmap.get("V.PTCP;PST", "")
    # Derive imperatives cleanly
    if lemma == "sein":
        im = ["sei", "seid", "seien Sie"]
    elif lemma == "haben":
        im = ["hab", "habt", "haben Sie"]
    elif lemma == "werden":
        im = ["werde", "werdet", "werden Sie"]
    else:
        imp_sg = fmap.get("V;IMP;2;SG", "")
        if not imp_sg:
            # Strong e->i/ie verbs use 2sg stem without -st (sprichst -> sprich, siehst -> sieh)
            if pr[1].endswith("st") and pr[0] and pr[1][:3] != pr[0][:3] and "ä" not in pr[1]:
                imp_sg = pr[1][:-2]
            elif pr[0].endswith("e"):
                imp_sg = pr[0][:-1] if len(pr[0]) > 3 and not pr[0][:-1].endswith(("t", "d")) else pr[0]
            else:
                imp_sg = pr[0]
        imp_pl = fmap.get("V;IMP;2;PL", pr[4])
        im = [imp_sg, imp_pl, f"{lemma} Sie"]
    vtype = "strong" if (pa[0] and not pa[0].split()[0].endswith("te")) else "weak"
    if pr[0] and " " in pr[0]:
        vtype = "sep. " + vtype
    return {"k": "v", "pr": pr, "pa": pa, "k1": k1, "k2": k2, "im": im, "pt": [p1, p2], "t": vtype}


DE_EXTRA_VERBS: Dict[str, dict] = {
    "sein": {
        "k": "v",
        "pr": ["bin", "bist", "ist", "sind", "seid", "sind"],
        "pa": ["war", "warst", "war", "waren", "wart", "waren"],
        "k1": ["sei", "seiest", "sei", "seien", "seiet", "seien"],
        "k2": ["wäre", "wärest", "wäre", "wären", "wäret", "wären"],
        "im": ["sei", "seid", "seien Sie"],
        "pt": ["seiend", "gewesen"],
        "t": "irreg.",
    },
    "tun": {
        "k": "v",
        "pr": ["tue", "tust", "tut", "tun", "tut", "tun"],
        "pa": ["tat", "tatst", "tat", "taten", "tatet", "taten"],
        "k1": ["tue", "tuest", "tue", "tuen", "tuet", "tuen"],
        "k2": ["täte", "tätest", "täte", "täten", "tätet", "täten"],
        "im": ["tu", "tut", "tun Sie"],
        "pt": ["tuend", "getan"],
        "t": "irreg.",
    },
}


def _de_noun_from_um(forms_list: List[Tuple[str, str]], gender_hint: str = "") -> Optional[dict]:
    sg = [""] * 4  # N, A, D, G
    pl = [""] * 4
    gender = ""
    c_idx = {"NOM": 0, "ACC": 1, "DAT": 2, "GEN": 3}
    # If Wiktionary/FreeDict indicates a primary gender (e.g. der Tee vs golf das Tee) and UniMorph has it, prioritize it
    hint_um = {"der · m.": "MASC", "die · f.": "FEM", "das · n.": "NEUT"}.get(gender_hint, "")
    ordered = forms_list
    if hint_um and any(hint_um in feat.split(";") for _, feat in forms_list):
        ordered = sorted(forms_list, key=lambda x: 0 if hint_um in x[1].split(";") else 1)
    for form, feat in ordered:
        parts = feat.split(";")
        if parts[0] != "N":
            continue
        if "," in form:
            form = min((p.strip() for p in form.split(",") if p.strip()), key=len)
        if not gender:
            if "MASC" in parts:
                gender = "der · m."
            elif "FEM" in parts:
                gender = "die · f."
            elif "NEUT" in parts:
                gender = "das · n."
        ci = next((c_idx[p] for p in parts if p in c_idx), None)
        if ci is None:
            continue
        if "SG" in parts and not sg[ci]:
            sg[ci] = form
        elif "PL" in parts and not pl[ci]:
            pl[ci] = form
    if not any(sg) and not any(pl):
        return None
    # Modernize UniMorph's archaic dative -e on strong masc/neut nouns (Kind -> "Kind / Kinde")
    if sg[0] and sg[2] == sg[0] + "e" and sg[3].endswith("s"):
        sg[2] = f"{sg[0]} / {sg[2]}"
    out = {"k": "n", "s": sg, "p": pl}
    if gender:
        out["t"] = gender
    return out


def _de_regular_noun(cap: str, gender: str) -> dict:
    """Fallback regular German noun declension when Wiktionary provides gender for modern loanwords/compounds."""
    if gender.startswith(("der", "das")):
        gen_sg = cap if cap.endswith(("s", "ß", "x", "z")) else cap + "s"
        sg = [cap, cap, cap, gen_sg]
    else:
        sg = [cap, cap, cap, cap]

    low = cap.lower()
    if low.endswith(("y", "a", "i", "o", "u")):
        pl_nom = cap + "s"
    elif low.endswith(("ung", "heit", "keit", "schaft", "tion", "tät", "ik")):
        pl_nom = cap + "en"
    elif low.endswith("in") and gender.startswith("die"):
        pl_nom = cap + "nen"
    elif low.endswith("e"):
        pl_nom = cap + "n"
    elif low.endswith(("er", "el", "en")) and gender.startswith(("der", "das")):
        pl_nom = cap
    elif low.endswith(("er", "el")) and gender.startswith("die"):
        pl_nom = cap + "n"
    else:
        pl_nom = cap + "e"
    pl_dat = pl_nom if pl_nom.endswith(("n", "s")) else pl_nom + "n"
    return {"k": "n", "s": sg, "p": [pl_nom, pl_nom, pl_dat, pl_nom], "t": gender}


def build_german(
    freq: Counter,
    attested: Dict[Tuple[str, str], Counter],
    glossary: Dict[str, str],
    modern_gloss: Dict[Tuple[str, str], str],
    modern_gender: Dict[str, str],
    extra_meta: Dict[Tuple[str, str], dict],
):
    um_v: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    um_n: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    um_a: Dict[str, List[Tuple[str, str]]] = defaultdict(list)

    with open(RAW_DIR / "unimorph" / "deu.tsv", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            lem, form, feat = parts[0], parts[1], parts[2]
            p0 = feat.split(";")[0]
            if p0 in ("V", "V.PTCP"):
                um_v[lem.lower()].append((form, feat))
            elif p0 == "N":
                um_n[lem].append((form, feat))
            elif p0 == "ADJ":
                um_a[lem.lower()].append((form, feat))

    entries: Dict[str, dict] = {}
    rev: Dict[str, List[str]] = {}
    index_rows: List[list] = []

    for key in CLOSED_TABLES["de"]:
        freq[key] = max(freq[key], 5000)

    for (lemma, kind), cnt in freq.most_common():
        key_str = f"{lemma}|{kind}"
        gloss = pick_entry_gloss(lemma, kind, modern_gloss, glossary)
        att_forms = [w for w, _ in attested.get((lemma, kind), Counter()).most_common(40)]

        if (lemma, kind) in CLOSED_TABLES["de"]:
            entry = dict(CLOSED_TABLES["de"][(lemma, kind)])
            entries[key_str] = entry
            all_f = list(att_forms)
            for _, _, rows in entry["tbl"]:
                for row in rows:
                    all_f.extend(row[1:])
            add_rev_forms(rev, key_str, lemma, all_f)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])
            continue

        entry: Optional[dict] = None
        rev_forms: List[str] = list(att_forms)

        if kind == "v":
            lem_low = lemma.lower()
            def _lookup_de_base(base_v: str) -> Optional[dict]:
                if base_v in DE_EXTRA_VERBS:
                    return dict(DE_EXTRA_VERBS[base_v])
                if base_v in um_v:
                    return _de_verb_from_um(um_v[base_v], base_v)
                return None

            entry = _lookup_de_base(lem_low)
            if entry is None:
                # Try inseparable prefix + base verb
                for pfx in DE_INSEP_PREFIXES:
                    if lem_low.startswith(pfx) and len(lem_low) >= len(pfx) + 3:
                        base = lem_low[len(pfx) :]
                        b_ent = _lookup_de_base(base)
                        if b_ent:
                            p2 = b_ent["pt"][1]
                            if p2.startswith("ge"):
                                p2 = p2[2:]
                            entry = {
                                "k": "v",
                                "pr": [pfx + x if x else "" for x in b_ent["pr"]],
                                "pa": [pfx + x if x else "" for x in b_ent["pa"]],
                                "k1": [pfx + x if x else "" for x in b_ent["k1"]],
                                "k2": [pfx + x if x else "" for x in b_ent["k2"]],
                                "im": [pfx + x if x else "" for x in b_ent["im"]],
                                "pt": [pfx + b_ent["pt"][0], pfx + p2],
                                "t": b_ent.get("t", ""),
                            }
                            break
            if entry is None:
                # Try separable prefix + base verb
                for pfx in DE_SEP_PREFIXES:
                    if lem_low.startswith(pfx) and len(lem_low) >= len(pfx) + 3:
                        base = lem_low[len(pfx) :]
                        b_ent = _lookup_de_base(base)
                        if b_ent:
                            entry = {
                                "k": "v",
                                "pr": [f"{x} {pfx}" if x else "" for x in b_ent["pr"]],
                                "pa": [f"{x} {pfx}" if x else "" for x in b_ent["pa"]],
                                "k1": [f"{x} {pfx}" if x else "" for x in b_ent["k1"]],
                                "k2": [f"{x} {pfx}" if x else "" for x in b_ent["k2"]],
                                "im": [
                                    f"{b_ent['im'][0]} {pfx}" if b_ent["im"][0] else "",
                                    f"{b_ent['im'][1]} {pfx}" if b_ent["im"][1] else "",
                                    f"{b_ent['pr'][3]} Sie {pfx}" if b_ent["pr"][3] else "",
                                ],
                                "pt": [pfx + b_ent["pt"][0], pfx + b_ent["pt"][1]],
                                "t": "sep. " + b_ent.get("t", ""),
                            }
                            break
            if entry is None and re.search(r"(?:en|eln|ern)$", lem_low):
                entry = _de_weak_verb(lem_low)

            if entry:
                rev_forms.extend(entry["pr"] + entry["pa"] + entry["k1"] + entry["k2"] + entry["im"] + entry["pt"])

        elif kind == "n":
            cap = lemma[0].upper() + lemma[1:] if lemma else lemma
            if cap in um_n:
                entry = _de_noun_from_um(um_n[cap], modern_gender.get(cap, ""))
            if entry is None and len(cap) >= 6:
                # Compound noun head decomposition (match longest suffix >= 3 chars in UniMorph N)
                for cut in range(2, len(cap) - 2):
                    tail = cap[cut:]
                    tail_cap = tail[0].upper() + tail[1:]
                    if tail_cap in um_n:
                        head_ent = _de_noun_from_um(um_n[tail_cap])
                        if head_ent:
                            prefix = cap[:cut]
                            def _join(base_f: str) -> str:
                                if not base_f:
                                    return ""
                                return prefix + base_f[0].lower() + base_f[1:]
                            entry = {
                                "k": "n",
                                "s": [_join(x) for x in head_ent["s"]],
                                "p": [_join(x) for x in head_ent["p"]],
                            }
                            if head_ent.get("t"):
                                entry["t"] = head_ent["t"]
                            break
            if entry is None and modern_gender.get(cap):
                entry = _de_regular_noun(cap, modern_gender[cap])
            if entry:
                rev_forms.extend(entry["s"] + entry["p"])

        elif kind == "a":
            lem_low = lemma.lower()
            cmp_f = ""
            sup_f = ""
            if lem_low in um_a:
                for form, feat in um_a[lem_low]:
                    if feat == "ADJ;CMPR" and not cmp_f:
                        cmp_f = form
                    elif feat == "ADJ;SPRL" and not sup_f:
                        sup_f = form
            # German adjective declension stem
            if lem_low == "hoch":
                st = "hoh"
            elif lem_low.endswith("el") and len(lem_low) > 3:
                st = lem_low[:-2] + "l"
            elif lem_low.endswith("e"):
                st = lem_low[:-1]
            else:
                st = lem_low
            entry = {"k": "a", "st": st, "t": "adj."}
            if cmp_f or sup_f:
                entry["cmp"] = [cmp_f, f"am {sup_f}en" if sup_f and not sup_f.startswith("am ") else sup_f]
                rev_forms.extend([cmp_f, sup_f])
            rev_forms.extend([st + "e", st + "en", st + "er", st + "es", st + "em"])

        elif kind == "b":
            meta = extra_meta.get((lemma, kind), {})
            w_cmp = meta.get("cmp") or ["", ""]
            cmp_f = w_cmp[0] if len(w_cmp) > 0 else ""
            sup_f = w_cmp[1] if len(w_cmp) > 1 else ""
            if cmp_f or sup_f:
                entry = {"k": "b", "cmp": [cmp_f, sup_f], "t": "adv."}
                rev_forms.extend([cmp_f, sup_f])
            else:
                entry = {"k": "b", "inv": 1, "t": "adv. · invariable"}

        elif kind == "x":
            meta = extra_meta.get((lemma, kind), {})
            subtag = meta.get("subtag") or "invariable"
            lem_low = lemma.lower()
            if subtag.startswith("prep.") and lem_low in DE_PREP_INFO:
                cases_found, variants = DE_PREP_INFO[lem_low]
                short_cases = ["Acc. / Dat."] if len(cases_found) == 2 and "motion" in cases_found[0] else cases_found
                tag_lbl = f"prep. · + {' / '.join(short_cases)}"
                entry = {"k": "x", "inv": 1, "gov": cases_found, "t": tag_lbl}
                if variants:
                    entry["var"] = variants
                    for v in variants:
                        rev_forms.append(v.split()[0])
            else:
                entry = {"k": "x", "inv": 1, "t": subtag}

        if entry is None and att_forms:
            entry = {"k": kind, "att": att_forms[:24]}

        if entry is not None:
            entries[key_str] = entry
            add_rev_forms(rev, key_str, lemma, rev_forms)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])

    return index_rows, entries, rev


# =============================================================================
# 4. SPANISH BUILDER (UniMorph spa + Complete Spanish Conjugator + Rules)
# =============================================================================

ES_IRREG_FULL: Dict[str, dict] = {
    "ser": {
        "pr": ["soy", "eres", "es", "somos", "sois", "son"],
        "pt": ["fui", "fuiste", "fue", "fuimos", "fuisteis", "fueron"],
        "ip": ["era", "eras", "era", "éramos", "erais", "eran"],
        "fu": ["seré", "serás", "será", "seremos", "seréis", "serán"],
        "co": ["sería", "serías", "sería", "seríamos", "seríais", "serían"],
        "sp": ["sea", "seas", "sea", "seamos", "seáis", "sean"],
        "si": ["fuera", "fueras", "fuera", "fuéramos", "fuerais", "fueran"],
        "im": ["sé", "sea", "sed", "sean"],
        "ex": ["siendo", "sido"],
    },
    "estar": {
        "pr": ["estoy", "estás", "está", "estamos", "estáis", "están"],
        "pt": ["estuve", "estuviste", "estuvo", "estuvimos", "estuvisteis", "estuvieron"],
        "ip": ["estaba", "estabas", "estaba", "estábamos", "estabais", "estaban"],
        "fu": ["estaré", "estarás", "estará", "estaremos", "estaréis", "estarán"],
        "co": ["estaría", "estarías", "estaría", "estaríamos", "estaríais", "estarían"],
        "sp": ["esté", "estés", "esté", "estemos", "estéis", "estén"],
        "si": ["estuviera", "estuvieras", "estuviera", "estuviéramos", "estuvierais", "estuvieran"],
        "im": ["está", "esté", "estad", "estén"],
        "ex": ["estando", "estado"],
    },
    "haber": {
        "pr": ["he", "has", "ha", "hemos", "habéis", "han"],
        "pt": ["hube", "hubiste", "hubo", "hubimos", "hubisteis", "hubieron"],
        "ip": ["había", "habías", "había", "habíamos", "habíais", "habían"],
        "fu": ["habré", "habrás", "habrá", "habremos", "habréis", "habrán"],
        "co": ["habría", "habrías", "habría", "habríamos", "habríais", "habrían"],
        "sp": ["haya", "hayas", "haya", "hayamos", "hayáis", "hayan"],
        "si": ["hubiera", "hubieras", "hubiera", "hubiéramos", "hubierais", "hubieran"],
        "im": ["he", "haya", "habed", "hayan"],
        "ex": ["habiendo", "habido"],
    },
    "ir": {
        "pr": ["voy", "vas", "va", "vamos", "vais", "van"],
        "pt": ["fui", "fuiste", "fue", "fuimos", "fuisteis", "fueron"],
        "ip": ["iba", "ibas", "iba", "íbamos", "ibais", "iban"],
        "fu": ["iré", "irás", "irá", "iremos", "iréis", "irán"],
        "co": ["iría", "irías", "iría", "iríamos", "iríais", "irían"],
        "sp": ["vaya", "vayas", "vaya", "vayamos", "vayáis", "vayan"],
        "si": ["fuera", "fueras", "fuera", "fuéramos", "fuerais", "fueran"],
        "im": ["ve", "vaya", "id", "vayan"],
        "ex": ["yendo", "ido"],
    },
    "dar": {
        "pr": ["doy", "das", "da", "damos", "dais", "dan"],
        "pt": ["di", "diste", "dio", "dimos", "disteis", "dieron"],
        "ip": ["daba", "dabas", "daba", "dábamos", "dabais", "daban"],
        "fu": ["daré", "darás", "dará", "daremos", "daréis", "darán"],
        "co": ["daría", "darías", "daría", "daríamos", "daríais", "darían"],
        "sp": ["dé", "des", "dé", "demos", "deis", "den"],
        "si": ["diera", "dieras", "diera", "diéramos", "dierais", "dieran"],
        "im": ["da", "dé", "dad", "den"],
        "ex": ["dando", "dado"],
    },
    "ver": {
        "pr": ["veo", "ves", "ve", "vemos", "veis", "ven"],
        "pt": ["vi", "viste", "vio", "vimos", "visteis", "vieron"],
        "ip": ["veía", "veías", "veía", "veíamos", "veíais", "veían"],
        "fu": ["veré", "verás", "verá", "veremos", "veréis", "verán"],
        "co": ["vería", "verías", "vería", "veríamos", "veríais", "verían"],
        "sp": ["vea", "veas", "vea", "veamos", "veáis", "vean"],
        "si": ["viera", "vieras", "viera", "viéramos", "vierais", "vieran"],
        "im": ["ve", "vea", "ved", "vean"],
        "ex": ["viendo", "visto"],
    },
    "oír": {
        "pr": ["oigo", "oyes", "oye", "oímos", "oís", "oyen"],
        "pt": ["oí", "oíste", "oyó", "oímos", "oísteis", "oyeron"],
        "ip": ["oía", "oías", "oía", "oíamos", "oíais", "oían"],
        "fu": ["oiré", "oirás", "oirá", "oiremos", "oiréis", "oirán"],
        "co": ["oiría", "oirías", "oiría", "oiríamos", "oiríais", "oirían"],
        "sp": ["oiga", "oigas", "oiga", "oigamos", "oigáis", "oigan"],
        "si": ["oyera", "oyeras", "oyera", "oyéramos", "oyerais", "oyeran"],
        "im": ["oye", "oiga", "oíd", "oigan"],
        "ex": ["oyendo", "oído"],
    },
    "saber": {
        "pr": ["sé", "sabes", "sabe", "sabemos", "sabéis", "saben"],
        "pt": ["supe", "supiste", "supo", "supimos", "supisteis", "supieron"],
        "ip": ["sabía", "sabías", "sabía", "sabíamos", "sabíais", "sabían"],
        "fu": ["sabré", "sabrás", "sabrá", "sabremos", "sabréis", "sabrán"],
        "co": ["sabría", "sabrías", "sabría", "sabríamos", "sabríais", "sabrían"],
        "sp": ["sepa", "sepas", "sepa", "sepamos", "sepáis", "sepan"],
        "si": ["supiera", "supieras", "supiera", "supiéramos", "supierais", "supieran"],
        "im": ["sabe", "sepa", "sabed", "sepan"],
        "ex": ["sabiendo", "sabido"],
    },
    "caber": {
        "pr": ["quepo", "cabes", "cabe", "cabemos", "cabéis", "caben"],
        "pt": ["cupe", "cupiste", "cupo", "cupimos", "cupisteis", "cupieron"],
        "ip": ["cabía", "cabías", "cabía", "cabíamos", "cabíais", "cabían"],
        "fu": ["cabré", "cabrás", "cabrá", "cabremos", "cabréis", "cabrán"],
        "co": ["cabría", "cabrías", "cabría", "cabríamos", "cabríais", "cabrían"],
        "sp": ["quepa", "quepas", "quepa", "quepamos", "quepáis", "quepan"],
        "si": ["cupiera", "cupieras", "cupiera", "cupiéramos", "cupierais", "cupieran"],
        "im": ["cabe", "quepa", "cabed", "quepan"],
        "ex": ["cabiendo", "cabido"],
    },
    "poder": {
        "pr": ["puedo", "puedes", "puede", "podemos", "podéis", "pueden"],
        "pt": ["pude", "pudiste", "pudo", "pudimos", "pudisteis", "pudieron"],
        "ip": ["podía", "podías", "podía", "podíamos", "podíais", "podían"],
        "fu": ["podré", "podrás", "podrá", "podremos", "podréis", "podrán"],
        "co": ["podría", "podrías", "podría", "podríamos", "podríais", "podrían"],
        "sp": ["pueda", "puedas", "pueda", "podamos", "podáis", "puedan"],
        "si": ["pudiera", "pudieras", "pudiera", "pudiéramos", "pudierais", "pudieran"],
        "im": ["puede", "pueda", "poded", "puedan"],
        "ex": ["pudiendo", "podido"],
    },
    "querer": {
        "pr": ["quiero", "quieres", "quiere", "queremos", "queréis", "quieren"],
        "pt": ["quise", "quisiste", "quiso", "quisimos", "quisisteis", "quisieron"],
        "ip": ["quería", "querías", "quería", "queríamos", "queríais", "querían"],
        "fu": ["querré", "querrás", "querrá", "querremos", "querréis", "querrán"],
        "co": ["querría", "querrías", "querría", "querríamos", "querríais", "querrían"],
        "sp": ["quiera", "quieras", "quiera", "queramos", "queráis", "quieran"],
        "si": ["quisiera", "quisieras", "quisiera", "quisiéramos", "quisierais", "quisieran"],
        "im": ["quiere", "quiera", "quered", "quieran"],
        "ex": ["queriendo", "querido"],
    },
    "tener": {
        "pr": ["tengo", "tienes", "tiene", "tenemos", "tenéis", "tienen"],
        "pt": ["tuve", "tuviste", "tuvo", "tuvimos", "tuvisteis", "tuvieron"],
        "ip": ["tenía", "tenías", "tenía", "teníamos", "teníais", "tenían"],
        "fu": ["tendré", "tendrás", "tendrá", "tendremos", "tendréis", "tendrán"],
        "co": ["tendría", "tendrías", "tendría", "tendríamos", "tendríais", "tendrían"],
        "sp": ["tenga", "tengas", "tenga", "tengamos", "tengáis", "tengan"],
        "si": ["tuviera", "tuvieras", "tuviera", "tuviéramos", "tuvierais", "tuvieran"],
        "im": ["ten", "tenga", "tened", "tengan"],
        "ex": ["teniendo", "tenido"],
    },
    "venir": {
        "pr": ["vengo", "vienes", "viene", "venimos", "venís", "vienen"],
        "pt": ["vine", "viniste", "vino", "vinimos", "vinisteis", "vinieron"],
        "ip": ["venía", "venías", "venía", "veníamos", "veníais", "venían"],
        "fu": ["vendré", "vendrás", "vendrá", "vendremos", "vendréis", "vendrán"],
        "co": ["vendría", "vendrías", "vendría", "vendríamos", "vendríais", "vendrían"],
        "sp": ["venga", "vengas", "venga", "vengamos", "vengáis", "vengan"],
        "si": ["viniera", "vinieras", "viniera", "viniéramos", "vinierais", "vinieran"],
        "im": ["ven", "venga", "venid", "vengan"],
        "ex": ["viniendo", "venido"],
    },
    "poner": {
        "pr": ["pongo", "pones", "pone", "ponemos", "ponéis", "ponen"],
        "pt": ["puse", "pusiste", "puso", "pusimos", "pusisteis", "pusieron"],
        "ip": ["ponía", "ponías", "ponía", "poníamos", "poníais", "ponían"],
        "fu": ["pondré", "pondrás", "pondrá", "pondremos", "pondréis", "pondrán"],
        "co": ["pondría", "pondrías", "pondría", "pondríamos", "pondríais", "pondrían"],
        "sp": ["ponga", "pongas", "ponga", "pongamos", "pongáis", "pongan"],
        "si": ["pusiera", "pusieras", "pusiera", "pusiéramos", "pusierais", "pusieran"],
        "im": ["pon", "ponga", "poned", "pongan"],
        "ex": ["poniendo", "puesto"],
    },
    "salir": {
        "pr": ["salgo", "sales", "sale", "salimos", "salís", "salen"],
        "pt": ["salí", "saliste", "salió", "salimos", "salisteis", "salieron"],
        "ip": ["salía", "salías", "salía", "salíamos", "salíais", "salían"],
        "fu": ["saldré", "saldrás", "saldrá", "saldremos", "saldréis", "saldrán"],
        "co": ["saldría", "saldrías", "saldría", "saldríamos", "saldríais", "saldrían"],
        "sp": ["salga", "salgas", "salga", "salgamos", "salgáis", "salgan"],
        "si": ["saliera", "salieras", "saliera", "saliéramos", "salierais", "salieran"],
        "im": ["sal", "salga", "salid", "salgan"],
        "ex": ["saliendo", "salido"],
    },
    "valer": {
        "pr": ["valgo", "vales", "vale", "valemos", "valéis", "valen"],
        "pt": ["valí", "valiste", "valió", "valimos", "valisteis", "valieron"],
        "ip": ["valía", "valías", "valía", "valíamos", "valíais", "valían"],
        "fu": ["valdré", "valdrás", "valdrá", "valdremos", "valdréis", "valdrán"],
        "co": ["valdría", "valdrías", "valdría", "valdríamos", "valdríais", "valdrían"],
        "sp": ["valga", "valgas", "valga", "valgamos", "valgáis", "valgan"],
        "si": ["valiera", "valieras", "valiera", "valiéramos", "valierais", "valieran"],
        "im": ["vale", "valga", "valed", "valgan"],
        "ex": ["valiendo", "valido"],
    },
    "hacer": {
        "pr": ["hago", "haces", "hace", "hacemos", "hacéis", "hacen"],
        "pt": ["hice", "hiciste", "hizo", "hicimos", "hicisteis", "hicieron"],
        "ip": ["hacía", "hacías", "hacía", "hacíamos", "hacíais", "hacían"],
        "fu": ["haré", "harás", "hará", "haremos", "haréis", "harán"],
        "co": ["haría", "harías", "haría", "haríamos", "haríais", "harían"],
        "sp": ["haga", "hagas", "haga", "hagamos", "hagáis", "hagan"],
        "si": ["hiciera", "hicieras", "hiciera", "hiciéramos", "hicierais", "hicieran"],
        "im": ["haz", "haga", "haced", "hagan"],
        "ex": ["haciendo", "hecho"],
    },
    "decir": {
        "pr": ["digo", "dices", "dice", "decimos", "decís", "dicen"],
        "pt": ["dije", "dijiste", "dijo", "dijimos", "dijisteis", "dijeron"],
        "ip": ["decía", "decías", "decía", "decíamos", "decíais", "decían"],
        "fu": ["diré", "dirás", "dirá", "diremos", "diréis", "dirán"],
        "co": ["diría", "dirías", "diría", "diríamos", "diríais", "dirían"],
        "sp": ["diga", "digas", "diga", "digamos", "digáis", "digan"],
        "si": ["dijera", "dijeras", "dijera", "dijéramos", "dijerais", "dijeran"],
        "im": ["di", "diga", "decid", "digan"],
        "ex": ["diciendo", "dicho"],
    },
    "traer": {
        "pr": ["traigo", "traes", "trae", "traemos", "traéis", "traen"],
        "pt": ["traje", "trajiste", "trajo", "trajimos", "trajisteis", "trajeron"],
        "ip": ["traía", "traías", "traía", "traíamos", "traíais", "traían"],
        "fu": ["traeré", "traerás", "traerá", "traeremos", "traeréis", "traerán"],
        "co": ["traería", "traerías", "traería", "traeríamos", "traeríais", "traerían"],
        "sp": ["traiga", "traigas", "traiga", "traigamos", "traigáis", "traigan"],
        "si": ["trajera", "trajeras", "trajera", "trajéramos", "trajerais", "trajeran"],
        "im": ["trae", "traiga", "traed", "traigan"],
        "ex": ["trayendo", "traído"],
    },
    "caer": {
        "pr": ["caigo", "caes", "cae", "caemos", "caéis", "caen"],
        "pt": ["caí", "caíste", "cayó", "caímos", "caísteis", "cayeron"],
        "ip": ["caía", "caías", "caía", "caíamos", "caíais", "caían"],
        "fu": ["caeré", "caerás", "caerá", "caeremos", "caeréis", "caerán"],
        "co": ["caería", "caerías", "caería", "caeríamos", "caeríais", "caerían"],
        "sp": ["caiga", "caigas", "caiga", "caigamos", "caigáis", "caigan"],
        "si": ["cayera", "cayeras", "cayera", "cayéramos", "cayerais", "cayeran"],
        "im": ["cae", "caiga", "caed", "caigan"],
        "ex": ["cayendo", "caído"],
    },
    "andar": {
        "pr": ["ando", "andas", "anda", "andamos", "andáis", "andan"],
        "pt": ["anduve", "anduviste", "anduvo", "anduvimos", "anduvisteis", "anduvieron"],
        "ip": ["andaba", "andabas", "andaba", "andábamos", "andabais", "andaban"],
        "fu": ["andaré", "andarás", "andará", "andaremos", "andaréis", "andarán"],
        "co": ["andaría", "andarías", "andaría", "andaríamos", "andaríais", "andarían"],
        "sp": ["ande", "andes", "ande", "andemos", "andéis", "anden"],
        "si": ["anduviera", "anduvieras", "anduviera", "anduviéramos", "anduvierais", "anduvieran"],
        "im": ["anda", "ande", "andad", "anden"],
        "ex": ["andando", "andado"],
    },
    "morir": {
        "pr": ["muero", "mueres", "muere", "morimos", "morís", "mueren"],
        "pt": ["morí", "moriste", "murió", "morimos", "moristeis", "murieron"],
        "ip": ["moría", "morías", "moría", "moríamos", "moríais", "morían"],
        "fu": ["moriré", "morirás", "morirá", "moriremos", "moriréis", "morirán"],
        "co": ["moriría", "morirías", "moriría", "moriríamos", "moriríais", "morirían"],
        "sp": ["muera", "mueras", "muera", "muramos", "muráis", "mueran"],
        "si": ["muriera", "murieras", "muriera", "muriéramos", "murierais", "murieran"],
        "im": ["muere", "muera", "morid", "mueran"],
        "ex": ["muriendo", "muerto"],
    },
    "dormir": {
        "pr": ["duermo", "duermes", "duerme", "dormimos", "dormís", "duermen"],
        "pt": ["dormí", "dormiste", "durmió", "dormimos", "dormisteis", "durmieron"],
        "ip": ["dormía", "dormías", "dormía", "dormíamos", "dormíais", "dormían"],
        "fu": ["dormiré", "dormirás", "dormirá", "dormiremos", "dormiréis", "dormirán"],
        "co": ["dormiría", "dormirías", "dormiría", "dormiríamos", "dormiríais", "dormirían"],
        "sp": ["duerma", "duermas", "duerma", "durmamos", "durmáis", "duerman"],
        "si": ["durmiera", "durmieras", "durmiera", "durmiéramos", "durmierais", "durmieran"],
        "im": ["duerme", "duerma", "dormid", "duerman"],
        "ex": ["durmiendo", "dormido"],
    },
    "reír": {
        "pr": ["río", "ríes", "ríe", "reímos", "reís", "ríen"],
        "pt": ["reí", "reíste", "rio", "reímos", "reísteis", "rieron"],
        "ip": ["reía", "reías", "reía", "reíamos", "reíais", "reían"],
        "fu": ["reiré", "reirás", "reirá", "reiremos", "reiréis", "reirán"],
        "co": ["reiría", "reirías", "reiría", "reiríamos", "reiríais", "reirían"],
        "sp": ["ría", "rías", "ría", "riamos", "riais", "rían"],
        "si": ["riera", "rieras", "riera", "riéramos", "rierais", "rieran"],
        "im": ["ríe", "ría", "reíd", "rían"],
        "ex": ["riendo", "reído"],
    },
}

ES_IRREG_PP: Dict[str, str] = {
    "abrir": "abierto", "cubrir": "cubierto", "descubrir": "descubierto", "encubrir": "encubierto",
    "escribir": "escrito", "describir": "descrito", "inscribir": "inscrito", "prescribir": "prescrito",
    "volver": "vuelto", "devolver": "devuelto", "envolver": "envuelto", "revolver": "revuelto",
    "resolver": "resuelto", "absolver": "absuelto", "disolver": "disuelto", "romper": "roto",
    "freír": "frito", "imprimir": "impreso", "proveer": "provisto", "morir": "muerto",
    "poner": "puesto", "hacer": "hecho", "decir": "dicho", "ver": "visto",
}

ES_STEM_IE = {
    "pensar", "cerrar", "comenzar", "empezar", "despertar", "sentar", "negar", "regar", "temblar",
    "apretar", "acertar", "atravesar", "calentar", "confesar", "defender", "encender", "entender",
    "extender", "perder", "tender", "atender", "ascender", "descender", "querer", "sentir", "mentir",
    "herir", "preferir", "referir", "sugerir", "advertir", "convertir", "divertir", "invertir",
    "consentir", "arrepentir", "requerir", "adquirir", "inquirir", "gobernar", "manifestar",
    "recomendar", "sembrar", "enterrar", "encerrar", "quebrar", "tropezar", "merendar",
}
ES_STEM_UE = {
    "volver", "devolver", "envolver", "revolver", "resolver", "mover", "conmover", "promover",
    "soler", "doler", "llover", "morder", "torcer", "cocer", "contar", "costar", "encontrar",
    "mostrar", "probar", "recordar", "rogar", "sonar", "soñar", "volar", "acostar", "almorzar",
    "aprobar", "colgar", "consolar", "demostrar", "esforzar", "forzar", "renovar", "rodar",
    "soltar", "tostar", "jugar", "oler",
}
ES_STEM_I = {
    "pedir", "seguir", "conseguir", "perseguir", "proseguir", "servir", "repetir", "vestir",
    "despedir", "impedir", "medir", "elegir", "corregir", "gemir", "rendir", "teñir", "competir",
    "concebir", "derretir", "expedir", "regir", "reñir", "sonreír",
}


def _es_replace_last_vowel(stem: str, old: str, new: str) -> str:
    idx = stem.rfind(old)
    if idx == -1:
        return stem
    return stem[:idx] + new + stem[idx + len(old) :]


def _es_orth_before_e(stem: str) -> str:
    if stem.endswith("c"):
        return stem[:-1] + "qu"
    if stem.endswith("g"):
        return stem[:-1] + "gu"
    if stem.endswith("z"):
        return stem[:-1] + "c"
    if stem.endswith("gu"):
        return stem[:-2] + "gü"
    return stem


def _es_orth_before_ao(stem: str, ends_vowel_cer: bool) -> str:
    if ends_vowel_cer:
        return stem[:-1] + "zc"
    if stem.endswith("g"):
        return stem[:-1] + "j"
    if stem.endswith("gu"):
        return stem[:-1]
    if stem.endswith("c"):
        return stem[:-1] + "z"
    return stem


def _es_conjugate_verb(lemma: str, att_set: Set[str]) -> Optional[dict]:
    """Complete, rock-solid Spanish verb conjugator covering regular, orthographic, stem-changing & prefixed irregulars."""
    if lemma in ES_IRREG_FULL:
        return {"k": "v", **ES_IRREG_FULL[lemma], "t": "irreg."}

    # Check prefixed derivatives of irregular roots (obtener, proponer, deshacer, bendecir, prevenir, prever, sonreír...)
    for base in ("tener", "poner", "venir", "hacer", "decir", "traer", "caer", "valer", "salir", "ver", "oír", "reír", "morir", "dormir"):
        if lemma.endswith(base) and len(lemma) > len(base):
            pfx = lemma[: -len(base)]
            # Guard against unrelated words like "beber"/"comer" (already excluded by len>len) or "atener"/"saber"
            if base == "ver" and not pfx.endswith(("pre", "entre", "re", "ante")):
                continue
            if base == "ir":
                continue
            if base == "oír" and pfx not in ("des", "entre"):
                continue
            b = ES_IRREG_FULL[base]
            def _pfx_form(f: str) -> str:
                if base == "hacer" and pfx == "satis":
                    return "satis" + f[1:] if f.startswith("h") else "satis" + f
                return pfx + f
            ent = {
                "k": "v",
                "pr": [_pfx_form(x) for x in b["pr"]],
                "pt": [_pfx_form(x) for x in b["pt"]],
                "ip": [_pfx_form(x) for x in b["ip"]],
                "fu": [_pfx_form(x) for x in b["fu"]],
                "co": [_pfx_form(x) for x in b["co"]],
                "sp": [_pfx_form(x) for x in b["sp"]],
                "si": [_pfx_form(x) for x in b["si"]],
                "im": [_pfx_form(x) for x in b["im"]],
                "ex": [_pfx_form(x) for x in b["ex"]],
                "t": "irreg.",
            }
            # Fix stressed monosyllabic derivatives like mantener -> mantén, proponer -> propón, prever -> prevé
            if base in ("tener", "poner", "venir"):
                ent["im"][0] = ent["im"][0][:-2] + {"en": "én", "on": "ón"}.get(ent["im"][0][-2:], ent["im"][0][-2:])
            return ent

    if not lemma.endswith(("ar", "er", "ir", "ír")):
        return None
    conj = "ir" if lemma.endswith("ír") else lemma[-2:]
    stem = lemma[:-2]
    if len(stem) < 1:
        return None

    # Special -ducir family (conducir, producir, traducir, reducir...)
    if lemma.endswith("ducir"):
        st = stem
        j_st = st[:-1] + "j"
        return {
            "k": "v",
            "pr": [st[:-1] + "zco", st + "es", st + "e", st + "imos", st + "ís", st + "en"],
            "pt": [j_st + "e", j_st + "iste", j_st + "o", j_st + "imos", j_st + "isteis", j_st + "eron"],
            "ip": [st + "ía", st + "ías", st + "ía", st + "íamos", st + "íais", st + "ían"],
            "fu": [lemma + e for e in ("é", "ás", "á", "emos", "éis", "án")],
            "co": [lemma + e for e in ("ía", "ías", "ía", "íamos", "íais", "ían")],
            "sp": [st[:-1] + "zc" + e for e in ("a", "as", "a", "amos", "áis", "an")],
            "si": [j_st + e for e in ("era", "eras", "era", "éramos", "erais", "eran")],
            "im": [st + "e", st[:-1] + "zca", st + "id", st[:-1] + "zcan"],
            "ex": [st + "iendo", st + "ido"],
            "t": "irreg.",
        }

    # Special -uir (not -guir) family (construir, destruir, huir, incluir...)
    if lemma.endswith("uir") and not lemma.endswith("guir"):
        st = stem
        return {
            "k": "v",
            "pr": [st + "yo", st + "yes", st + "ye", st + "imos", st + "ís", st + "yen"],
            "pt": [st + "í", st + "iste", st + "yó", st + "imos", st + "isteis", st + "yeron"],
            "ip": [st + "ía", st + "ías", st + "ía", st + "íamos", st + "íais", st + "ían"],
            "fu": [lemma + e for e in ("é", "ás", "á", "emos", "éis", "án")],
            "co": [lemma + e for e in ("ía", "ías", "ía", "íamos", "íais", "ían")],
            "sp": [st + "y" + e for e in ("a", "as", "a", "amos", "áis", "an")],
            "si": [st + "y" + e for e in ("era", "eras", "era", "éramos", "erais", "eran")],
            "im": [st + "ye", st + "ya", st + "id", st + "yan"],
            "ex": [st + "yendo", st + "ido"],
            "t": "irreg.",
        }

    # Detect boot stem-change (from curated sets OR attested corpus forms!)
    boot_stem = stem
    sandal_stem = stem
    has_boot = False
    if lemma in ES_STEM_IE or (stem.rfind("e") != -1 and any(_es_replace_last_vowel(stem, "e", "ie") + e in att_set for e in ("o", "a", "e", "as", "es", "an", "en"))):
        if "e" in stem:
            boot_stem = _es_replace_last_vowel(stem, "e", "ie")
            has_boot = True
            if conj == "ir":
                sandal_stem = _es_replace_last_vowel(stem, "e", "i")
    elif lemma in ES_STEM_UE or (stem.rfind("o") != -1 and any(_es_replace_last_vowel(stem, "o", "ue") + e in att_set for e in ("o", "a", "e", "as", "es", "an", "en"))):
        if lemma == "jugar":
            boot_stem = "jueg"
            has_boot = True
        elif lemma == "oler":
            boot_stem = "huel"
            has_boot = True
        elif "o" in stem:
            boot_stem = _es_replace_last_vowel(stem, "o", "ue")
            has_boot = True
            if conj == "ir":
                sandal_stem = _es_replace_last_vowel(stem, "o", "u")
    elif lemma in ES_STEM_I:
        boot_stem = _es_replace_last_vowel(stem, "e", "i")
        sandal_stem = boot_stem
        has_boot = True

    vowel_cer = conj in ("er", "ir") and len(stem) >= 2 and stem[-1] == "c" and stem[-2] in "aeiou" and lemma not in ("hacer", "cocer", "mecer")
    vowel_er_ir = conj in ("er", "ir") and stem[-1] in "aeo"  # creer, leer, poseer, proveer

    if conj == "ar":
        st_e = _es_orth_before_e(stem)
        bt_e = _es_orth_before_e(boot_stem)
        pr = [boot_stem + "o", boot_stem + "as", boot_stem + "a", stem + "amos", stem + "áis", boot_stem + "an"]
        pt = [st_e + "é", stem + "aste", stem + "ó", stem + "amos", stem + "asteis", stem + "aron"]
        ip = [stem + e for e in ("aba", "abas", "aba", "ábamos", "abais", "aban")]
        sp = [bt_e + "e", bt_e + "es", bt_e + "e", st_e + "emos", st_e + "éis", bt_e + "en"]
        si = [stem + e for e in ("ara", "aras", "ara", "áramos", "arais", "aran")]
        im = [boot_stem + "a", bt_e + "e", stem + "ad", bt_e + "en"]
        ger = stem + "ando"
        pp = ES_IRREG_PP.get(lemma, stem + "ado")
    else:
        st_ao = _es_orth_before_ao(stem, vowel_cer)
        bt_ao = _es_orth_before_ao(boot_stem, vowel_cer)
        sd_ao = _es_orth_before_ao(sandal_stem, vowel_cer)
        p1_nos = "emos" if conj == "er" else "imos"
        p2_vos = "éis" if conj == "er" else "ís"
        imp_vos = "ed" if conj == "er" else "id"
        pr = [bt_ao + "o", boot_stem + "es", boot_stem + "e", stem + p1_nos, stem + p2_vos, boot_stem + "en"]
        if vowel_er_ir:
            pt = [stem + "í", stem + "íste", stem + "yó", stem + "ímos", stem + "ísteis", stem + "yeron"]
            si = [stem + "y" + e for e in ("era", "eras", "era", "éramos", "erais", "eran")]
            ger = stem + "yendo"
            pp = ES_IRREG_PP.get(lemma, stem + "ído")
        else:
            pt = [stem + "í", stem + "iste", sandal_stem + "ió", stem + "imos", stem + "isteis", sandal_stem + "ieron"]
            si = [sandal_stem + e for e in ("iera", "ieras", "iera", "iéramos", "ierais", "ieran")]
            ger = sandal_stem + "iendo"
            pp = ES_IRREG_PP.get(lemma, stem + "ido")
        ip = [stem + e for e in ("ía", "ías", "ía", "íamos", "íais", "ían")]
        sp = [bt_ao + "a", bt_ao + "as", bt_ao + "a", sd_ao + "amos", sd_ao + "áis", bt_ao + "an"]
        im = [boot_stem + "e", bt_ao + "a", stem + imp_vos, bt_ao + "an"]

    fu = [lemma + e for e in ("é", "ás", "á", "emos", "éis", "án")]
    co = [lemma + e for e in ("ía", "ías", "ía", "íamos", "íais", "ían")]
    tag = f"-{conj}" + (" · stem-ch." if has_boot else "")
    return {"k": "v", "pr": pr, "pt": pt, "ip": ip, "fu": fu, "co": co, "sp": sp, "si": si, "im": im, "ex": [ger, pp], "t": tag}


def _es_verb_from_um(forms_list: List[Tuple[str, str]], lemma: str) -> Optional[dict]:
    fmap: Dict[str, str] = {}
    for form, feat in forms_list:
        if feat not in fmap:
            # Skip Rioplatense vos forms (ending in -ás/-és/-ís for 2sg) if standard tú already present
            fmap[feat] = form
        elif feat == "V;IND;PRS;2;SG;INFM" and not form.endswith(("ás", "és", "ís")):
            fmap[feat] = form

    pr = [
        fmap.get("V;IND;PRS;1;SG", ""), fmap.get("V;IND;PRS;2;SG;INFM", ""), fmap.get("V;IND;PRS;3;SG", ""),
        fmap.get("V;IND;PRS;1;PL", ""), fmap.get("V;IND;PRS;2;PL", ""), fmap.get("V;IND;PRS;3;PL", ""),
    ]
    pt = [
        fmap.get("V;IND;PST;PFV;1;SG", ""), fmap.get("V;IND;PST;PFV;2;SG;INFM", ""), fmap.get("V;IND;PST;PFV;3;SG", ""),
        fmap.get("V;IND;PST;PFV;1;PL", ""), fmap.get("V;IND;PST;PFV;2;PL", ""), fmap.get("V;IND;PST;PFV;3;PL", ""),
    ]
    ip = [
        fmap.get("V;IND;PST;IPFV;1;SG", ""), fmap.get("V;IND;PST;IPFV;2;SG;INFM", ""), fmap.get("V;IND;PST;IPFV;3;SG", ""),
        fmap.get("V;IND;PST;IPFV;1;PL", ""), fmap.get("V;IND;PST;IPFV;2;PL", ""), fmap.get("V;IND;PST;IPFV;3;PL", ""),
    ]
    fu = [
        fmap.get("V;IND;FUT;1;SG", ""), fmap.get("V;IND;FUT;2;SG;INFM", ""), fmap.get("V;IND;FUT;3;SG", ""),
        fmap.get("V;IND;FUT;1;PL", ""), fmap.get("V;IND;FUT;2;PL", ""), fmap.get("V;IND;FUT;3;PL", ""),
    ]
    co = [
        fmap.get("V;COND;1;SG", ""), fmap.get("V;COND;2;SG;INFM", ""), fmap.get("V;COND;3;SG", ""),
        fmap.get("V;COND;1;PL", ""), fmap.get("V;COND;2;PL", ""), fmap.get("V;COND;3;PL", ""),
    ]
    sp = [
        fmap.get("V;SBJV;PRS;1;SG", ""), fmap.get("V;SBJV;PRS;2;SG;INFM", ""), fmap.get("V;SBJV;PRS;3;SG", ""),
        fmap.get("V;SBJV;PRS;1;PL", ""), fmap.get("V;SBJV;PRS;2;PL", ""), fmap.get("V;SBJV;PRS;3;PL", ""),
    ]
    si = [
        fmap.get("V;SBJV;PST;LGSPEC1;1;SG", ""), fmap.get("V;SBJV;PST;LGSPEC1;2;SG;INFM", ""), fmap.get("V;SBJV;PST;LGSPEC1;3;SG", ""),
        fmap.get("V;SBJV;PST;LGSPEC1;1;PL", ""), fmap.get("V;SBJV;PST;LGSPEC1;2;PL", ""), fmap.get("V;SBJV;PST;LGSPEC1;3;PL", ""),
    ]
    im = [
        fmap.get("V;IMP;POS;2;SG;INFM", ""), fmap.get("V;IMP;POS;2;SG;FORM", ""),
        fmap.get("V;IMP;POS;2;PL;INFM", ""), fmap.get("V;IMP;POS;2;PL;FORM", ""),
    ]
    ex = [fmap.get("V;V.CVB;PRS", ""), fmap.get("V;V.PTCP;PST;MASC;SG", "")]
    if not all(pr) or not all(pt) or not all(sp):
        return None
    conj = lemma[-2:] if lemma.endswith(("ar", "er", "ir")) else ""
    return {"k": "v", "pr": pr, "pt": pt, "ip": ip, "fu": fu, "co": co, "sp": sp, "si": si, "im": im, "ex": ex, "t": f"-{conj}" if conj else "verb"}


def _es_plural(w: str) -> str:
    if not w:
        return ""
    if w.endswith("z"):
        return w[:-1] + "ces"
    if w.endswith(("a", "e", "i", "o", "u", "á", "é", "ó")):
        return w + "s"
    if w.endswith(("s", "x")) and len(w) > 4 and not re.search(r"[áéíóú][sx]$", w):
        return w
    # Drop accent on final -ión / -án / -én / -ín / -ón / -ún when adding -es
    if w.endswith(("ión", "án", "én", "ín", "ón", "ún")):
        tr = str.maketrans("áéíóú", "aeiou")
        return w[:-2] + w[-2:].translate(tr) + "es"
    return w + "es"


ES_APOCOPATION = {"bueno": "buen", "malo": "mal", "primero": "primer", "tercero": "tercer", "alguno": "algún", "ninguno": "ningún", "grande": "gran", "uno": "un", "ciento": "cien"}


def build_spanish(
    freq: Counter,
    attested: Dict[Tuple[str, str], Counter],
    glossary: Dict[str, str],
    modern_gloss: Dict[Tuple[str, str], str],
    modern_gender: Dict[str, str],
    extra_meta: Dict[Tuple[str, str], dict],
):
    um_v: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    um_n: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    um_a: Dict[str, List[Tuple[str, str]]] = defaultdict(list)

    with open(RAW_DIR / "unimorph" / "spa.tsv", encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            lem, form, feat = parts[0], parts[1], parts[2]
            p0 = feat.split(";")[0]
            if p0 == "V":
                um_v[lem.lower()].append((form, feat))
            elif p0 == "N":
                um_n[lem.lower()].append((form, feat))
            elif p0 == "ADJ":
                um_a[lem.lower()].append((form, feat))

    entries: Dict[str, dict] = {}
    rev: Dict[str, List[str]] = {}
    index_rows: List[list] = []

    for key in CLOSED_TABLES["es"]:
        freq[key] = max(freq[key], 5000)

    for (lemma, kind), cnt in freq.most_common():
        key_str = f"{lemma}|{kind}"
        gloss = pick_entry_gloss(lemma, kind, modern_gloss, glossary)
        att_forms = [w for w, _ in attested.get((lemma, kind), Counter()).most_common(40)]
        att_set = set(att_forms)

        if (lemma, kind) in CLOSED_TABLES["es"]:
            entry = dict(CLOSED_TABLES["es"][(lemma, kind)])
            entries[key_str] = entry
            all_f = list(att_forms)
            for _, _, rows in entry["tbl"]:
                for row in rows:
                    all_f.extend(row[1:])
            add_rev_forms(rev, key_str, lemma, all_f)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])
            continue

        entry: Optional[dict] = None
        rev_forms: List[str] = list(att_forms)
        lem_low = lemma.lower()

        if kind == "v":
            if lem_low in ES_IRREG_FULL:
                entry = _es_conjugate_verb(lem_low, att_set)
            elif lem_low in um_v:
                entry = _es_verb_from_um(um_v[lem_low], lem_low)
            if entry is None:
                entry = _es_conjugate_verb(lem_low, att_set)
            if entry:
                rev_forms.extend(
                    entry["pr"] + entry["pt"] + entry["ip"] + entry["fu"] + entry["co"]
                    + entry["sp"] + entry["si"] + entry["im"] + entry["ex"]
                )
                # Also index -se imperfect subjunctive forms & agreed participles
                for s_f in entry["si"]:
                    if s_f.endswith("ra"):
                        rev_forms.append(s_f[:-2] + "se")
                    elif s_f.endswith("ras"):
                        rev_forms.append(s_f[:-3] + "ses")
                    elif s_f.endswith("ramos"):
                        rev_forms.append(s_f[:-5] + "semos")
                    elif s_f.endswith("rais"):
                        rev_forms.append(s_f[:-4] + "seis")
                    elif s_f.endswith("ran"):
                        rev_forms.append(s_f[:-3] + "sen")
                pp = entry["ex"][1]
                if pp.endswith("o"):
                    rev_forms.extend([pp[:-1] + "a", pp + "s", pp[:-1] + "as"])

        elif kind == "n":
            sg = lemma
            pl = ""
            gender = ""
            if lem_low in um_n:
                for form, feat in um_n[lem_low]:
                    parts = feat.split(";")
                    if "PL" in parts and not pl:
                        pl = form
                    if not gender:
                        if "MASC" in parts and "FEM" not in parts:
                            gender = "el · m."
                        elif "FEM" in parts and "MASC" not in parts:
                            gender = "la · f."
                        elif "MASC+FEM" in parts or "FEM+MASC" in parts:
                            gender = "el/la"
            if not pl:
                pl = _es_plural(sg)
            if not gender and modern_gender.get(lem_low):
                gender = modern_gender[lem_low]
            if not gender:
                if lem_low.endswith(("ción", "sión", "dad", "tad", "tud", "umbre")):
                    gender = "la · f."
                elif lem_low.endswith("a") and not lem_low.endswith(("ma", "pa", "ta", "día")):
                    gender = "la · f."
                elif lem_low.endswith("o") and lem_low != "mano":
                    gender = "el · m."
            entry = {"k": "n", "f": [sg, pl]}
            if gender:
                entry["t"] = gender
            rev_forms.extend([sg, pl])

        elif kind in ("a", "r"):
            ms, fs, mp, fp = lem_low, "", "", ""
            if lem_low in um_a:
                for form, feat in um_a[lem_low]:
                    parts = feat.split(";")
                    if "FEM" in parts and "SG" in parts and not fs:
                        fs = form
                    elif "MASC" in parts and "PL" in parts and not mp:
                        mp = form
                    elif "FEM" in parts and "PL" in parts and not fp:
                        fp = form
                    elif "PL" in parts and not mp:
                        mp = form
            if not fs:
                if lem_low.endswith("o"):
                    fs = lem_low[:-1] + "a"
                elif lem_low.endswith(("or", "ón", "án", "ín")) and lem_low not in ("mejor", "peor", "mayor", "menor", "anterior", "posterior", "superior", "inferior", "exterior", "interior"):
                    fs = lem_low + "a"
                else:
                    fs = lem_low
            if not mp:
                mp = _es_plural(ms)
            if not fp:
                fp = _es_plural(fs)
            entry = {"k": "a", "f": [ms, fs, mp, fp], "t": "adj." if kind == "a" else "pron."}
            if lem_low in ES_APOCOPATION:
                entry["ap"] = ES_APOCOPATION[lem_low]
                rev_forms.append(ES_APOCOPATION[lem_low])
            rev_forms.extend([ms, fs, mp, fp])

        elif kind == "b":
            meta = extra_meta.get((lemma, kind), {})
            w_cmp = meta.get("cmp") or ["", ""]
            cmp_f = w_cmp[0] if len(w_cmp) > 0 else ""
            sup_f = w_cmp[1] if len(w_cmp) > 1 else ""
            if cmp_f or sup_f:
                entry = {"k": "b", "cmp": [cmp_f, sup_f], "t": "adv."}
                rev_forms.extend([cmp_f, sup_f])
            else:
                entry = {"k": "b", "inv": 1, "t": "adv. · invariable"}

        elif kind == "x":
            meta = extra_meta.get((lemma, kind), {})
            subtag = meta.get("subtag") or "invariable"
            entry = {"k": "x", "inv": 1, "t": subtag}
            if subtag.startswith("prep.") and lem_low in ES_PREP_VARIANTS:
                variants = ES_PREP_VARIANTS[lem_low]
                entry["var"] = variants
                for v in variants:
                    rev_forms.append(v.split()[0])

        if entry is None and att_forms:
            entry = {"k": kind, "att": att_forms[:24]}

        if entry is not None:
            entries[key_str] = entry
            add_rev_forms(rev, key_str, lemma, rev_forms)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])

    return index_rows, entries, rev


# =============================================================================
# 5. FRENCH BUILDER (UniMorph fra + Irregular Core + Complete Rules + Kaikki)
# =============================================================================

FR_ETRE_VERBS = {
    "aller", "arriver", "descendre", "devenir", "entrer", "monter", "mourir",
    "naître", "partir", "passer", "rentrer", "rester", "retourner", "revenir",
    "sortir", "tomber", "venir", "parvenir", "intervenir", "survenir", "advenir",
    "redescendre", "remonter", "repartir", "ressortir", "retomber", "renaître",
}

FR_IRREG_FULL: Dict[str, dict] = {
    "être": {
        "pr": ["suis", "es", "est", "sommes", "êtes", "sont"],
        "ip": ["étais", "étais", "était", "étions", "étiez", "étaient"],
        "ps": ["fus", "fus", "fut", "fûmes", "fûtes", "furent"],
        "fu": ["serai", "seras", "sera", "serons", "serez", "seront"],
        "co": ["serais", "serais", "serait", "serions", "seriez", "seraient"],
        "sp": ["sois", "sois", "soit", "soyons", "soyez", "soient"],
        "si": ["fusse", "fusses", "fût", "fussions", "fussiez", "fussent"],
        "im": ["sois", "soyons", "soyez"],
        "ex": ["étant", "été", "avoir"],
    },
    "avoir": {
        "pr": ["ai", "as", "a", "avons", "avez", "ont"],
        "ip": ["avais", "avais", "avait", "avions", "aviez", "avaient"],
        "ps": ["eus", "eus", "eut", "eûmes", "eûtes", "eurent"],
        "fu": ["aurai", "auras", "aura", "aurons", "aurez", "auront"],
        "co": ["aurais", "aurais", "aurait", "aurions", "auriez", "auraient"],
        "sp": ["aie", "aies", "ait", "ayons", "ayez", "aient"],
        "si": ["eusse", "eusses", "eût", "eussions", "eussiez", "eussent"],
        "im": ["aie", "ayons", "ayez"],
        "ex": ["ayant", "eu", "avoir"],
    },
    "aller": {
        "pr": ["vais", "vas", "va", "allons", "allez", "vont"],
        "ip": ["allais", "allais", "allait", "allions", "alliez", "allaient"],
        "ps": ["allai", "allas", "alla", "allâmes", "allâtes", "allèrent"],
        "fu": ["irai", "iras", "ira", "irons", "irez", "iront"],
        "co": ["irais", "irais", "irait", "irions", "iriez", "iraient"],
        "sp": ["aille", "ailles", "aille", "allions", "alliez", "aillent"],
        "si": ["allasse", "allasses", "allât", "allassions", "allassiez", "allassent"],
        "im": ["va", "allons", "allez"],
        "ex": ["allant", "allé", "être"],
    },
    "faire": {
        "pr": ["fais", "fais", "fait", "faisons", "faites", "font"],
        "ip": ["faisais", "faisais", "faisait", "faisions", "faisiez", "faisaient"],
        "ps": ["fis", "fis", "fit", "fîmes", "fîtes", "firent"],
        "fu": ["ferai", "feras", "fera", "ferons", "ferez", "feront"],
        "co": ["ferais", "ferais", "ferait", "ferions", "feriez", "feraient"],
        "sp": ["fasse", "fasses", "fasse", "fassions", "fassiez", "fassent"],
        "si": ["fisse", "fisses", "fît", "fissions", "fissiez", "fissent"],
        "im": ["fais", "faisons", "faites"],
        "ex": ["faisant", "fait", "avoir"],
    },
    "pouvoir": {
        "pr": ["peux / puis", "peux", "peut", "pouvons", "pouvez", "peuvent"],
        "ip": ["pouvais", "pouvais", "pouvait", "pouvions", "pouviez", "pouvaient"],
        "ps": ["pus", "pus", "put", "pûmes", "pûtes", "purent"],
        "fu": ["pourrai", "pourras", "pourra", "pourrons", "pourrez", "pourront"],
        "co": ["pourrais", "pourrais", "pourrait", "pourrions", "pourriez", "pourraient"],
        "sp": ["puisse", "puisses", "puisse", "puissions", "puissiez", "puissent"],
        "si": ["pusse", "pusses", "pût", "pussions", "pussiez", "pussent"],
        "im": ["", "", ""],
        "ex": ["pouvant", "pu", "avoir"],
    },
    "voir": {
        "pr": ["vois", "vois", "voit", "voyons", "voyez", "voient"],
        "ip": ["voyais", "voyais", "voyait", "voyions", "voyiez", "voyaient"],
        "ps": ["vis", "vis", "vit", "vîmes", "vîtes", "virent"],
        "fu": ["verrai", "verras", "verra", "verrons", "verrez", "verront"],
        "co": ["verrais", "verrais", "verrait", "verrions", "verriez", "verraient"],
        "sp": ["voie", "voies", "voie", "voyions", "voyiez", "voient"],
        "si": ["visse", "visses", "vît", "vissions", "vissiez", "vissent"],
        "im": ["vois", "voyons", "voyez"],
        "ex": ["voyant", "vu", "avoir"],
    },
    "venir": {
        "pr": ["viens", "viens", "vient", "venons", "venez", "viennent"],
        "ip": ["venais", "venais", "venait", "venions", "veniez", "venaient"],
        "ps": ["vins", "vins", "vint", "vînmes", "vîntes", "vinrent"],
        "fu": ["viendrai", "viendras", "viendra", "viendrons", "viendrez", "viendront"],
        "co": ["viendrais", "viendrais", "viendrait", "viendrions", "viendriez", "viendraient"],
        "sp": ["vienne", "viennes", "vienne", "venions", "veniez", "viennent"],
        "si": ["vinsse", "vinsses", "vînt", "vinssions", "vinssiez", "vinssent"],
        "im": ["viens", "venons", "venez"],
        "ex": ["venant", "venu", "être"],
    },
    "prendre": {
        "pr": ["prends", "prends", "prend", "prenons", "prenez", "prennent"],
        "ip": ["prenais", "prenais", "prenait", "prenions", "preniez", "prenaient"],
        "ps": ["pris", "pris", "prit", "prîmes", "prîtes", "prirent"],
        "fu": ["prendrai", "prendras", "prendra", "prendrons", "prendrez", "prendront"],
        "co": ["prendrais", "prendrais", "prendrait", "prendrions", "prendriez", "prendraient"],
        "sp": ["prenne", "prennes", "prenne", "prenions", "preniez", "prennent"],
        "si": ["prisse", "prisses", "prît", "prissions", "prissiez", "prissent"],
        "im": ["prends", "prenons", "prenez"],
        "ex": ["prenant", "pris", "avoir"],
    },
    "mettre": {
        "pr": ["mets", "mets", "met", "mettons", "mettez", "mettent"],
        "ip": ["mettais", "mettais", "mettait", "mettions", "mettiez", "mettaient"],
        "ps": ["mis", "mis", "mit", "mîmes", "mîtes", "mirent"],
        "fu": ["mettrai", "mettras", "mettra", "mettrons", "mettrez", "mettront"],
        "co": ["mettrais", "mettrais", "mettrait", "mettrions", "mettriez", "mettraient"],
        "sp": ["mette", "mettes", "mette", "mettions", "mettiez", "mettent"],
        "si": ["misse", "misses", "mît", "missions", "missiez", "missent"],
        "im": ["mets", "mettons", "mettez"],
        "ex": ["mettant", "mis", "avoir"],
    },
    "lire": {
        "pr": ["lis", "lis", "lit", "lisons", "lisez", "lisent"],
        "ip": ["lisais", "lisais", "lisait", "lisions", "lisiez", "lisaient"],
        "ps": ["lus", "lus", "lut", "lûmes", "lûtes", "lurent"],
        "fu": ["lirai", "liras", "lira", "lirons", "lirez", "liront"],
        "co": ["lirais", "lirais", "lirait", "lirions", "liriez", "liraient"],
        "sp": ["lise", "lises", "lise", "lisions", "lisiez", "lisent"],
        "si": ["lusse", "lusses", "lût", "lussions", "lussiez", "lussent"],
        "im": ["lis", "lisons", "lisez"],
        "ex": ["lisant", "lu", "avoir"],
    },
    "naître": {
        "pr": ["nais", "nais", "naît", "naissons", "naissez", "naissent"],
        "ip": ["naissais", "naissais", "naissait", "naissions", "naissiez", "naissaient"],
        "ps": ["naquis", "naquis", "naquit", "naquîmes", "naquîtes", "naquirent"],
        "fu": ["naîtrai", "naîtras", "naîtra", "naîtrons", "naîtrez", "naîtront"],
        "co": ["naîtrais", "naîtrais", "naîtrait", "naîtrions", "naîtriez", "naîtraient"],
        "sp": ["naisse", "naisses", "naisse", "naissions", "naissiez", "naissent"],
        "si": ["naquisse", "naquisses", "naquît", "naquissions", "naquissiez", "naquissent"],
        "im": ["nais", "naissons", "naissez"],
        "ex": ["naissant", "né", "être"],
    },
    "mourir": {
        "pr": ["meurs", "meurs", "meurt", "mourons", "mourez", "meurent"],
        "ip": ["mourais", "mourais", "mourait", "mourions", "mouriez", "mouraient"],
        "ps": ["mourus", "mourus", "mourut", "mourûmes", "mourûtes", "moururent"],
        "fu": ["mourrai", "mourras", "mourra", "mourrons", "mourrez", "mourront"],
        "co": ["mourrais", "mourrais", "mourrait", "mourrions", "mourriez", "mourraient"],
        "sp": ["meure", "meures", "meure", "mourions", "mouriez", "meurent"],
        "si": ["mourusse", "mourusses", "mourût", "mourussions", "mourussiez", "mourussent"],
        "im": ["meurs", "mourons", "mourez"],
        "ex": ["mourant", "mort", "être"],
    },
}

FR_ADJ_PREVOWEL = {"beau": "bel", "nouveau": "nouvel", "vieux": "vieil", "fou": "fol", "mou": "mol"}
FR_ADJ_CMP = {
    "bon": ["meilleur", "le meilleur"],
    "mauvais": ["pire / plus mauvais", "le pire"],
    "petit": ["moindre / plus petit", "le moindre"],
}
FR_ADV_CMP = {
    "bien": ["mieux", "le mieux"],
    "mal": ["pis / plus mal", "le pis"],
    "beaucoup": ["plus", "le plus"],
    "peu": ["moins", "le moins"],
}


def _fr_verb_from_um(forms_list: List[Tuple[str, str]], lemma: str) -> Optional[dict]:
    fmap: Dict[str, str] = {}
    for form, feat in forms_list:
        if feat not in fmap:
            fmap[feat] = form
    pr = [fmap.get(f"V;IND;PRS;{p};{n}", "") for p, n in ((1,"SG"),(2,"SG"),(3,"SG"),(1,"PL"),(2,"PL"),(3,"PL"))]
    ip = [fmap.get(f"V;IND;PST;{p};{n};IPFV", "") for p, n in ((1,"SG"),(2,"SG"),(3,"SG"),(1,"PL"),(2,"PL"),(3,"PL"))]
    ps = [fmap.get(f"V;IND;PST;{p};{n};PFV", "") for p, n in ((1,"SG"),(2,"SG"),(3,"SG"),(1,"PL"),(2,"PL"),(3,"PL"))]
    fu = [fmap.get(f"V;IND;FUT;{p};{n}", "") for p, n in ((1,"SG"),(2,"SG"),(3,"SG"),(1,"PL"),(2,"PL"),(3,"PL"))]
    co = [fmap.get(f"V;COND;{p};{n}", "") for p, n in ((1,"SG"),(2,"SG"),(3,"SG"),(1,"PL"),(2,"PL"),(3,"PL"))]
    sp = [fmap.get(f"V;SBJV;PRS;{p};{n}", "") for p, n in ((1,"SG"),(2,"SG"),(3,"SG"),(1,"PL"),(2,"PL"),(3,"PL"))]
    si = [fmap.get(f"V;SBJV;PST;{p};{n}", "") for p, n in ((1,"SG"),(2,"SG"),(3,"SG"),(1,"PL"),(2,"PL"),(3,"PL"))]
    im = [fmap.get("V;POS;IMP;2;SG", ""), fmap.get("V;POS;IMP;1;PL", ""), fmap.get("V;POS;IMP;2;PL", "")]
    p_pres = fmap.get("V.PTCP;PRS", "")
    p_past = fmap.get("V.PTCP;PST", "")
    if not any(pr) and not any(ip):
        return None
    aux = "être" if lemma in FR_ETRE_VERBS else "avoir"
    grp = "-er" if lemma.endswith("er") and lemma != "aller" else ("-ir" if lemma.endswith("ir") else ("-re" if lemma.endswith("re") else "irreg."))
    tag = f"{grp} · {aux}" if aux == "être" else grp
    return {"k": "v", "pr": pr, "ip": ip, "ps": ps, "fu": fu, "co": co, "sp": sp, "si": si, "im": im, "ex": [p_pres, p_past, aux], "t": tag}


def _fr_conjugate_verb(lemma: str) -> Optional[dict]:
    """Complete deterministic French verb conjugator for irregular roots, prefixed derivatives, and regular -er/-ir/-re verbs."""
    if lemma in FR_IRREG_FULL:
        b = FR_IRREG_FULL[lemma]
        aux = b["ex"][2]
        return {"k": "v", **b, "t": "irreg. · être" if aux == "être" else "irreg."}

    # Prefixed irregular derivatives (comprendre, devenir, permettre, refaire, prévoir, relire, renaître...)
    for base in ("prendre", "venir", "mettre", "faire", "voir", "lire", "naître", "mourir"):
        if lemma.endswith(base) and len(lemma) > len(base):
            pfx = lemma[: -len(base)]
            if base == "lire" and pfx not in ("re", "é", "réé"):
                continue
            if base == "voir" and pfx not in ("re", "pré", "entre", "pour", "revoir"):
                continue
            b = FR_IRREG_FULL[base]
            aux = "être" if lemma in FR_ETRE_VERBS else "avoir"
            ent = {
                "k": "v",
                "pr": [pfx + x if x else "" for x in b["pr"]],
                "ip": [pfx + x if x else "" for x in b["ip"]],
                "ps": [pfx + x if x else "" for x in b["ps"]],
                "fu": [pfx + x if x else "" for x in b["fu"]],
                "co": [pfx + x if x else "" for x in b["co"]],
                "sp": [pfx + x if x else "" for x in b["sp"]],
                "si": [pfx + x if x else "" for x in b["si"]],
                "im": [pfx + x if x else "" for x in b["im"]],
                "ex": [pfx + b["ex"][0], pfx + b["ex"][1], aux],
                "t": "irreg. · être" if aux == "être" else "irreg.",
            }
            # prévoir / pourvoir have regular futur/cond (prévoirai / pourvoirai instead of *préverrai)
            if base == "voir" and pfx in ("pré", "pour"):
                ent["fu"] = [lemma + e for e in ("ai", "as", "a", "ons", "ez", "ont")]
                ent["co"] = [lemma + e for e in ("ais", "ais", "ait", "ions", "iez", "aient")]
            return ent

    aux = "être" if lemma in FR_ETRE_VERBS else "avoir"
    if lemma.endswith("er") and len(lemma) >= 4:
        st = lemma[:-2]
        st_ao = (st[:-1] + "ç") if st.endswith("c") else (st + "e" if st.endswith("g") else st)
        st_boot = (st[:-1] + "i") if lemma.endswith(("oyer", "uyer")) else st
        fu_st = st_boot + "er" if lemma.endswith(("oyer", "uyer")) else lemma
        return {
            "k": "v",
            "pr": [st_boot + "e", st_boot + "es", st_boot + "e", st_ao + "ons", st + "ez", st_boot + "ent"],
            "ip": [st_ao + "ais", st_ao + "ais", st_ao + "ait", st + "ions", st + "iez", st_ao + "aient"],
            "ps": [st_ao + "ai", st_ao + "as", st_ao + "a", st_ao + "âmes", st_ao + "âtes", st + "èrent"],
            "fu": [fu_st + e for e in ("ai", "as", "a", "ons", "ez", "ont")],
            "co": [fu_st + e for e in ("ais", "ais", "ait", "ions", "iez", "aient")],
            "sp": [st_boot + "e", st_boot + "es", st_boot + "e", st + "ions", st + "iez", st_boot + "ent"],
            "si": [st_ao + e for e in ("asse", "asses", "ât", "assions", "assiez", "assent")],
            "im": [st_boot + "e", st_ao + "ons", st + "ez"],
            "ex": [st_ao + "ant", st + "é", aux],
            "t": "-er · être" if aux == "être" else "-er",
        }
    if lemma.endswith("ir") and len(lemma) >= 4:
        st = lemma[:-2]
        return {
            "k": "v",
            "pr": [st + "is", st + "is", st + "it", st + "issons", st + "issez", st + "issent"],
            "ip": [st + "issais", st + "issais", st + "issait", st + "issions", st + "issiez", st + "issaient"],
            "ps": [st + "is", st + "is", st + "it", st + "îmes", st + "îtes", st + "irent"],
            "fu": [lemma + e for e in ("ai", "as", "a", "ons", "ez", "ont")],
            "co": [lemma + e for e in ("ais", "ais", "ait", "ions", "iez", "aient")],
            "sp": [st + "isse", st + "isses", st + "isse", st + "issions", st + "issiez", st + "issent"],
            "si": [st + "isse", st + "isses", st + "ît", st + "issions", st + "issiez", st + "issent"],
            "im": [st + "is", st + "issons", st + "issez"],
            "ex": [st + "issant", st + "i", aux],
            "t": "-ir · être" if aux == "être" else "-ir",
        }
    if lemma.endswith("re") and len(lemma) >= 4:
        st = lemma[:-2]
        fu_st = lemma[:-1]
        p3 = st if st.endswith(("d", "t")) else st + "t"
        return {
            "k": "v",
            "pr": [st + "s", st + "s", p3, st + "ons", st + "ez", st + "ent"],
            "ip": [st + "ais", st + "ais", st + "ait", st + "ions", st + "iez", st + "aient"],
            "ps": [st + "is", st + "is", st + "it", st + "îmes", st + "îtes", st + "irent"],
            "fu": [fu_st + e for e in ("ai", "as", "a", "ons", "ez", "ont")],
            "co": [fu_st + e for e in ("ais", "ais", "ait", "ions", "iez", "aient")],
            "sp": [st + "e", st + "es", st + "e", st + "ions", st + "iez", st + "ent"],
            "si": [st + "isse", st + "isses", st + "ît", st + "issions", st + "issiez", st + "issent"],
            "im": [st + "s", st + "ons", st + "ez"],
            "ex": [st + "ant", st + "u", aux],
            "t": "-re · être" if aux == "être" else "-re",
        }
    return None


def _fr_plural(w: str) -> str:
    if not w:
        return ""
    if w.endswith(("s", "x", "z")):
        return w
    if w.endswith(("eau", "au", "eu")) and w not in ("bleu", "pneu", "landau"):
        return w + "x"
    if w.endswith("al") and w not in ("bal", "carnaval", "festival", "récital", "chacal", "final", "fatal", "naval", "banal"):
        return w[:-2] + "aux"
    return w + "s"


def _fr_fem_adj(w: str) -> str:
    if not w or w.endswith("e"):
        return w
    if w.endswith("eux"):
        return w[:-1] + "se"
    if w.endswith("if"):
        return w[:-1] + "ve"
    if w.endswith("er"):
        return w[:-2] + "ère"
    if w.endswith(("el", "eil")):
        return w + "le"
    if w.endswith(("ien", "on")):
        return w + "ne"
    if w.endswith("et") and w in ("complet", "concret", "discret", "inquiet", "secret"):
        return w[:-2] + "ète"
    if w.endswith("et"):
        return w + "te"
    return w + "e"


def build_french(
    freq: Counter,
    attested: Dict[Tuple[str, str], Counter],
    glossary: Dict[str, str],
    modern_gloss: Dict[Tuple[str, str], str],
    modern_gender: Dict[str, str],
    extra_meta: Dict[Tuple[str, str], dict],
):
    # Load Kaikki inflection hints & modern French verb set FIRST (purges Old French verbs in fra.tsv!)
    lex_infl: Dict[Tuple[str, str], Dict[str, str]] = {}
    modern_fr_verbs: Set[str] = set()
    fr_lex_path = RAW_DIR / "lexicons" / "fr.json"
    if fr_lex_path.exists():
        raw_lex: Dict[str, list] = json.loads(fr_lex_path.read_text(encoding="utf-8"))
        for k_str, val in raw_lex.items():
            if "|" in k_str:
                l_part, k_part = k_str.split("|", 1)
                if k_part == "v":
                    modern_fr_verbs.add(l_part)
                if len(val) >= 5 and isinstance(val[4], dict):
                    lex_infl[(l_part, k_part)] = val[4]

    um_v: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    um_path = RAW_DIR / "unimorph" / "fra.tsv"
    if um_path.exists():
        with open(um_path, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\r\n").split("\t")
                if len(parts) < 3:
                    continue
                lem, form, feat = parts[0].lower(), parts[1], parts[2]
                if " " not in lem and (not modern_fr_verbs or lem in modern_fr_verbs):
                    um_v[lem].append((form, feat))

    entries: Dict[str, dict] = {}
    rev: Dict[str, List[str]] = {}
    index_rows: List[list] = []

    for key in CLOSED_TABLES["fr"]:
        freq[key] = max(freq[key], 5000)

    # Crisp dictionary glosses for French closed-class articles/pronouns (prevent Wiktionary homograph drift)
    fr_closed_gloss = {
        ("le", "d"): "the (definite article)",
        ("un", "d"): "a, an; some (indefinite article)",
        ("ce", "r"): "this, that, these, those",
        ("mon", "r"): "my (possessive)",
        ("ton", "r"): "your (sg. possessive)",
        ("son", "r"): "his, her, its (possessive)",
        ("notre", "r"): "our (possessive)",
        ("votre", "r"): "your (pl./formal possessive)",
        ("leur", "r"): "their (possessive)",
        ("je", "r"): "I, me",
        ("tu", "r"): "you (singular informal)",
        ("il", "r"): "he, she, it, they",
        ("nous", "r"): "we, us",
        ("vous", "r"): "you (plural / formal)",
        ("on", "r"): "one, people, we (impersonal)",
        ("se", "r"): "oneself, himself, herself, themselves",
        ("celui", "r"): "the one, that one, those",
        ("lequel", "r"): "which (one)",
        ("tout", "r"): "all, every, whole",
        ("quel", "r"): "which, what",
    }
    for ck, cg in fr_closed_gloss.items():
        modern_gloss[ck] = cg

    for (lemma, kind), cnt in freq.most_common():
        key_str = f"{lemma}|{kind}"
        gloss = pick_entry_gloss(lemma, kind, modern_gloss, glossary)
        att_forms = [w for w, _ in attested.get((lemma, kind), Counter()).most_common(40)]

        if (lemma, kind) in CLOSED_TABLES["fr"]:
            entry = dict(CLOSED_TABLES["fr"][(lemma, kind)])
            entries[key_str] = entry
            all_f = list(att_forms)
            for _, _, rows in entry["tbl"]:
                for row in rows:
                    all_f.extend(row[1:])
            add_rev_forms(rev, key_str, lemma, all_f)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])
            continue

        entry: Optional[dict] = None
        rev_forms: List[str] = list(att_forms)
        lem_low = lemma.lower()

        if kind == "v":
            if lem_low in FR_IRREG_FULL:
                entry = _fr_conjugate_verb(lem_low)
            elif lem_low in um_v:
                entry = _fr_verb_from_um(um_v[lem_low], lem_low)
            if entry is None:
                entry = _fr_conjugate_verb(lem_low)
            if entry:
                rev_forms.extend(
                    entry["pr"] + entry["ip"] + entry["ps"] + entry["fu"] + entry["co"]
                    + entry["sp"] + entry["si"] + entry["im"] + entry["ex"][:2]
                )
                pp = entry["ex"][1]
                if pp and not pp.endswith("e"):
                    rev_forms.extend([pp + "e", pp + "es"])
                if pp and not pp.endswith(("s", "x")):
                    rev_forms.append(pp + "s")

        elif kind == "n":
            infl = lex_infl.get((lem_low, "n"), {})
            sg = lemma
            pl = infl.get("pl") or _fr_plural(sg)
            gender = modern_gender.get(lem_low, "")
            if not gender:
                if lem_low.endswith(("tion", "sion", "té", "tée", "ure", "ance", "ence", "ie", "ette", "esse", "ise")):
                    gender = "la · f."
                elif lem_low.endswith(("ment", "age", "eau", "isme", "oir", "eur")):
                    gender = "le · m."
            entry = {"k": "n", "f": [sg, pl]}
            if gender:
                entry["t"] = gender
            rev_forms.extend([sg, pl])

        elif kind in ("a", "r"):
            infl = lex_infl.get((lem_low, "a"), {})
            ms = lem_low
            fs = infl.get("fs") or _fr_fem_adj(ms)
            mp = infl.get("mp") or _fr_plural(ms)
            fp = infl.get("fp") or _fr_plural(fs)
            entry = {"k": "a", "f": [ms, fs, mp, fp], "t": "adj." if kind == "a" else "pron."}
            if ms in FR_ADJ_PREVOWEL:
                entry["ap"] = FR_ADJ_PREVOWEL[ms]
                rev_forms.append(FR_ADJ_PREVOWEL[ms])
            if ms in FR_ADJ_CMP:
                entry["cmp"] = FR_ADJ_CMP[ms]
                rev_forms.extend([FR_ADJ_CMP[ms][0].split()[0]])
            rev_forms.extend([ms, fs, mp, fp])

        elif kind == "b":
            meta = extra_meta.get((lemma, kind), {})
            w_cmp = FR_ADV_CMP.get(lem_low) or meta.get("cmp") or ["", ""]
            cmp_f = w_cmp[0] if len(w_cmp) > 0 else ""
            sup_f = w_cmp[1] if len(w_cmp) > 1 else ""
            if cmp_f or sup_f:
                entry = {"k": "b", "cmp": [cmp_f, sup_f], "t": "adv."}
                rev_forms.extend([cmp_f.split()[0], sup_f])
            else:
                entry = {"k": "b", "inv": 1, "t": "adv. · invariable"}

        elif kind == "x":
            meta = extra_meta.get((lemma, kind), {})
            subtag = meta.get("subtag") or "invariable"
            entry = {"k": "x", "inv": 1, "t": subtag}
            if subtag.startswith("prep.") and lem_low in FR_PREP_VARIANTS:
                variants = FR_PREP_VARIANTS[lem_low]
                entry["var"] = variants
                for v in variants:
                    tok = v.split()[0]
                    if "'" not in tok:
                        rev_forms.append(tok)

        if entry is None and att_forms:
            entry = {"k": kind, "att": att_forms[:24]}

        if entry is not None:
            entries[key_str] = entry
            add_rev_forms(rev, key_str, lemma, rev_forms)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])

    return index_rows, entries, rev


# =============================================================================
# 6. CROATIAN (hr) & BOSNIAN (bs) BUILDER (UniMorph hbs + Kaikki + Rules)
# =============================================================================

def _bhs_strip_pitch(s: str) -> str:
    out: List[str] = []
    for ch in s:
        if ch in "čćđšžČĆĐŠŽ":
            out.append(ch)
        else:
            nfd = unicodedata.normalize("NFD", ch)
            out.append("".join(c for c in nfd if unicodedata.category(c) != "Mn"))
    return "".join(out)


def _bhs_closed_pronouns(lang: str) -> Dict[Tuple[str, str], dict]:
    who_lem = "ko" if lang == "bs" else "tko"
    what_lem = "šta" if lang == "bs" else "što"
    nobody_lem = "niko" if lang == "bs" else "nitko"
    tbls: Dict[Tuple[str, str], dict] = {
        ("ja", "r"): {
            "t": "1sg pron.",
            "tbl": [["Personal Pronoun (ja — I)", ["Case", "Full", "Clitic"], [
                ["Nom", "ja", "—"], ["Gen", "mene", "me"], ["Dat", "meni", "mi"],
                ["Acc", "mene", "me"], ["Voc", "—", "—"], ["Loc", "meni", "—"], ["Inst", "mnom / mnome", "—"],
            ]]],
        },
        ("ti", "r"): {
            "t": "2sg pron.",
            "tbl": [["Personal Pronoun (ti — you sg.)", ["Case", "Full", "Clitic"], [
                ["Nom", "ti", "—"], ["Gen", "tebe", "te"], ["Dat", "tebi", "ti"],
                ["Acc", "tebe", "te"], ["Voc", "ti", "—"], ["Loc", "tebi", "—"], ["Inst", "tobom", "—"],
            ]]],
        },
        ("on", "r"): {
            "t": "3rd pron.",
            "tbl": [["Personal Pronoun (on / ona / ono / oni)", ["Case", "Masc. / Neut.", "Fem.", "Plural"], [
                ["Nom", "on / ono", "ona", "oni / one / ona"],
                ["Gen", "njega / ga", "nje / je", "njih / ih"],
                ["Dat", "njemu / mu", "njoj / joj", "njima / im"],
                ["Acc", "njega / ga / nj", "nju / je / ju", "njih / ih"],
                ["Loc", "njemu", "njoj", "njima"],
                ["Inst", "njim / njime", "njom / njome", "njima"],
            ]]],
        },
        ("mi", "r"): {
            "t": "1pl pron.",
            "tbl": [["Personal Pronoun (mi — we)", ["Case", "Full", "Clitic"], [
                ["Nom", "mi", "—"], ["Gen", "nas", "nas"], ["Dat", "nama", "nam"],
                ["Acc", "nas", "nas"], ["Loc", "nama", "—"], ["Inst", "nama", "—"],
            ]]],
        },
        ("vi", "r"): {
            "t": "2pl / formal pron.",
            "tbl": [["Personal Pronoun (vi — you pl. / formal)", ["Case", "Full", "Clitic"], [
                ["Nom", "vi", "—"], ["Gen", "vas", "vas"], ["Dat", "vama", "vam"],
                ["Acc", "vas", "vas"], ["Voc", "vi", "—"], ["Loc", "vama", "—"], ["Inst", "vama", "—"],
            ]]],
        },
        ("sebe", "r"): {
            "t": "refl. pron.",
            "tbl": [["Reflexive Pronoun (sebe / se)", ["Case", "Full", "Clitic"], [
                ["Gen", "sebe", "se"], ["Dat", "sebi", "si"], ["Acc", "sebe", "se"],
                ["Loc", "sebi", "—"], ["Inst", "sobom", "—"],
            ]]],
        },
        (who_lem, "r"): {
            "t": "interr. pron.",
            "tbl": [[f"Interrogative Pronoun ({who_lem} — who)", ["Case", "Form"], [
                ["Nom", who_lem], ["Gen", "koga"], ["Dat", "kome / komu"],
                ["Acc", "koga"], ["Loc", "kome / komu"], ["Inst", "kim / kime"],
            ]]],
        },
        (what_lem, "r"): {
            "t": "interr. pron.",
            "tbl": [[f"Interrogative Pronoun ({what_lem} — what)", ["Case", "Form"], [
                ["Nom", what_lem], ["Gen", "čega"], ["Dat", "čemu"],
                ["Acc", what_lem], ["Loc", "čemu"], ["Inst", "čim / čime"],
            ]]],
        },
        (nobody_lem, "r"): {
            "t": "neg. pron.",
            "tbl": [[f"Negative Pronoun ({nobody_lem} — nobody)", ["Case", "Form"], [
                ["Nom", nobody_lem], ["Gen", "nikoga"], ["Dat", "nikome / nikomu"],
                ["Acc", "nikoga"], ["Loc", "nikome / nikomu"], ["Inst", "nikim / nikime"],
            ]]],
        },
        ("ništa", "r"): {
            "t": "neg. pron.",
            "tbl": [["Negative Pronoun (ništa — nothing)", ["Case", "Form"], [
                ["Nom", "ništa"], ["Gen", "ničega"], ["Dat", "ničemu"],
                ["Acc", "ništa"], ["Loc", "ničemu"], ["Inst", "ničim / ničime"],
            ]]],
        },
        ("ovaj", "r"): {
            "t": "dem. pron.",
            "tbl": [["Demonstrative (ovaj — this)", ["Case", "m.sg.", "n.sg.", "f.sg.", "pl."], [
                ["Nom", "ovaj", "ovo", "ova", "ovi / ove / ova"],
                ["Gen", "ovog(a)", "ovog(a)", "ove", "ovih"],
                ["Dat", "ovom(e)", "ovom(e)", "ovoj", "ovim(a)"],
                ["Acc", "ovaj / ovog(a)", "ovo", "ovu", "ove / ova"],
                ["Loc", "ovom(e)", "ovom(e)", "ovoj", "ovim(a)"],
                ["Inst", "ovim", "ovim", "ovom", "ovim(a)"],
            ]]],
        },
        ("taj", "r"): {
            "t": "dem. pron.",
            "tbl": [["Demonstrative (taj — that)", ["Case", "m.sg.", "n.sg.", "f.sg.", "pl."], [
                ["Nom", "taj", "to", "ta", "ti / te / ta"],
                ["Gen", "tog(a)", "tog(a)", "te", "tih"],
                ["Dat", "tom(e)", "tom(e)", "toj", "tim(a)"],
                ["Acc", "taj / tog(a)", "to", "tu", "te / ta"],
                ["Loc", "tom(e)", "tom(e)", "toj", "tim(a)"],
                ["Inst", "tim(e)", "tim(e)", "tom", "tim(a)"],
            ]]],
        },
        ("onaj", "r"): {
            "t": "dem. pron.",
            "tbl": [["Demonstrative (onaj — that over there)", ["Case", "m.sg.", "n.sg.", "f.sg.", "pl."], [
                ["Nom", "onaj", "ono", "ona", "oni / one / ona"],
                ["Gen", "onog(a)", "onog(a)", "one", "onih"],
                ["Dat", "onom(e)", "onom(e)", "onoj", "onim(a)"],
                ["Acc", "onaj / onog(a)", "ono", "onu", "one / ona"],
                ["Loc", "onom(e)", "onom(e)", "onoj", "onim(a)"],
                ["Inst", "onim", "onim", "onom", "onim(a)"],
            ]]],
        },
        ("koji", "r"): {
            "t": "rel. / interr. pron.",
            "tbl": [["Relative / Interrogative (koji — which, who)", ["Case", "m.sg.", "n.sg.", "f.sg.", "pl."], [
                ["Nom", "koji", "koje", "koja", "koji / koje / koja"],
                ["Gen", "kojeg(a)", "kojeg(a)", "koje", "kojih"],
                ["Dat", "kojem(u)", "kojem(u)", "kojoj", "kojim(a)"],
                ["Acc", "koji / kojeg(a)", "koje", "koju", "koje / koja"],
                ["Loc", "kojem(u)", "kojem(u)", "kojoj", "kojim(a)"],
                ["Inst", "kojim", "kojim", "kojom", "kojim(a)"],
            ]]],
        },
        ("moj", "r"): {
            "t": "poss. pron.",
            "tbl": [["Possessive (moj — my)", ["Case", "m.sg.", "n.sg.", "f.sg.", "pl."], [
                ["Nom", "moj", "moje", "moja", "moji / moje / moja"],
                ["Gen", "mog(a) / mojeg(a)", "mog(a) / mojeg(a)", "moje", "mojih"],
                ["Dat", "mom(e) / mojem(u)", "mom(e) / mojem(u)", "mojoj", "mojim(a)"],
                ["Acc", "moj / mog(a)", "moje", "moju", "moje / moja"],
                ["Loc", "mom(e) / mojem(u)", "mom(e) / mojem(u)", "mojoj", "mojim(a)"],
                ["Inst", "mojim", "mojim", "mojom", "mojim(a)"],
            ]]],
        },
        ("sav", "r"): {
            "t": "pron.",
            "tbl": [["Quantifier (sav — all, whole)", ["Case", "m.sg.", "n.sg.", "f.sg.", "pl."], [
                ["Nom", "sav", "sve", "sva", "svi / sve / sva"],
                ["Gen", "sveg(a)", "sveg(a)", "sve", "svih"],
                ["Dat", "svem(u)", "svem(u)", "svoj", "svim(a)"],
                ["Acc", "sav / sveg(a)", "sve", "svu", "sve / sva"],
                ["Loc", "svem(u)", "svem(u)", "svoj", "svim(a)"],
                ["Inst", "svim(e)", "svim(e)", "svom", "svim(a)"],
            ]]],
        },
    }
    return tbls


# Core irregular BHS verbs (not all present in UniMorph hbs.tsv, e.g. biti, moći, reći, ići, jesti)
# Value: (aspect, pr[6], pa[6], im[3], pt[5], ao[6], fut_stem_mode)
BHS_IRREG_VERBS: Dict[str, tuple] = {
    "biti": (
        "impf./perf.",
        ["sam / jesam", "si / jesi", "je / jest", "smo / jesmo", "ste / jeste", "su / jesu"],
        ["bio", "bila", "bilo", "bili", "bile", "bila"],
        ["budi", "budimo", "budite"],
        ["", "", "", "budući", "bivši"],
        ["bih", "bi", "bi", "bismo", "biste", "biše"],
        ["budem", "budeš", "bude", "budemo", "budete", "budu"],
    ),
    "htjeti": (
        "impf.",
        ["hoću / ću", "hoćeš / ćeš", "hoće / će", "hoćemo / ćemo", "hoćete / ćete", "hoće / će"],
        ["htio", "htjela", "htjelo", "htjeli", "htjele", "htjela"],
        ["htjedni", "htjednimo", "htjednite"],
        ["", "", "", "htijući", "htjevši"],
        ["htjedoh", "htjede", "htjede", "htjedosmo", "htjedoste", "htjedoše"],
        None,
    ),
    "moći": (
        "impf.",
        ["mogu", "možeš", "može", "možemo", "možete", "mogu"],
        ["mogao", "mogla", "moglo", "mogli", "mogle", "mogla"],
        ["", "", ""],
        ["", "", "", "mogući", "mogavši"],
        ["mogoh", "može", "može", "mogosmo", "mogoste", "mogoše"],
        None,
    ),
    "reći": (
        "perf.",
        ["rečem / reknem", "rečeš / rekneš", "reče / rekne", "rečemo / reknemo", "rečete / reknete", "reku / reknu"],
        ["rekao", "rekla", "reklo", "rekli", "rekle", "rekla"],
        ["reci", "recimo", "recite"],
        ["rečen", "rečena", "rečeno", "", "rekavši"],
        ["rekoh", "reče", "reče", "rekosmo", "rekoste", "rekoše"],
        None,
    ),
    "ići": (
        "impf.",
        ["idem", "ideš", "ide", "idemo", "idete", "idu"],
        ["išao", "išla", "išlo", "išli", "išle", "išla"],
        ["idi", "idimo", "idite"],
        ["", "", "", "idući", "išavši"],
        ["idoh", "ide", "ide", "idosmo", "idoste", "idoše"],
        None,
    ),
    "doći": (
        "perf.",
        ["dođem", "dođeš", "dođe", "dođemo", "dođete", "dođu"],
        ["došao", "došla", "došlo", "došli", "došle", "došla"],
        ["dođi", "dođimo", "dođite"],
        ["", "", "", "", "došavši"],
        ["dođoh", "dođe", "dođe", "dođosmo", "dođoste", "dođoše"],
        None,
    ),
    "poći": (
        "perf.",
        ["pođem", "pođeš", "pođe", "pođemo", "pođete", "pođu"],
        ["pošao", "pošla", "pošlo", "pošli", "pošle", "pošla"],
        ["pođi", "pođimo", "pođite"],
        ["", "", "", "", "pošavši"],
        ["pođoh", "pođe", "pođe", "pođosmo", "pođoste", "pođoše"],
        None,
    ),
    "otići": (
        "perf.",
        ["odem", "odeš", "ode", "odemo", "odete", "odu"],
        ["otišao", "otišla", "otišlo", "otišli", "otišle", "otišla"],
        ["odi", "odimo", "odite"],
        ["", "", "", "", "otišavši"],
        ["otidoh", "otide", "otide", "otidosmo", "otidoste", "otidoše"],
        None,
    ),
    "naći": (
        "perf.",
        ["nađem", "nađeš", "nađe", "nađemo", "nađete", "nađu"],
        ["našao", "našla", "našlo", "našli", "našle", "našla"],
        ["nađi", "nađimo", "nađite"],
        ["nađen", "nađena", "nađeno", "", "našavši"],
        ["nađoh", "nađe", "nađe", "nađosmo", "nađoste", "nađoše"],
        None,
    ),
    "proći": (
        "perf.",
        ["prođem", "prođeš", "prođe", "prođemo", "prođete", "prođu"],
        ["prošao", "prošla", "prošlo", "prošli", "prošle", "prošla"],
        ["prođi", "prođimo", "prođite"],
        ["prođen", "prođena", "prođeno", "", "prošavši"],
        ["prođoh", "prođe", "prođe", "prođosmo", "prođoste", "prođoše"],
        None,
    ),
    "ući": (
        "perf.",
        ["uđem", "uđeš", "uđe", "uđemo", "uđete", "uđu"],
        ["ušao", "ušla", "ušlo", "ušli", "ušle", "ušla"],
        ["uđi", "uđimo", "uđite"],
        ["", "", "", "", "ušavši"],
        ["uđoh", "uđe", "uđe", "uđosmo", "uđoste", "uđoše"],
        None,
    ),
    "izaći": (
        "perf.",
        ["izađem", "izađeš", "izađe", "izađemo", "izađete", "izađu"],
        ["izašao", "izašla", "izašlo", "izašli", "izašle", "izašla"],
        ["izađi", "izađimo", "izađite"],
        ["", "", "", "", "izašavši"],
        ["izađoh", "izađe", "izađe", "izađosmo", "izađoste", "izađoše"],
        None,
    ),
    "jesti": (
        "impf.",
        ["jedem", "jedeš", "jede", "jedemo", "jedete", "jedu"],
        ["jeo", "jela", "jelo", "jeli", "jele", "jela"],
        ["jedi", "jedimo", "jedite"],
        ["jeden", "jedena", "jedeno", "jedući", "jevši"],
        ["jedoh", "jede", "jede", "jedosmo", "jedoste", "jedoše"],
        None,
    ),
    "dati": (
        "perf.",
        ["dam", "daš", "da", "damo", "date", "daju"],
        ["dao", "dala", "dalo", "dali", "dale", "dala"],
        ["daj", "dajmo", "dajte"],
        ["dan / dat", "dana / data", "dano / dato", "", "davši"],
        ["dadoh", "dade", "dade", "dadosmo", "dadoste", "dadoše"],
        None,
    ),
    "uzeti": (
        "perf.",
        ["uzmem", "uzmeš", "uzme", "uzmemo", "uzmete", "uzmu"],
        ["uzeo", "uzela", "uzelo", "uzeli", "uzele", "uzela"],
        ["uzmi", "uzmimo", "uzmite"],
        ["uzet", "uzeta", "uzeto", "", "uzevši"],
        ["uzeh", "uze", "uze", "uzesmo", "uzeste", "uzeše"],
        None,
    ),
    "vidjeti": (
        "impf./perf.",
        ["vidim", "vidiš", "vidi", "vidimo", "vidite", "vide"],
        ["vidio", "vidjela", "vidjelo", "vidjeli", "vidjele", "vidjela"],
        ["vidi", "vidimo", "vidite"],
        ["viđen", "viđena", "viđeno", "videći", "vidjevši"],
        ["vidjeh", "vidje", "vidje", "vidjesmo", "vidjeste", "vidješe"],
        None,
    ),
    "znati": (
        "impf.",
        ["znam", "znaš", "zna", "znamo", "znate", "znaju"],
        ["znao", "znala", "znalo", "znali", "znale", "znala"],
        ["znaj", "znajmo", "znajte"],
        ["znan", "znana", "znano", "znajući", "znavši"],
        ["znah", "zna", "zna", "znasmo", "znaste", "znaše"],
        None,
    ),
    "imati": (
        "impf.",
        ["imam", "imaš", "ima", "imamo", "imate", "imaju"],
        ["imao", "imala", "imalo", "imali", "imale", "imala"],
        ["imaj", "imajmo", "imajte"],
        ["", "", "", "imajući", "imavši"],
        ["imah", "ima", "ima", "imasmo", "imaste", "imaše"],
        None,
    ),
    "nemati": (
        "impf.",
        ["nemam", "nemaš", "nema", "nemamo", "nemate", "nemaju"],
        ["nemao", "nemala", "nemalo", "nemali", "nemale", "nemala"],
        ["nemaj", "nemajmo", "nemajte"],
        ["", "", "", "nemajući", ""],
        None,
        None,
    ),
}

BHS_ADJ_CMP: Dict[str, List[str]] = {
    "dobar": ["bolji", "najbolji"],
    "loš": ["gori", "najgori"],
    "zao": ["gori", "najgori"],
    "velik": ["veći", "najveći"],
    "veliki": ["veći", "najveći"],
    "mali": ["manji", "najmanji"],
    "malen": ["manji", "najmanji"],
    "lijep": ["ljepši", "najljepši"],
    "dug": ["dulji / duži", "najdulji / najduži"],
    "kratak": ["kraći", "najkraći"],
    "lak": ["lakši", "najlakši"],
    "lahak": ["lakši", "najlakši"],
    "težak": ["teži", "najteži"],
    "visok": ["viši", "najviši"],
    "nizak": ["niži", "najniži"],
    "širok": ["širi", "najširi"],
    "uzak": ["uži", "najuži"],
    "jak": ["jači", "najjači"],
    "brz": ["brži", "najbrži"],
    "mlad": ["mlađi", "najmlađi"],
    "star": ["stariji", "najstariji"],
    "nov": ["noviji", "najnoviji"],
    "drag": ["draži", "najdraži"],
    "skup": ["skuplji", "najskuplji"],
    "sladak": ["slađi", "najslađi"],
    "tih": ["tiši", "najtiši"],
    "suh": ["suši", "najsuši"],
    "crn": ["crnji", "najcrnji"],
    "bijel": ["bjelji", "najbjelji"],
    "živ": ["življi", "najživlji"],
}

BHS_ADV_CMP: Dict[str, List[str]] = {
    "dobro": ["bolje", "najbolje"],
    "loše": ["gore", "najgore"],
    "mnogo": ["više", "najviše"],
    "puno": ["više", "najviše"],
    "malo": ["manje", "najmanje"],
    "brzo": ["brže", "najbrže"],
    "lako": ["lakše", "najlakše"],
    "lahko": ["lakše", "najlakše"],
    "teško": ["teže", "najteže"],
    "dugo": ["duže", "najduže"],
    "blizu": ["bliže", "najbliže"],
    "daleko": ["dalje", "najdalje"],
    "rano": ["ranije", "najranije"],
    "kasno": ["kasnije", "najkasnije"],
    "često": ["češće", "najčešće"],
    "lijepo": ["ljepše", "najljepše"],
}


def _bhs_future1_forms(lemma: str, lang: str) -> List[str]:
    aux = ["ću", "ćeš", "će", "ćemo", "ćete", "će"]
    if lemma.endswith("ti"):
        short_inf = lemma[:-1]
        if lang == "bs":
            # Bosnian standard recognizes both separated (pisat ću) and fused (pisaću) Future I for -ti verbs
            fused_stem = lemma[:-2]
            return [f"{short_inf} {a} / {fused_stem}{a}" for a in aux]
        return [f"{short_inf} {a}" for a in aux]
    return [f"{lemma} {a}" for a in aux]


def _bhs_verb_from_um(rows: List[Tuple[str, str]], lemma: str, lang: str, aspect: str) -> Optional[dict]:
    by_feat: Dict[str, str] = {}
    for form, feat in rows:
        f_clean = _bhs_strip_pitch(form).lower()
        if feat not in by_feat:
            by_feat[feat] = f_clean

    pr = [by_feat.get(f"V;PRS;{p};{n}", "") for n in ("SG", "PL") for p in ("1", "2", "3")]
    if not any(pr):
        return None
    pa = [
        by_feat.get("V.PTCP;ACT;PST;SG;MASC", ""),
        by_feat.get("V.PTCP;ACT;PST;SG;FEM", ""),
        by_feat.get("V.PTCP;ACT;PST;SG;NEUT", ""),
        by_feat.get("V.PTCP;ACT;PST;PL;MASC", ""),
        by_feat.get("V.PTCP;ACT;PST;PL;FEM", ""),
        by_feat.get("V.PTCP;ACT;PST;PL;NEUT", ""),
    ]
    im = [by_feat.get("V;IMP;2;SG", ""), by_feat.get("V;IMP;1;PL", ""), by_feat.get("V;IMP;2;PL", "")]
    ao = [by_feat.get(f"V;PST;{p};{n};LGSPEC2", "") for n in ("SG", "PL") for p in ("1", "2", "3")]
    pass_m = by_feat.get("V.PTCP;PASS;PST;SG;MASC", "")
    pass_f = by_feat.get("V.PTCP;PASS;PST;SG;FEM", "")
    pass_n = by_feat.get("V.PTCP;PASS;PST;SG;NEUT", "")
    pres_adv = (pr[5] + "ći") if pr[5] and aspect != "perf." else ""
    past_adv = (lemma[:-2] + "vši") if lemma.endswith(("ati", "iti", "eti", "uti")) else ""

    ent: dict = {
        "k": "v",
        "pr": pr,
        "pa": pa,
        "fu": _bhs_future1_forms(lemma, lang),
        "im": im,
        "pt": [pass_m, pass_f, pass_n, pres_adv, past_adv],
        "t": aspect or "verb",
    }
    if any(ao):
        ent["ao"] = ao
    return ent


def _bhs_conjugate_regular(lemma: str, lang: str, aspect: str) -> Optional[dict]:
    if len(lemma) < 4 or not lemma.endswith("ti"):
        return None
    if lemma.endswith("ovati"):
        st = lemma[:-5] + "uj"
        pr = [st + "em", st + "eš", st + "e", st + "emo", st + "ete", st + "u"]
        im = [st, st + "mo", st + "te"]
        l_st = lemma[:-2]
    elif lemma.endswith("evati"):
        st = lemma[:-5] + "uj"
        pr = [st + "em", st + "eš", st + "e", st + "emo", st + "ete", st + "u"]
        im = [st, st + "mo", st + "te"]
        l_st = lemma[:-2]
    elif lemma.endswith("ati"):
        st = lemma[:-2]
        pr = [st + "m", st + "š", st, st + "mo", st + "te", st + "ju"]
        im = [st + "j", st + "jmo", st + "jte"]
        l_st = st
    elif lemma.endswith("iti"):
        st = lemma[:-3]
        pr = [st + "im", st + "iš", st + "i", st + "imo", st + "ite", st + "e"]
        im = [st + "i", st + "imo", st + "ite"]
        l_st = lemma[:-2]
    elif lemma.endswith("nuti"):
        st = lemma[:-3]
        pr = [st + "em", st + "eš", st + "e", st + "emo", st + "ete", st + "u"]
        im = [st + "i", st + "imo", st + "ite"]
        l_st = lemma[:-2]
    else:
        return None

    pa = [l_st + "o", l_st + "la", l_st + "lo", l_st + "li", l_st + "le", l_st + "la"]
    pres_adv = (pr[5] + "ći") if aspect != "perf." else ""
    past_adv = l_st + "vši"
    return {
        "k": "v",
        "pr": pr,
        "pa": pa,
        "fu": _bhs_future1_forms(lemma, lang),
        "im": im,
        "pt": ["", "", "", pres_adv, past_adv],
        "t": aspect or "verb",
    }


def _bhs_decline_noun_regular(lemma: str, gender: str) -> Optional[dict]:
    if len(lemma) < 2:
        return None
    soft = lemma.endswith(("č", "ć", "đ", "š", "ž", "j", "lj", "nj"))
    if gender == "f." or (not gender and lemma.endswith("a")):
        if lemma.endswith("a"):
            st = lemma[:-1]
            # Sibilarization k->c, g->z, h->s in Dat/Loc sg
            dl_st = st[:-1] + "c" if st.endswith("k") and len(st) > 2 else (st[:-1] + "z" if st.endswith("g") and len(st) > 2 else st)
            voc = (st + "o") if len(st) >= 3 and not st.endswith(("ic", "k")) else (st + "e" if st.endswith("ic") else lemma)
            return {
                "k": "n", "t": "f.",
                "s": [lemma, st + "e", dl_st + "i", st + "u", voc, dl_st + "i", st + "om"],
                "p": [st + "e", lemma, st + "ama", st + "e", st + "e", st + "ama", st + "ama"],
            }
        # Consonant-ending feminine noun (noć, stvar, ljubav)
        return {
            "k": "n", "t": "f.",
            "s": [lemma, lemma + "i", lemma + "i", lemma, lemma + "i", lemma + "i", lemma + "i"],
            "p": [lemma + "i", lemma + "i", lemma + "ima", lemma + "i", lemma + "i", lemma + "ima", lemma + "ima"],
        }
    if gender == "n." or (not gender and lemma.endswith(("o", "e"))):
        if lemma.endswith(("o", "e")):
            st = lemma[:-1]
            ins = st + ("em" if lemma.endswith("e") else "om")
            return {
                "k": "n", "t": "n.",
                "s": [lemma, st + "a", st + "u", lemma, lemma, st + "u", ins],
                "p": [st + "a", st + "a", st + "ima", st + "a", st + "a", st + "ima", st + "ima"],
            }
    # Masculine (animate vs inanimate)
    is_anim = gender == "m.anim."
    tag = "m.anim." if is_anim else "m.inan."
    if lemma.endswith("a"):
        # Masculine -a nouns (kolega, komšija, sudija, sluga)
        st = lemma[:-1]
        return {
            "k": "n", "t": "m.anim.",
            "s": [lemma, st + "e", st + "i", st + "u", st + "o", st + "i", st + "om"],
            "p": [st + "e", lemma, st + "ama", st + "e", st + "e", st + "ama", st + "ama"],
        }
    ins = lemma + ("em" if soft else "om")
    voc = lemma + ("u" if soft or lemma.endswith(("k", "g", "h")) else "e")
    acc = (lemma + "a") if is_anim else lemma
    # Monosyllabic masculine nouns typically take -ov-/-ev- infix in plural (grad -> gradovi, muž -> muževi)
    vowels = sum(1 for c in lemma if c in "aeiou")
    pl_st = lemma + ("ev" if soft else "ov") if (vowels == 1 and len(lemma) >= 3) else lemma
    return {
        "k": "n", "t": tag,
        "s": [lemma, lemma + "a", lemma + "u", acc, voc, lemma + "u", ins],
        "p": [pl_st + "i", pl_st + "a", pl_st + "ima", pl_st + "e", pl_st + "i", pl_st + "ima", pl_st + "ima"],
    }


def _bhs_decline_adj_regular(lemma: str, def_form: str = "") -> Optional[List[List[str]]]:
    if len(lemma) < 2:
        return None
    if def_form and def_form.endswith("i"):
        st = def_form[:-1]
    elif lemma.endswith("i"):
        st = lemma[:-1]
    elif lemma.endswith(("an", "ar", "ak", "ao")) and len(lemma) >= 4:
        # Common fleeting-a (dobar -> dobr-, hladan -> hladn-)
        st = lemma[:-2] + ("l" if lemma.endswith("ao") else lemma[-1])
    else:
        st = lemma
    soft = st.endswith(("č", "ć", "đ", "š", "ž", "j", "lj", "nj"))
    n_nom = st + ("e" if soft else "o")
    mg = st + ("eg(a)" if soft else "og(a)")
    md = st + ("em(u)" if soft else "om(e)")
    return [
        [lemma if not lemma.endswith("i") else st + "i", n_nom, st + "a", st + "i", st + "e"],
        [mg, mg, st + "e", st + "ih", st + "ih"],
        [md, md, st + "oj", st + "im(a)", st + "im(a)"],
        [f"{lemma} / {mg}", n_nom, st + "u", st + "e", st + "e"],
        [st + "i", n_nom, st + "a", st + "i", st + "e"],
        [md, md, st + "oj", st + "im(a)", st + "im(a)"],
        [st + "im", st + "im", st + "om", st + "im(a)", st + "im(a)"],
    ]


_BHS_SHARED_CACHE = None


def _load_bhs_shared_morph():
    global _BHS_SHARED_CACHE
    if _BHS_SHARED_CACHE is not None:
        return _BHS_SHARED_CACHE

    um_v: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    um_n: Dict[str, Dict[str, str]] = defaultdict(dict)
    um_a: Dict[str, Dict[str, str]] = defaultdict(dict)

    um_path = RAW_DIR / "unimorph" / "hbs.tsv"
    if um_path.exists():
        with open(um_path, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\r\n").split("\t")
                if len(p) < 3:
                    continue
                lem = _bhs_strip_pitch(p[0]).lower()
                form = _bhs_strip_pitch(p[1]).lower()
                feat = p[2]
                if " " in lem:
                    continue
                top = feat.split(";", 1)[0]
                if top in ("V", "V.PTCP"):
                    um_v[lem].append((form, feat))
                elif top == "N":
                    if feat not in um_n[lem]:
                        um_n[lem][feat] = form
                elif top == "ADJ":
                    if feat not in um_a[lem]:
                        um_a[lem][feat] = form

    ki_path = RAW_DIR / "lexicons" / "bhs_kaikki_infl.json"
    kaikki_infl: Dict[str, dict] = json.loads(ki_path.read_text(encoding="utf-8")) if ki_path.exists() else {}
    _BHS_SHARED_CACHE = (um_v, um_n, um_a, kaikki_infl)
    return _BHS_SHARED_CACHE


def build_bhs(
    lang: str,
    freq: Counter,
    attested: Dict[Tuple[str, str], Counter],
    glossary: Dict[str, str],
    modern_gloss: Dict[Tuple[str, str], str],
    modern_gender: Dict[str, str],
    extra_meta: Dict[Tuple[str, str], dict],
):
    um_v, um_n, um_a, kaikki_infl = _load_bhs_shared_morph()
    closed = _bhs_closed_pronouns(lang)

    # Load verb aspect hints from raw_data/lexicons/{lang}.json
    verb_aspect: Dict[str, str] = {}
    lex_path = RAW_DIR / "lexicons" / f"{lang}.json"
    if lex_path.exists():
        raw_lex: Dict[str, list] = json.loads(lex_path.read_text(encoding="utf-8"))
        for k_str, val in raw_lex.items():
            if k_str.endswith("|v") and len(val) >= 3 and val[2]:
                verb_aspect[k_str.split("|", 1)[0]] = str(val[2])

    entries: Dict[str, dict] = {}
    rev: Dict[str, List[str]] = {}
    index_rows: List[list] = []

    for key in closed:
        freq[key] = max(freq[key], 5000)

    # Crisp closed pronoun glosses
    closed_gloss = {
        ("ja", "r"): "I, me", ("ti", "r"): "you (singular informal)", ("on", "r"): "he, she, it, they",
        ("mi", "r"): "we, us", ("vi", "r"): "you (plural / formal)", ("sebe", "r"): "oneself",
        ("tko", "r"): "who", ("ko", "r"): "who", ("što", "r"): "what; that", ("šta", "r"): "what",
        ("nitko", "r"): "nobody, no one", ("niko", "r"): "nobody, no one", ("ništa", "r"): "nothing",
        ("ovaj", "r"): "this", ("taj", "r"): "that", ("onaj", "r"): "that (over there)",
        ("koji", "r"): "which, who, that", ("moj", "r"): "my, mine", ("sav", "r"): "all, whole, entire",
    }
    for ck, cg in closed_gloss.items():
        if ck in closed:
            modern_gloss[ck] = cg

    # Ensure core verbs & Bosnian/Croatian showcase nouns always have crisp primary glosses
    modern_gloss[("biti", "v")] = "to be, to exist"
    modern_gloss[("htjeti", "v")] = "to want; will (future auxiliary)"
    modern_gloss[("moći", "v")] = "can, to be able to"
    modern_gloss[("ići", "v")] = "to go"
    modern_gloss[("reći", "v")] = "to say, to tell"
    modern_gloss[("raditi", "v")] = "to work; to do"
    modern_gloss[("pisati", "v")] = "to write"
    modern_gloss[("čovjek", "n")] = "man, person, human"
    modern_gloss[("pas", "n")] = "dog"
    modern_gloss[("kuća", "n")] = "house, home"
    modern_gloss[("dijete", "n")] = "child"

    um_n_cases = ["NOM", "GEN", "DAT", "ACC", "VOC", "ESS", "INS"]

    for (lemma, kind), cnt in freq.most_common():
        key_str = f"{lemma}|{kind}"
        gloss = pick_entry_gloss(lemma, kind, modern_gloss, glossary)
        att_forms = [w for w, _ in attested.get((lemma, kind), Counter()).most_common(40)]
        lem_low = lemma.lower()

        if (lemma, kind) in closed:
            entry = dict(closed[(lemma, kind)])
            entries[key_str] = entry
            all_f = list(att_forms)
            for _, _, rows in entry["tbl"]:
                for row in rows:
                    all_f.extend(row[1:])
            add_rev_forms(rev, key_str, lemma, all_f)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])
            continue

        entry: Optional[dict] = None
        rev_forms: List[str] = list(att_forms)

        if kind == "v":
            asp = verb_aspect.get(lem_low, "")
            if lem_low in BHS_IRREG_VERBS:
                i_asp, pr, pa, im, pt, ao, fu_override = BHS_IRREG_VERBS[lem_low]
                fu = fu_override if fu_override is not None else _bhs_future1_forms(lem_low, lang)
                entry = {"k": "v", "pr": pr, "pa": pa, "fu": fu, "im": im, "pt": pt, "t": i_asp}
                if ao:
                    entry["ao"] = ao
            elif lem_low in um_v:
                entry = _bhs_verb_from_um(um_v[lem_low], lem_low, lang, asp)
            if entry is None:
                entry = _bhs_conjugate_regular(lem_low, lang, asp)
            if entry:
                for arr_k in ("pr", "pa", "im", "pt", "ao"):
                    for f_val in entry.get(arr_k) or ():
                        for part in f_val.split("/"):
                            tok = part.strip()
                            if tok and " " not in tok:
                                rev_forms.append(tok)
                # Register short future infinitive (e.g. "pisat", "radit") & Bosnian fused future ("pisaću", "radiću")
                if lem_low.endswith("ti"):
                    rev_forms.append(lem_low[:-1])
                    if lang == "bs":
                        st_f = lem_low[:-2]
                        rev_forms.extend([st_f + a for a in ("ću", "ćeš", "će", "ćemo", "ćete")])

        elif kind == "n":
            gender = modern_gender.get(lem_low, "")
            if lem_low in um_n:
                d = um_n[lem_low]
                sg = [d.get(f"N;{c};SG", "") for c in um_n_cases]
                pl = [d.get(f"N;{c};PL", "") for c in um_n_cases]
                if not gender:
                    if lem_low.endswith("a"):
                        gender = "f."
                    elif lem_low.endswith(("o", "e")):
                        gender = "n."
                    elif sg[3] and sg[1] and sg[3] == sg[1] and sg[3] != sg[0]:
                        gender = "m.anim."
                    else:
                        gender = "m.inan."
                elif gender == "m.inan." and sg[3] and sg[1] and sg[3] == sg[1] and sg[3] != sg[0]:
                    gender = "m.anim."
                entry = {"k": "n", "t": gender, "s": sg, "p": pl}
                rev_forms.extend([x for x in sg + pl if x])
            elif key_str in kaikki_infl and "s" in kaikki_infl[key_str]:
                kt = kaikki_infl[key_str]
                sg, pl = kt["s"], kt["p"]
                if not gender:
                    if lem_low.endswith("a"):
                        gender = "f."
                    elif lem_low.endswith(("o", "e")):
                        gender = "n."
                    elif sg[3] and sg[1] and sg[3] == sg[1] and sg[3] != sg[0]:
                        gender = "m.anim."
                    else:
                        gender = "m.inan."
                entry = {"k": "n", "t": gender, "s": sg, "p": pl}
                rev_forms.extend([x for x in sg + pl if x])
            else:
                entry = _bhs_decline_noun_regular(lem_low, gender)
                if entry:
                    rev_forms.extend([x for x in entry["s"] + entry["p"] if x])

        elif kind == "a":
            kmeta = kaikki_infl.get(key_str, {})
            cmp_pair = BHS_ADJ_CMP.get(lem_low)
            if not cmp_pair and (kmeta.get("cmp") or kmeta.get("sup")):
                c_f = kmeta.get("cmp", "")
                s_f = kmeta.get("sup", "") or (f"naj{c_f}" if c_f else "")
                cmp_pair = [c_f, s_f]
            if not cmp_pair and lem_low in um_a:
                c_um = um_a[lem_low].get("ADJ;CMPR;MASC;NOM;SG", "")
                s_um = um_a[lem_low].get("ADJ;SPRL;MASC;NOM;SG", "")
                if c_um or s_um:
                    cmp_pair = [c_um, s_um]

            # Build 7x5 case-by-gender matrix (including 5. Voc, which uses definite -i in m.sg.) from UniMorph hbs or regular BHS rule
            c_mat = None
            if lem_low in um_a:
                ad = um_a[lem_low]
                def _ag(case_code: str, gen: str, num: str, anim: str = "") -> str:
                    for pref in ("DEF", "INDF"):
                        k1 = f"ADJ;{pref};{gen};{case_code};{num}" + (f";{anim}" if anim else "")
                        if k1 in ad:
                            return ad[k1]
                    return ""
                nom_row = [lem_low, _ag("NOM", "NEUT", "SG"), _ag("NOM", "FEM", "SG"), _ag("NOM", "MASC", "PL"), _ag("NOM", "FEM", "PL")]
                if any(nom_row[1:]):
                    acc_m_in = _ag("ACC", "MASC", "SG", "INAN") or lem_low
                    acc_m_an = _ag("ACC", "MASC", "SG", "ANIM") or _ag("GEN", "MASC", "SG")
                    c_mat = [
                        nom_row,
                        [_ag("GEN", "MASC", "SG"), _ag("GEN", "NEUT", "SG"), _ag("GEN", "FEM", "SG"), _ag("GEN", "MASC", "PL"), _ag("GEN", "FEM", "PL")],
                        [_ag("DAT", "MASC", "SG"), _ag("DAT", "NEUT", "SG"), _ag("DAT", "FEM", "SG"), _ag("DAT", "MASC", "PL"), _ag("DAT", "FEM", "PL")],
                        [f"{acc_m_in} / {acc_m_an}" if acc_m_an and acc_m_an != acc_m_in else acc_m_in, _ag("ACC", "NEUT", "SG"), _ag("ACC", "FEM", "SG"), _ag("ACC", "MASC", "PL"), _ag("ACC", "FEM", "PL")],
                        [_ag("VOC", "MASC", "SG") or nom_row[0], _ag("VOC", "NEUT", "SG") or nom_row[1], _ag("VOC", "FEM", "SG") or nom_row[2], _ag("VOC", "MASC", "PL") or nom_row[3], _ag("VOC", "FEM", "PL") or nom_row[4]],
                        [_ag("ESS", "MASC", "SG"), _ag("ESS", "NEUT", "SG"), _ag("ESS", "FEM", "SG"), _ag("ESS", "MASC", "PL"), _ag("ESS", "FEM", "PL")],
                        [_ag("INS", "MASC", "SG"), _ag("INS", "NEUT", "SG"), _ag("INS", "FEM", "SG"), _ag("INS", "MASC", "PL"), _ag("INS", "FEM", "PL")],
                    ]
                    for fv in ad.values():
                        if " " not in fv:
                            rev_forms.append(fv)
            if c_mat is None:
                c_mat = _bhs_decline_adj_regular(lem_low, kmeta.get("def", ""))
            if c_mat:
                entry = {"k": "a", "c": c_mat, "t": "adj."}
                if cmp_pair and (cmp_pair[0] or cmp_pair[1]):
                    entry["cmp"] = cmp_pair
                    for cf in cmp_pair:
                        for part in cf.split("/"):
                            if part.strip():
                                rev_forms.append(part.strip())
                for row in c_mat:
                    for cell in row:
                        for part in cell.split("/"):
                            tok = re.sub(r"\([^)]*\)", "", part).strip()
                            if tok:
                                rev_forms.append(tok)

        elif kind == "b":
            meta = extra_meta.get((lemma, kind), {})
            w_cmp = BHS_ADV_CMP.get(lem_low) or meta.get("cmp") or ["", ""]
            cmp_f = w_cmp[0] if len(w_cmp) > 0 else ""
            sup_f = w_cmp[1] if len(w_cmp) > 1 else ""
            if cmp_f or sup_f:
                entry = {"k": "b", "cmp": [cmp_f, sup_f], "t": "adv."}
                rev_forms.extend([cmp_f, sup_f])
            else:
                entry = {"k": "b", "inv": 1, "t": "adv. · invariable"}

        elif kind == "x":
            meta = extra_meta.get((lemma, kind), {})
            subtag = meta.get("subtag") or "invariable"
            if lem_low in BHS_PREP_INFO:
                gov, var = BHS_PREP_INFO[lem_low]
                gov_short = " / ".join(g.split(" ")[0] for g in gov)
                entry = {"k": "x", "inv": 1, "t": f"prep. · + {gov_short}", "gov": gov}
                if var:
                    entry["var"] = var
            else:
                entry = {"k": "x", "inv": 1, "t": subtag}

        if entry is None and att_forms:
            entry = {"k": kind, "att": att_forms[:24]}

        if entry is not None:
            entries[key_str] = entry
            add_rev_forms(rev, key_str, lemma, rev_forms)
            index_rows.append([lemma, kind, gloss, bucket_of(lemma), entry.get("t", "")])

    return index_rows, entries, rev


def build_croatian(freq, attested, glossary, modern_gloss, modern_gender, extra_meta):
    return build_bhs("hr", freq, attested, glossary, modern_gloss, modern_gender, extra_meta)


def build_bosnian(freq, attested, glossary, modern_gloss, modern_gender, extra_meta):
    return build_bhs("bs", freq, attested, glossary, modern_gloss, modern_gender, extra_meta)


# =============================================================================
# SHARD WRITER & CLI
# =============================================================================

def write_sharded_dict(lang: str, index_rows: List[list], entries: Dict[str, dict], rev: Dict[str, List[str]]) -> None:
    out_dir = DICT_ROOT / lang
    entries_dir = out_dir / "entries"
    rev_dir = out_dir / "rev"
    entries_dir.mkdir(parents=True, exist_ok=True)
    rev_dir.mkdir(parents=True, exist_ok=True)

    # Clear stale shards if re-running
    for d in (entries_dir, rev_dir):
        for p in d.glob("*.json"):
            p.unlink()

    (out_dir / "index.json").write_text(
        json.dumps(index_rows, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    by_entry_bucket: Dict[str, Dict[str, dict]] = defaultdict(dict)
    for key_str, payload in entries.items():
        lem = key_str.split("|", 1)[0]
        by_entry_bucket[bucket_of(lem)][key_str] = payload
    for b, obj in sorted(by_entry_bucket.items()):
        (entries_dir / f"{b}.json").write_text(
            json.dumps(obj, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    by_rev_bucket: Dict[str, Dict[str, List[str]]] = defaultdict(dict)
    for folded, keys in rev.items():
        by_rev_bucket[bucket_of(folded)][folded] = keys
    for b, obj in sorted(by_rev_bucket.items()):
        (rev_dir / f"{b}.json").write_text(
            json.dumps(obj, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

    total_mb = sum(f.stat().st_size for f in out_dir.rglob("*.json")) / (1024 * 1024)
    full_paradigms = sum(1 for v in entries.values() if "att" not in v)
    print(
        f"  [OK] dict/{lang}: {len(index_rows):6,d} entries ({full_paradigms:6,d} full paradigms, "
        f"{len(rev):7,d} reverse forms) | {total_mb:5.2f} MB",
        flush=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--langs", nargs="*", default=["pl", "de", "cs", "es", "fr", "hr", "bs"])
    args = parser.parse_args()

    t0 = time.time()
    builders = {
        "pl": build_polish,
        "de": build_german,
        "cs": build_czech,
        "es": build_spanish,
        "fr": build_french,
        "hr": build_croatian,
        "bs": build_bosnian,
    }
    for lang in args.langs:
        t1 = time.time()
        print(f"Building dictionary for [{lang}]...", flush=True)
        freq, attested = collect_corpus_vocab(lang)
        glossary = load_glossary(lang)
        freq, modern_gloss, modern_gender, extra_meta = merge_modern_lexicon(lang, freq, glossary)
        index_rows, entries, rev = builders[lang](freq, attested, glossary, modern_gloss, modern_gender, extra_meta)
        write_sharded_dict(lang, index_rows, entries, rev)
        print(f"       ({time.time() - t1:.1f}s)", flush=True)

    print(f"\nAll dictionaries built in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
