"""
Stream-download open modern frequency lists (FrequencyWords 50k) and Wiktionary
extracts (kaikki.org CC-BY-SA 4.0) for Polish, German, Czech, and Spanish, and
extract compact modern base-lemma lexicons into raw_data/lexicons/{lang}.json.

Each output file maps "lemma|kind" -> [gloss, freq_score, gender_hint] for clean,
single-word inflectable lemmas (verbs, nouns, adjectives, pronouns, articles).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import gzip
import json
import re
import subprocess
import tarfile
import time
import urllib.request
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "raw_data"
FREQ_DIR = RAW_DIR / "freq"
LEX_DIR = RAW_DIR / "lexicons"

LANG_CONFIG = {
    "pl": {
        "kaikki": "https://kaikki.org/dictionary/Polish/kaikki.org-dictionary-Polish.jsonl.gz",
        "freq": "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/pl/pl_50k.txt",
        "alpha_re": re.compile(r"^[A-Za-zĄąĆćĘęŁłŃńÓóŚśŹźŻż]+$"),
    },
    "de": {
        "kaikki": "https://kaikki.org/dictionary/German/kaikki.org-dictionary-German.jsonl.gz",
        "freq": "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/de/de_50k.txt",
        "alpha_re": re.compile(r"^[A-Za-zÄäÖöÜüßẞ]+$"),
    },
    "cs": {
        "kaikki": "https://kaikki.org/dictionary/Czech/kaikki.org-dictionary-Czech.jsonl.gz",
        "freq": "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/cs/cs_50k.txt",
        "alpha_re": re.compile(r"^[A-Za-zÁáČčĎďÉéĚěÍíŇňÓóŘřŠšŤťÚúŮůÝýŽž]+$"),
    },
    "es": {
        "kaikki": "https://kaikki.org/dictionary/Spanish/kaikki.org-dictionary-Spanish.jsonl.gz",
        "freq": "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/es/es_50k.txt",
        "alpha_re": re.compile(r"^[A-Za-zÁáÉéÍíÑñÓóÚúÜü]+$"),
    },
    "fr": {
        "kaikki": "https://kaikki.org/dictionary/French/kaikki.org-dictionary-French.jsonl.gz",
        "freq": "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/fr/fr_50k.txt",
        "alpha_re": re.compile(r"^[A-Za-zÀÂÆÇÉÈÊËÎÏÔŒÙÛÜŸàâæçéèêëîïôœùûüÿ]+$"),
    },
}

POS_MAP = {
    "verb": "v",
    "noun": "n",
    "adj": "a",
    "pron": "r",
    "det": "d",
    "article": "d",
}

SKIP_SENSE_TAGS = {
    "form-of",
    "alt-of",
    "obsolete",
    "archaic",
    "misspelling",
    "abbreviation",
    "initialism",
    "acronym",
    "dialectal",
    "rare",
}

FORM_GLOSS_RE = re.compile(
    r"^(?:inflection|plural|singular|nominative|genitive|dative|accusative|instrumental|"
    r"locative|vocative|comparative|superlative|diminutive|augmentative|feminine|masculine|"
    r"neuter|first-person|second-person|third-person|present|past|future|imperative|"
    r"subjunctive|conditional|participle|gerund|verbal noun|alternative (?:form|spelling)|"
    r"obsolete (?:form|spelling)|archaic (?:form|spelling)|misspelling|dated form|short form)\b",
    re.IGNORECASE,
)


def clean_gloss(raw: str) -> str:
    g = raw.strip()
    if not g:
        return ""
    # Drop leading parenthetical qualifiers like "(cooking) " or "(anatomy, colloquial) "
    g = re.sub(r"^(?:\([^)]{1,45}\)\s*)+", "", g).strip()
    # Keep first clause if super verbose
    g = re.sub(r"\s+", " ", g)
    if len(g) > 68:
        cut = g[:68]
        for sep in ("; ", ", ", " ("):
            idx = cut.rfind(sep)
            if idx >= 18:
                cut = cut[:idx]
                break
        g = cut.rstrip(" ,;:(-")
    return g


def extract_gender_hint(lang: str, obj: dict) -> str:
    """Extract clean gender/animacy hint from Kaikki head_templates / tags."""
    all_tags = set()
    for t in obj.get("tags", ()):
        if isinstance(t, str):
            all_tags.add(t.lower())
    for ht in obj.get("head_templates", ()):
        exp = str(ht.get("expansion", "")).lower()
        args = ht.get("args", {})
        g_arg = str(args.get("1", "") or args.get("g", "")).lower()
        if lang == "pl":
            if "m-pr" in g_arg or "masculine personal" in exp:
                return "m.pers."
            if "m-anml" in g_arg or "m-an" in g_arg or "masculine animal" in exp or "masculine animate" in exp:
                return "m.anim."
            if "m-in" in g_arg or "masculine inanimate" in exp:
                return "m.inan."
            if g_arg == "f" or " f " in f" {exp} " or exp.endswith(" f"):
                return "f."
            if g_arg == "n" or " n " in f" {exp} " or exp.endswith(" n"):
                return "n."
        elif lang == "cs":
            if "m-an" in g_arg or "masculine animate" in exp:
                return "m.anim."
            if "m-in" in g_arg or "masculine inanimate" in exp:
                return "m.inan."
            if g_arg == "f" or " f " in f" {exp} " or exp.endswith(" f"):
                return "f."
            if g_arg == "n" or " n " in f" {exp} " or exp.endswith(" n"):
                return "n."
        elif lang == "de":
            if g_arg == "m" or " m " in f" {exp} ":
                return "der · m."
            if g_arg == "f" or " f " in f" {exp} ":
                return "die · f."
            if g_arg == "n" or " n " in f" {exp} ":
                return "das · n."
        elif lang == "es":
            if g_arg in ("m", "m-s") or " m " in f" {exp} ":
                return "el · m."
            if g_arg in ("f", "f-s") or " f " in f" {exp} ":
                return "la · f."
            if g_arg in ("mf", "mfbysense"):
                return "el/la"
        elif lang == "fr":
            if g_arg in ("m", "m-s") or " m " in f" {exp} ":
                return "le · m."
            if g_arg in ("f", "f-s") or " f " in f" {exp} ":
                return "la · f."
            if g_arg in ("mf", "mfbysense"):
                return "le/la"

    if lang == "pl":
        if "masculine" in all_tags and "personal" in all_tags:
            return "m.pers."
        if "masculine" in all_tags and ("animate" in all_tags or "animal" in all_tags):
            return "m.anim."
        if "masculine" in all_tags and "inanimate" in all_tags:
            return "m.inan."
    if lang == "cs":
        if "masculine" in all_tags and "animate" in all_tags:
            return "m.anim."
        if "masculine" in all_tags and "inanimate" in all_tags:
            return "m.inan."
    if "feminine" in all_tags and "masculine" not in all_tags:
        return {"pl": "f.", "cs": "f.", "de": "die · f.", "es": "la · f.", "fr": "la · f."}[lang]
    if "neuter" in all_tags:
        return {"pl": "n.", "cs": "n.", "de": "das · n.", "es": "", "fr": ""}[lang]
    if "masculine" in all_tags and "feminine" not in all_tags:
        return {"pl": "", "cs": "", "de": "der · m.", "es": "el · m.", "fr": "le · m."}[lang]
    return ""


def fetch_freq_map(lang: str, url: str) -> Dict[str, int]:
    FREQ_DIR.mkdir(parents=True, exist_ok=True)
    dest = FREQ_DIR / f"{lang}_50k.txt"
    if not dest.exists():
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            dest.write_bytes(r.read())
    fmap: Dict[str, int] = {}
    for line in dest.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].isdigit():
            w = parts[0].lower()
            cnt = int(parts[1])
            if cnt > fmap.get(w, 0):
                fmap[w] = cnt
    return fmap


FREEDICT_DE_URL = "https://download.freedict.org/dictionaries/deu-eng/1.9-fd1/freedict-deu-eng-1.9-fd1.src.tar.xz"


def process_german_freedict() -> Tuple[str, int, float]:
    """
    Build raw_data/lexicons/de.json by streaming FreeDict deu-eng TEI XML (~300k
    German->English entries with POS & gender) combined with local UniMorph deu.tsv
    and FrequencyWords de_50k.txt.
    """
    t0 = time.time()
    cfg = LANG_CONFIG["de"]
    alpha_re = cfg["alpha_re"]
    fmap = fetch_freq_map("de", cfg["freq"])

    # Map each UniMorph German lemma to max modern frequency across all its inflected forms
    um_forms_freq: Dict[Tuple[str, str], int] = defaultdict(int)
    um_gender: Dict[str, str] = {}
    um_path = RAW_DIR / "unimorph" / "deu.tsv"
    if um_path.exists():
        with open(um_path, encoding="utf-8") as uf:
            for line in uf:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 3:
                    continue
                lem, form, feat = parts[0], parts[1], parts[2]
                p0 = feat.split(";")[0]
                k = "v" if p0 in ("V", "V.PTCP") else "n" if p0 == "N" else "a" if p0 == "ADJ" else ""
                if not k:
                    continue
                norm_l = lem if k == "n" else lem.lower()
                fc = max(fmap.get(norm_l.lower(), 0), fmap.get(form.lower(), 0))
                if fc > um_forms_freq[(norm_l, k)]:
                    um_forms_freq[(norm_l, k)] = fc
                if k == "n" and norm_l not in um_gender:
                    if ";MASC;" in f";{feat};":
                        um_gender[norm_l] = "der · m."
                    elif ";FEM;" in f";{feat};":
                        um_gender[norm_l] = "die · f."
                    elif ";NEUT;" in f";{feat};":
                        um_gender[norm_l] = "das · n."

    LEX_DIR.mkdir(parents=True, exist_ok=True)
    tar_path = LEX_DIR / "freedict-deu-eng.tar.xz"
    if not tar_path.exists() or tar_path.stat().st_size < 1_000_000:
        print("  [de] downloading FreeDict deu-eng...", flush=True)
        subprocess.run(
            ["curl.exe", "-fL", "--retry", "3", "--connect-timeout", "20", "-o", str(tar_path), FREEDICT_DE_URL],
            check=True,
        )

    tei_pos_map = {
        "n": "n",
        "v": "v",
        "adj": "a",
        "pron": "r",
        "art": "d",
    }
    tei_gen_map = {
        "masc": "der · m.",
        "m": "der · m.",
        "fem": "die · f.",
        "f": "die · f.",
        "neut": "das · n.",
        "n": "das · n.",
    }

    # Accumulate scored gloss candidates across all FreeDict entries per (word|kind)
    # key -> [best_gloss_score, gloss, freq_score, gender_hint, sense_count]
    bad_usg = {"coll.", "ugs.", "obs.", "arch.", "hist.", "min.", "techn.", "naut.", "mil.", "sl.", "vulg.", "dial.", "hist.", "law", "biol.", "bot.", "chem."}
    lex_scored: Dict[str, list] = {}
    with tarfile.open(tar_path, "r:xz") as tf:
        f = tf.extractfile("deu-eng/deu-eng.tei")
        assert f is not None
        for event, elem in ET.iterparse(f, events=("end",)):
            tag = elem.tag.rsplit("}", 1)[-1]
            if tag != "entry":
                continue

            orth_el = elem.find(".//{*}form/{*}orth")
            word = (orth_el.text or "").strip() if orth_el is not None else ""
            if not word or len(word) < 2 or len(word) > 36 or not alpha_re.match(word):
                elem.clear()
                continue

            gram = elem.find("{*}gramGrp")
            pos_raw = ""
            gen_raw = ""
            if gram is not None:
                p_el = gram.find("{*}pos")
                g_el = gram.find("{*}gen")
                pos_raw = (p_el.text or "").strip().lower() if p_el is not None else ""
                gen_raw = (g_el.text or "").strip().lower() if g_el is not None else ""

            kind = tei_pos_map.get(pos_raw, "")
            if not kind:
                if word[0].isupper() and gen_raw in tei_gen_map:
                    kind = "n"
                elif word[0].isupper() and (word, "n") in um_forms_freq:
                    kind = "n"
                elif not word[0].isupper() and (word.lower(), "v") in um_forms_freq:
                    kind = "v"
                elif not word[0].isupper() and (word.lower(), "a") in um_forms_freq:
                    kind = "a"
                else:
                    elem.clear()
                    continue

            if kind == "n" and not word[0].isupper():
                elem.clear()
                continue
            if kind != "n":
                if word[0].isupper():
                    elem.clear()
                    continue
                word = word.lower()

            w_low = word.lower()
            best_entry_gloss = ""
            best_entry_score = (-99, 0)
            sense_count = 0
            for sense in elem.findall("{*}sense"):
                usgs = {(u.text or "").strip().lower() for u in sense.findall(".//{*}usg") if u.text}
                has_bad_usg = bool(usgs & bad_usg)
                has_any_usg = bool(usgs)
                quotes: List[str] = []
                for cit in sense.findall("{*}cit"):
                    if cit.attrib.get("type") != "trans":
                        continue
                    q_el = cit.find("{*}quote")
                    if q_el is None or not q_el.text:
                        continue
                    cg = clean_gloss(q_el.text)
                    if cg:
                        sense_count += 1
                        if cg.lower() not in {x.lower() for x in quotes}:
                            quotes.append(cg)
                if not quotes:
                    continue
                # Pick cleanest concise quote in this sense (prefer single words & cognates like Restaurant->restaurant, Telefon->telephone)
                def _q_rank(q: str) -> Tuple[int, int, int, int]:
                    ql = q.lower()
                    is_cognate = 1 if (len(w_low) >= 4 and (ql == w_low or ql.startswith(w_low[:4]) or w_low.startswith(ql[:4]))) else 0
                    single_word = 1 if " " not in ql else 0
                    clean_dom = 2 if not has_any_usg else (0 if has_bad_usg else 1)
                    return (is_cognate, clean_dom, single_word, -len(q))

                quotes.sort(key=_q_rank, reverse=True)
                top_q = quotes[0]
                top_r = _q_rank(top_q)
                entry_score = (top_r[0] * 4 + top_r[1] * 2 + top_r[2], -len(top_q))
                if entry_score > best_entry_score:
                    best_entry_score = entry_score
                    best_entry_gloss = "; ".join(quotes[:2])
                    if len(best_entry_gloss) > 64:
                        best_entry_gloss = top_q
            elem.clear()

            if not best_entry_gloss:
                continue

            gender = tei_gen_map.get(gen_raw, "") or (um_gender.get(word, "") if kind == "n" else "")
            freq_score = max(fmap.get(w_low, 0), um_forms_freq.get((word, kind), 0))
            key = f"{word}|{kind}"
            prev = lex_scored.get(key)
            if prev is None:
                lex_scored[key] = [best_entry_score, best_entry_gloss, freq_score, gender, sense_count]
            else:
                if best_entry_score > prev[0]:
                    prev[0] = best_entry_score
                    prev[1] = best_entry_gloss
                    if gender:
                        prev[3] = gender
                if freq_score > prev[2]:
                    prev[2] = freq_score
                if gender and not prev[3]:
                    prev[3] = gender
                prev[4] += sense_count

    # Also ensure every modern frequent UniMorph German lemma (e.g. programmieren) is included
    lex: Dict[str, list] = {k: [v[1], v[2], v[3], v[4]] for k, v in lex_scored.items()}
    for (um_lem, um_k), fc in um_forms_freq.items():
        if fc > 0 and alpha_re.match(um_lem):
            key = f"{um_lem}|{um_k}"
            if key not in lex:
                lex[key] = ["", fc, um_gender.get(um_lem, "") if um_k == "n" else "", 1]

    out_path = LEX_DIR / "de.json"
    out_path.write_text(json.dumps(lex, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return "de", len(lex), time.time() - t0


def process_french_by_pos() -> Tuple[str, int, float]:
    """
    Download French per-POS Kaikki extracts (noun, verb, adj, pron, det) in parallel
    (~54 MB total vs 130+ MB monolithic dump) and extract clean French base lemmas,
    English glosses, gender, plural, and feminine/masculine inflection hints into
    raw_data/lexicons/fr.json.
    """
    t0 = time.time()
    cfg = LANG_CONFIG["fr"]
    alpha_re = cfg["alpha_re"]
    fmap = fetch_freq_map("fr", cfg["freq"])
    LEX_DIR.mkdir(parents=True, exist_ok=True)

    pos_slugs = [("noun", "n"), ("verb", "v"), ("adj", "a"), ("pron", "r"), ("det", "d")]

    def _dl(slug: str) -> Optional[Path]:
        url = f"https://kaikki.org/dictionary/French/pos-{slug}/kaikki.org-dictionary-French-by-pos-{slug}.jsonl.gz"
        dest = LEX_DIR / f"_fr_{slug}.jsonl.gz"
        if not dest.exists() or dest.stat().st_size < 10_000:
            res = subprocess.run(
                ["curl.exe", "-fsL", "--retry", "3", "--connect-timeout", "20", "-o", str(dest), url],
                capture_output=True,
            )
            if res.returncode != 0:
                dest.unlink(missing_ok=True)
                return None
        return dest

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        dl_paths = {slug: ex.submit(_dl, slug) for slug, _ in pos_slugs}
        paths = {slug: fut.result() for slug, fut in dl_paths.items()}

    # key ("lemma|kind") -> [gloss, freq_score, gender_hint, sense_count, extra_forms_dict]
    lex: Dict[str, list] = {}
    for slug, kind in pos_slugs:
        gz_path = paths.get(slug)
        if not gz_path or not gz_path.exists():
            continue
        try:
            with gzip.open(gz_path, "rb") as gz:
                for raw_line in gz:
                    try:
                        obj = json.loads(raw_line)
                    except Exception:
                        continue
                    word = (obj.get("word") or "").strip()
                    if not word or len(word) < 2 or len(word) > 36 or not alpha_re.match(word):
                        continue
                    if word[0].isupper():
                        continue
                    word = word.lower()

                    senses = obj.get("senses") or []
                    if not senses:
                        continue
                    good_glosses: List[str] = []
                    valid_senses = 0
                    for s in senses:
                        if s.get("form_of") or s.get("alt_of"):
                            continue
                        stags = {t.lower() for t in (s.get("tags") or ()) if isinstance(t, str)}
                        if stags & SKIP_SENSE_TAGS:
                            continue
                        g_list = s.get("glosses") or []
                        if not g_list:
                            continue
                        g0 = str(g_list[0]).strip()
                        if not g0 or FORM_GLOSS_RE.match(g0):
                            continue
                        valid_senses += 1
                        cg = clean_gloss(g0)
                        if cg and cg.lower() not in {x.lower() for x in good_glosses} and len(good_glosses) < 2:
                            good_glosses.append(cg)

                    if valid_senses == 0 or not good_glosses:
                        continue

                    w_low = word.lower()
                    freq_score = fmap.get(w_low, 0)
                    best_form_freq = 0
                    infl: Dict[str, str] = {}
                    for fm in obj.get("forms") or ():
                        f_str = (fm.get("form") or "").strip()
                        if not f_str or " " in f_str:
                            continue
                        fc = fmap.get(f_str.lower(), 0)
                        if fc > best_form_freq:
                            best_form_freq = fc
                        ftags = {t.lower() for t in (fm.get("tags") or ()) if isinstance(t, str)}
                        if kind == "n" and "plural" in ftags and "pl" not in infl:
                            infl["pl"] = f_str
                        elif kind == "a":
                            if "feminine" in ftags and "plural" in ftags and "fp" not in infl:
                                infl["fp"] = f_str
                            elif "feminine" in ftags and "plural" not in ftags and "fs" not in infl:
                                infl["fs"] = f_str
                            elif "masculine" in ftags and "plural" in ftags and "mp" not in infl:
                                infl["mp"] = f_str
                            elif "plural" in ftags and "feminine" not in ftags and "mp" not in infl:
                                infl["mp"] = f_str
                    freq_score = max(freq_score, best_form_freq)

                    gloss = "; ".join(good_glosses)
                    if len(gloss) > 76:
                        gloss = good_glosses[0]

                    gender = extract_gender_hint("fr", obj) if kind == "n" else ""
                    key = f"{word}|{kind}"
                    prev = lex.get(key)
                    if prev is None:
                        rec = [gloss, freq_score, gender, valid_senses]
                        if infl:
                            rec.append(infl)
                        lex[key] = rec
                    else:
                        if freq_score > prev[1]:
                            prev[1] = freq_score
                        if gender and not prev[2]:
                            prev[2] = gender
                        prev[3] += valid_senses
                        if infl:
                            if len(prev) < 5:
                                prev.append(infl)
                            else:
                                for ik, iv in infl.items():
                                    prev[4].setdefault(ik, iv)
        finally:
            gz_path.unlink(missing_ok=True)

    out_path = LEX_DIR / "fr.json"
    out_path.write_text(json.dumps(lex, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return "fr", len(lex), time.time() - t0


def process_language(lang: str) -> Tuple[str, int, float]:
    if lang == "de":
        return process_german_freedict()
    if lang == "fr":
        return process_french_by_pos()
    t0 = time.time()
    cfg = LANG_CONFIG[lang]
    alpha_re = cfg["alpha_re"]
    fmap = fetch_freq_map(lang, cfg["freq"])

    LEX_DIR.mkdir(parents=True, exist_ok=True)
    tmp_gz = LEX_DIR / f"_{lang}.jsonl.gz"
    if not tmp_gz.exists() or tmp_gz.stat().st_size < 1_000_000:
        print(f"  [{lang}] downloading Kaikki Wiktionary extract...", flush=True)
        subprocess.run(
            ["curl.exe", "-fL", "--retry", "3", "--connect-timeout", "20", "-o", str(tmp_gz), cfg["kaikki"]],
            check=True,
        )

    # key ("lemma|kind") -> [gloss, freq_score, gender_hint, sense_count]
    lex: Dict[str, list] = {}
    with gzip.open(tmp_gz, "rb") as gz:
        for raw_line in gz:
            try:
                obj = json.loads(raw_line)
            except Exception:
                continue
            pos = obj.get("pos", "")
            kind = POS_MAP.get(pos)
            if not kind:
                continue
            word = (obj.get("word") or "").strip()
            if not word or len(word) < 2 or len(word) > 36 or not alpha_re.match(word):
                continue
            # Normalize casing: lowercase everything except German nouns
            if lang == "de" and kind == "n":
                if not word[0].isupper():
                    continue
            else:
                # Skip proper nouns / capitalized acronyms when not German noun
                if word[0].isupper():
                    continue
                word = word.lower()

            senses = obj.get("senses") or []
            if not senses:
                continue

            good_glosses: List[str] = []
            valid_senses = 0
            for s in senses:
                if s.get("form_of") or s.get("alt_of"):
                    continue
                stags = {t.lower() for t in (s.get("tags") or ()) if isinstance(t, str)}
                if stags & SKIP_SENSE_TAGS:
                    continue
                g_list = s.get("glosses") or []
                if not g_list:
                    continue
                g0 = str(g_list[0]).strip()
                if not g0 or FORM_GLOSS_RE.match(g0):
                    continue
                valid_senses += 1
                cg = clean_gloss(g0)
                if cg and cg not in good_glosses and len(good_glosses) < 2:
                    good_glosses.append(cg)

            if valid_senses == 0 or not good_glosses:
                continue

            # Compute modern frequency score across lemma + its inflected forms!
            w_low = word.lower()
            freq_score = fmap.get(w_low, 0)
            best_form_freq = 0
            for fm in obj.get("forms") or ():
                f_str = (fm.get("form") or "").strip().lower()
                if f_str and " " not in f_str:
                    fc = fmap.get(f_str, 0)
                    if fc > best_form_freq:
                        best_form_freq = fc
            freq_score = max(freq_score, best_form_freq)

            gloss = "; ".join(good_glosses)
            if len(gloss) > 76:
                gloss = good_glosses[0]

            gender = extract_gender_hint(lang, obj) if kind == "n" else ""
            key = f"{word}|{kind}"
            prev = lex.get(key)
            if prev is None:
                lex[key] = [gloss, freq_score, gender, valid_senses]
            else:
                if freq_score > prev[1]:
                    prev[1] = freq_score
                if gender and not prev[2]:
                    prev[2] = gender
                prev[3] += valid_senses

    tmp_gz.unlink(missing_ok=True)
    out_path = LEX_DIR / f"{lang}.json"
    out_path.write_text(json.dumps(lex, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return lang, len(lex), time.time() - t0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--langs", nargs="*", default=["cs", "pl", "de", "es"])
    args = parser.parse_args()

    t0 = time.time()
    print(f"Downloading & extracting modern lexicons for {', '.join(args.langs)}...", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(args.langs)) as ex:
        futs = {ex.submit(process_language, lang): lang for lang in args.langs}
        for fut in concurrent.futures.as_completed(futs):
            lang, count, dt = fut.result()
            print(f"  [OK] raw_data/lexicons/{lang}.json: {count:,} clean modern lemmas ({dt:.1f}s)", flush=True)
    print(f"Done in {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
