"""
Extract separate, authentic Croatian (hr) and Bosnian (bs) modern lexicons +
pitch-stripped morphological tables from raw_data/kaikki/sh.jsonl (English Wiktionary
Serbo-Croatian dump) ranked by separate Croatian (hr_50k.txt) and Bosnian (bs_50k.txt)
frequency lists.

Key linguistic filtering:
  - Strictly Gaj's Latin script only (skips Cyrillic-script headwords).
  - Strips Serbo-Croatian pitch-accent diacritics (ȁ -> a, ȕ -> u, ā -> a, etc.)
    while preserving č, ć, đ, š, ž.
  - Excludes strictly Ekavian headwords (e.g. čovek, mleko, dete, vreme, lep) from
    both Croatian and Bosnian (both are Ijekavian standards).
  - Respects regional tags ("Croatia" / "Bosnia" / "Serbia") + language-specific
    50k frequency lists so Croatian-specific vocabulary (vlak, kruh, tisuća, tjedan,
    nogomet, što, tko, sveučilište) ranks cleanly in hr, while Bosnian-specific
    vocabulary (voz, hljeb, hiljada, sedmica, kahva, avlija, čaršija, komšija, šta,
    ko, lahko, mehko, pozorište) ranks cleanly in bs.

Outputs:
  - raw_data/lexicons/hr.json             (nouns, verbs, adj, pron)
  - raw_data/lexicons/hr_extra.json       (adv, prep, conj, particle, num, intj)
  - raw_data/lexicons/bs.json             (nouns, verbs, adj, pron)
  - raw_data/lexicons/bs_extra.json       (adv, prep, conj, particle, num, intj)
  - raw_data/lexicons/bhs_kaikki_infl.json (exact Kaikki noun 14-case & verb/adj forms)
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "raw_data"
SH_PATH = RAW_DIR / "kaikki" / "sh.jsonl"
LEX_DIR = RAW_DIR / "lexicons"
LEX_DIR.mkdir(parents=True, exist_ok=True)

BHS_ALPHA_RE = re.compile(r"^[A-Za-zČčĆćĐđŠšŽž]+$")

POS_MAIN = {
    "noun": "n",
    "verb": "v",
    "adj": "a",
    "pron": "r",
    "det": "r",
}
POS_EXTRA = {
    "adv": ("b", "adv."),
    "prep": ("x", "prep."),
    "conj": ("x", "conj."),
    "particle": ("x", "particle"),
    "num": ("x", "num."),
    "intj": ("x", "interj."),
}

SKIP_TAGS = {
    "form-of", "alt-of", "obsolete", "archaic", "misspelling", "abbreviation",
    "initialism", "acronym", "rare", "letter", "slang",
}

FORM_GLOSS_RE = re.compile(
    r"^(?:inflection|plural|singular|nominative|genitive|dative|accusative|vocative|locative|instrumental|"
    r"first-person|second-person|third-person|present|past|future|aorist|imperfect|imperative|participle|"
    r"comparative|superlative|alternative (?:form|spelling)|obsolete (?:form|spelling)|"
    r"archaic (?:form|spelling)|misspelling|ekavian form|ikavian form|dated form|short form|clipping of)\b",
    re.I,
)


def strip_pitch(s: str) -> str:
    """Strip Serbo-Croatian pitch-accent diacritics while strictly preserving č, ć, đ, š, ž."""
    out: List[str] = []
    for ch in s:
        if ch in "čćđšžČĆĐŠŽ":
            out.append(ch)
        else:
            nfd = unicodedata.normalize("NFD", ch)
            out.append("".join(c for c in nfd if unicodedata.category(c) != "Mn"))
    return "".join(out)


def clean_gloss(raw: str) -> str:
    g = raw.strip()
    if not g:
        return ""
    g = re.sub(r"^(?:\([^)]{1,45}\)\s*)+", "", g).strip()
    g = re.sub(r"\s*\([^)]{16,}\)", "", g).strip()
    g = re.sub(r"\s+", " ", g).strip(" ;,:-")
    if len(g) > 68:
        cut = g[:68]
        for sep in ("; ", ", ", " ("):
            idx = cut.rfind(sep)
            if idx >= 18:
                cut = cut[:idx]
                break
        g = cut.rstrip(" ;,:-(")
    return g


def load_freq(path: Path) -> Dict[str, int]:
    out: Dict[str, int] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        p = line.split()
        if len(p) >= 2 and p[1].isdigit():
            w = p[0].lower()
            out[w] = max(out.get(w, 0), int(p[1]))
    return out


CASE_SLOTS = ["nominative", "genitive", "dative", "accusative", "vocative", "locative", "instrumental"]


def extract_noun_table(forms: list) -> Optional[dict]:
    """Extract 7-case sg & pl declension arrays from Kaikki Serbo-Croatian forms list."""
    sg = [""] * 7
    pl = [""] * 7
    found = 0
    for fm in forms:
        ftags = {t.lower() for t in (fm.get("tags") or ()) if isinstance(t, str)}
        if "cyrillic" in ftags or "table-tags" in ftags or "inflection-template" in ftags or "ekavian" in ftags:
            continue
        val = strip_pitch((fm.get("form") or "").strip())
        if not val or " " in val or not BHS_ALPHA_RE.match(val):
            continue
        is_sg = "singular" in ftags
        is_pl = "plural" in ftags
        if not (is_sg or is_pl):
            continue
        for ci, cname in enumerate(CASE_SLOTS):
            if cname in ftags:
                arr = sg if is_sg else pl
                if not arr[ci]:
                    arr[ci] = val.lower()
                    found += 1
                break
    if found >= 5:
        return {"s": sg, "p": pl}
    return None


def extract_adj_meta(forms: list) -> dict:
    meta: Dict[str, str] = {}
    for fm in forms:
        ftags = {t.lower() for t in (fm.get("tags") or ()) if isinstance(t, str)}
        if "cyrillic" in ftags or "ekavian" in ftags:
            continue
        val = strip_pitch((fm.get("form") or "").strip()).lower()
        if not val or " " in val or not BHS_ALPHA_RE.match(val):
            continue
        if "definite" in ftags and "def" not in meta and len(ftags) <= 2:
            meta["def"] = val
        elif "comparative" in ftags and "cmp" not in meta:
            meta["cmp"] = val
        elif "superlative" in ftags and "sup" not in meta:
            meta["sup"] = val
    return meta


def main() -> None:
    t0 = time.time()
    hr_freq = load_freq(RAW_DIR / "freq" / "hr_50k.txt")
    bs_freq = load_freq(RAW_DIR / "freq" / "bs_50k.txt")

    # Separate buckets for hr and bs
    hr_main: Dict[str, list] = {}
    bs_main: Dict[str, list] = {}
    hr_extra: Dict[str, list] = {}
    bs_extra: Dict[str, list] = {}
    kaikki_infl: Dict[str, dict] = {}
    # Store all direct glosses (including Ekavian headwords) so Ijekavian alt-of / aspect-pair entries can inherit them
    all_direct_gloss: Dict[str, str] = {}
    deferred_links: List[Tuple[str, str, str, str, bool, bool, int, int, bool, bool, list]] = []

    lines_read = 0
    with open(SH_PATH, encoding="utf-8") as f:
        for raw_line in f:
            lines_read += 1
            try:
                obj = json.loads(raw_line)
            except Exception:
                continue

            word_raw = (obj.get("word") or "").strip()
            if not word_raw or len(word_raw) > 36:
                continue
            word = strip_pitch(word_raw)
            if not BHS_ALPHA_RE.match(word) or word[0].isupper():
                continue
            word = word.lower()

            pos = obj.get("pos", "")
            is_main = pos in POS_MAIN
            is_extra = pos in POS_EXTRA
            if not (is_main or is_extra):
                continue

            if is_main and len(word) < 2:
                continue

            senses = obj.get("senses") or []
            if not senses:
                continue

            forms = obj.get("forms") or []

            # Inspect canonical form tags for gender, animacy, aspect, Ekavian/Ijekavian
            canon_tags: Set[str] = set()
            for fm in forms[:6]:
                ft = {t.lower() for t in (fm.get("tags") or ()) if isinstance(t, str)}
                if "canonical" in ft:
                    canon_tags |= ft

            # Collect glosses & regional tags across non-inflection senses,
            # plus aspect-pair (imperfective/perfective/iterative) & alternative-form links for Pass 2 inheritance
            good_glosses: List[str] = []
            valid_senses = 0
            all_sense_tags: Set[str] = set()
            ekavian_only = True
            has_any_non_form_sense = False
            link_target = ""
            link_tags: Set[str] = set()

            for s in senses:
                stags = {t.lower() for t in (s.get("tags") or ()) if isinstance(t, str)}
                if s.get("form_of") or s.get("alt_of"):
                    if not link_target and is_main and not (stags & {"ekavian", "ikavian", "misspelling", "abbreviation", "initialism", "acronym"}):
                        # Accept aspect-pair verb links (davati -> dati, primati -> primiti, ulaziti -> ući)
                        # and clean alternative lemma spellings (podignuti -> podići, kćer -> kći)
                        f_of = s.get("form_of") or []
                        a_of = s.get("alt_of") or []
                        if f_of and pos == "verb" and (stags & {"imperfective", "perfective", "iterative", "frequentative", "biaspectual"}):
                            tw = strip_pitch(str(f_of[0].get("word", "")).strip()).lower()
                            if tw and tw != word and BHS_ALPHA_RE.match(tw):
                                link_target = tw
                                link_tags |= stags
                        elif a_of and not (stags & {"obsolete", "archaic", "dated"}):
                            tw = strip_pitch(str(a_of[0].get("word", "")).strip()).lower()
                            if tw and tw != word and BHS_ALPHA_RE.match(tw):
                                link_target = tw
                                link_tags |= stags
                    continue
                if stags & SKIP_TAGS:
                    continue
                g_list = s.get("glosses") or []
                if not g_list:
                    continue
                g0 = str(g_list[0]).strip()
                if not g0 or FORM_GLOSS_RE.match(g0):
                    continue
                has_any_non_form_sense = True
                all_sense_tags |= stags
                if "ekavian" not in stags:
                    ekavian_only = False
                elif "ijekavian" in stags:
                    ekavian_only = False
                valid_senses += 1
                cg = clean_gloss(g0)
                if cg and cg.lower() not in {x.lower() for x in good_glosses} and len(good_glosses) < 2:
                    good_glosses.append(cg)

            if not has_any_non_form_sense or not good_glosses:
                if link_target and is_main and not ("ekavian" in canon_tags and "ijekavian" not in link_tags):
                    kind = POS_MAIN[pos]
                    # Skip conjugated inflections mistakenly tagged as verb; only allow real infinitives for verbs
                    if kind == "v" and not word.endswith(("ti", "ći")):
                        continue
                    tag = ""
                    if kind == "n":
                        if "masculine" in canon_tags or "masculine" in link_tags:
                            tag = "m.anim." if ("animate" in canon_tags or "animate" in link_tags) else "m.inan."
                        elif "feminine" in canon_tags or "feminine" in link_tags:
                            tag = "f."
                        elif "neuter" in canon_tags or "neuter" in link_tags:
                            tag = "n."
                    elif kind == "v":
                        is_impf = "imperfective" in canon_tags or "imperfective" in link_tags
                        is_perf = "perfective" in canon_tags or "perfective" in link_tags
                        if is_impf and is_perf:
                            tag = "impf./perf."
                        elif is_perf:
                            tag = "perf."
                        elif is_impf:
                            tag = "impf."
                    f_hr = hr_freq.get(word, 0)
                    f_bs = bs_freq.get(word, 0)
                    has_hr_tag = "croatia" in link_tags or "croatian" in link_tags
                    has_bs_tag = "bosnia" in link_tags or "bosnian" in link_tags
                    has_sr_tag = "serbia" in link_tags or "serbian" in link_tags
                    has_any_region = has_hr_tag or has_bs_tag or has_sr_tag
                    allow_hr = (not has_any_region) or has_hr_tag or (f_hr >= 80)
                    allow_bs = (not has_any_region) or has_bs_tag or (f_bs >= 80)
                    if has_sr_tag and not has_hr_tag and not has_bs_tag:
                        allow_hr = f_hr >= 400
                        allow_bs = f_bs >= 300
                    deferred_links.append((word, kind, link_target, tag, allow_hr, allow_bs, f_hr, f_bs, has_hr_tag, has_bs_tag, forms))
                continue

            # Record direct gloss (even for Ekavian lemmas) so Ijekavian alt-of entries can inherit it in Pass 2
            if is_main:
                dk = f"{word}|{POS_MAIN[pos]}"
                if dk not in all_direct_gloss:
                    all_direct_gloss[dk] = "; ".join(good_glosses)[:72]

            # Exclude purely Ekavian words (e.g. čovek, mleko, dete, vreme, lep) from both hr & bs!
            if (ekavian_only or "ekavian" in canon_tags) and "ijekavian" not in all_sense_tags:
                # Allow if genuinely frequent in BOTH modern Croatian/Bosnian (e.g. accidental tag)
                if hr_freq.get(word, 0) < 5000 and bs_freq.get(word, 0) < 5000:
                    continue

            # Regional eligibility: Croatia vs Bosnia vs Serbia-only
            has_hr_tag = "croatia" in all_sense_tags or "croatian" in all_sense_tags
            has_bs_tag = "bosnia" in all_sense_tags or "bosnian" in all_sense_tags
            has_sr_tag = "serbia" in all_sense_tags or "serbian" in all_sense_tags
            has_any_region = has_hr_tag or has_bs_tag or has_sr_tag

            f_hr = hr_freq.get(word, 0)
            f_bs = bs_freq.get(word, 0)

            # Skip Serbia-only words (not tagged Croatia/Bosnia and not common in hr/bs freq)
            allow_hr = (not has_any_region) or has_hr_tag or (f_hr >= 80)
            allow_bs = (not has_any_region) or has_bs_tag or (f_bs >= 80)
            # If tagged ONLY Serbia (no Bosnia, no Croatia), require stronger attestation
            if has_sr_tag and not has_hr_tag and not has_bs_tag:
                allow_hr = f_hr >= 400
                allow_bs = f_bs >= 300

            gloss = "; ".join(good_glosses)
            if len(gloss) > 72:
                gloss = good_glosses[0]

            if is_main:
                kind = POS_MAIN[pos]
                tag = ""
                if kind == "n":
                    if "masculine" in canon_tags or "masculine" in all_sense_tags:
                        if "animate" in canon_tags or "animate" in all_sense_tags:
                            tag = "m.anim."
                        else:
                            tag = "m.inan."
                    elif "feminine" in canon_tags or "feminine" in all_sense_tags:
                        tag = "f."
                    elif "neuter" in canon_tags or "neuter" in all_sense_tags:
                        tag = "n."
                elif kind == "v":
                    is_impf = "imperfective" in canon_tags or "imperfective" in all_sense_tags
                    is_perf = "perfective" in canon_tags or "perfective" in all_sense_tags
                    if is_impf and is_perf:
                        tag = "impf./perf."
                    elif is_perf:
                        tag = "perf."
                    elif is_impf:
                        tag = "impf."

                key = f"{word}|{kind}"

                # Store pitch-stripped inflection tables once for dictionary builder
                if key not in kaikki_infl:
                    if kind == "n":
                        ntbl = extract_noun_table(forms)
                        if ntbl:
                            kaikki_infl[key] = ntbl
                    elif kind == "a":
                        ameta = extract_adj_meta(forms)
                        if ameta:
                            kaikki_infl[key] = ameta

                # Score bump for explicitly tagged regional vocabulary so e.g.
                # kahva/avlija/čaršija/hljeb/voz/hiljada rank nicely in bs, and
                # kruh/vlak/tisuća/tjedan/nogomet/sveučilište rank nicely in hr.
                def _store_main(target: Dict[str, list], f_score: int, is_regional_match: bool) -> None:
                    score = f_score + (250 if is_regional_match else 0)
                    prev = target.get(key)
                    if prev is None:
                        target[key] = [gloss, score, tag, valid_senses]
                    else:
                        # Prefer higher-sense-count / core non-regional entry (e.g. pas "dog" over regional "belt")
                        if valid_senses > prev[3] or (not prev[2] and tag):
                            if valid_senses > prev[3]:
                                prev[0] = gloss
                            if tag and (not prev[2] or valid_senses > prev[3]):
                                prev[2] = tag
                        prev[1] = max(prev[1], score)
                        prev[3] += valid_senses

                if allow_hr:
                    _store_main(hr_main, f_hr, has_hr_tag)
                if allow_bs:
                    _store_main(bs_main, f_bs, has_bs_tag)
            else:
                kind, subtag = POS_EXTRA[pos]
                cmp_pair = ["", ""]
                if kind == "b":
                    am = extract_adj_meta(forms)
                    if am.get("cmp") or am.get("sup"):
                        cmp_pair = [am.get("cmp", ""), am.get("sup", "")]
                key = f"{word}|{kind}"

                def _store_extra(target: Dict[str, list], f_score: int, is_regional_match: bool) -> None:
                    score = f_score + (200 if is_regional_match else 0)
                    prev = target.get(key)
                    if prev is None:
                        rec = [gloss, score, subtag, valid_senses]
                        if cmp_pair[0] or cmp_pair[1]:
                            rec.append(cmp_pair)
                        target[key] = rec
                    else:
                        if subtag not in prev[2]:
                            prev[2] = f"{prev[2]} / {subtag}"
                        if gloss.lower() not in prev[0].lower() and len(prev[0]) < 45:
                            mg = f"{prev[0]}; {good_glosses[0]}"
                            if len(mg) <= 72:
                                prev[0] = mg
                        prev[1] = max(prev[1], score)
                        prev[3] += valid_senses
                        if (cmp_pair[0] or cmp_pair[1]) and len(prev) < 5:
                            prev.append(cmp_pair)

                if allow_hr:
                    _store_extra(hr_extra, f_hr, has_hr_tag)
                if allow_bs:
                    _store_extra(bs_extra, f_bs, has_bs_tag)

    # Pass 2: Resolve aspect-pair & alt-of gloss inheritance (e.g. davati -> dati, primati -> primiti, ulaziti -> ući, podignuti -> podići, kćer -> kći)
    inherited_hr = 0
    inherited_bs = 0
    for _hop in range(2):
        for word, kind, target_w, tag, allow_hr, allow_bs, f_hr, f_bs, has_hr_tag, has_bs_tag, forms in deferred_links:
            key = f"{word}|{kind}"
            t_key = f"{target_w}|{kind}"
            t_gloss = (
                (hr_main.get(t_key) or [None])[0]
                or (bs_main.get(t_key) or [None])[0]
                or all_direct_gloss.get(t_key)
                or ""
            )
            if not t_gloss:
                continue
            # Also inherit gender/aspect tag if missing on alt-of noun
            if not tag and kind == "n":
                tag = (hr_main.get(t_key) or bs_main.get(t_key) or ["", 0, "", 0])[2]
            if key not in kaikki_infl:
                if kind == "n":
                    ntbl = extract_noun_table(forms)
                    if ntbl:
                        kaikki_infl[key] = ntbl
                elif kind == "a":
                    ameta = extract_adj_meta(forms)
                    if ameta:
                        kaikki_infl[key] = ameta
            if allow_hr and key not in hr_main:
                hr_main[key] = [t_gloss, f_hr + (250 if has_hr_tag else 0), tag, 2]
                inherited_hr += 1
            if allow_bs and key not in bs_main:
                bs_main[key] = [t_gloss, f_bs + (250 if has_bs_tag else 0), tag, 2]
                inherited_bs += 1
            if key not in all_direct_gloss:
                all_direct_gloss[key] = t_gloss

    # Curated gloss fixes for homonyms & literary/biblical lemmas where Wiktionary omits or buries the core meaning
    curated_overrides: Dict[str, Tuple[str, str]] = {
        "bojati|v": ("to fear, be afraid of; to color, dye", "impf."),
        "veljeti|v": ("to say, tell (literary)", "impf."),
        "nastavati|v": ("to dwell, reside, inhabit", "impf."),
        "bivati|v": ("to be, happen, become", "impf."),
        "pogubiti|v": ("to execute, put to death; to destroy", "perf."),
        "uslišiti|v": ("to hear, heed, grant (a prayer)", "perf."),
        "carovati|v": ("to reign, rule as emperor/king", "impf."),
        "zakraljiti|v": ("to become king, ascend the throne", "perf."),
        "sazidati|v": ("to build, construct", "perf."),
        "podati|v": ("to give, hand over, yield", "perf."),
        "prijeći|v": ("to cross, pass over", "perf."),
        "namjestiti|v": ("to set, place, arrange", "perf."),
        "kliknuti|v": ("to cry out, exclaim; to click", "perf."),
        "gospod|n": ("Lord", "m.anim."),
        "gospodnji|a": ("the Lord's, of the Lord", ""),
        "pravica|n": ("justice, righteousness, fairness", "f."),
        "nepokoran|a": ("disobedient, rebellious, unruly", ""),
        "post|n": ("fast, fasting; post", "m.inan."),
        "zapovijest|n": ("commandment, order", "f."),
        "nemoj|v": ("don't, do not (prohibitive)", ""),
        "prinijeti|v": ("to bring, offer, present", "perf."),
        "prinositi|v": ("to bring, offer, present", "impf."),
        "prostirati|v": ("to spread, stretch out", "impf."),
        "prebivati|v": ("to dwell, abide, reside", "impf."),
        "počivati|v": ("to rest, repose", "impf."),
        "opravljati|v": ("to repair, mend; to perform, carry out", "impf."),
        "zgriješiti|v": ("to sin, transgress", "perf."),
        "uzdati|v": ("to trust, rely, hope (in)", "impf."),
        "zaprijetiti|v": ("to threaten; to rebuke, warn", "perf."),
        "dotaknuti|v": ("to touch", "perf."),
        "otkupiti|v": ("to redeem, ransom, buy back", "perf."),
        "problijediti|v": ("to turn pale, blanch", "perf."),
        "pohititi|v": ("to hurry, hasten", "perf."),
        "umaljivati|v": ("to decrease, diminish", "impf."),
        "uliti|v": ("to pour in, infuse, lavish", "perf."),
        "valjati|v": ("to be worth, be good; to roll", "impf."),
        "razumijevanje|n": ("understanding, comprehension", "n."),
        "primanje|n": ("receiving, acceptance, reception", "n."),
        "uredba|n": ("statute, decree, regulation", "f."),
        "carovanje|n": ("reign, rule", "n."),
        "sveštenički|a": ("priestly, of a priest", ""),
        "kanonik|n": ("canon (clergy)", "m.anim."),
        "kumordinar|n": ("steward, majordomo", "m.anim."),
        "šekel|n": ("shekel", "m.inan."),
        "jahvin|a": ("the LORD's, of the LORD", ""),
        "mojsije|n": ("Moses", "m.anim."),
        "izrailj|n": ("Israel", "m.inan."),
        "jahve|n": ("the LORD (Yahweh)", "m.anim."),
        "sluga|n": ("servant", "m.anim."),
        "zapovjed|n": ("command, order", "f."),
        "paljenica|n": ("burnt offering, holocaust", "f."),
        "pašnjak|n": ("pasture, grazing land", "m.inan."),
        "prinos|n": ("offering, contribution", "m.inan."),
        "našljedstvo|n": ("inheritance, heritage", "n."),
        "levit|n": ("Levite", "m.anim."),
        "kuga|n": ("plague, pestilence", "f."),
        "potresti|v": ("to shake, convulse, move deeply", "perf."),
        "izvesti|v": ("to lead out, bring out; to perform, carry out", "perf."),
        "ustaviti|v": ("to stop, halt, restrain", "perf."),
        "zatrubiti|v": ("to blow a trumpet, sound the horn", "perf."),
        "obložiti|v": ("to overlay, line, coat, cover", "perf."),
        "opustjeti|v": ("to become desolate, lie waste", "perf."),
        "otstupiti|v": ("to depart, withdraw, step back", "perf."),
        "ozvati|v": ("to answer, respond", "perf."),
        "zagrmiti|v": ("to thunder, boom", "perf."),
        "zagrmjeti|v": ("to thunder, boom", "perf."),
        "osijecati|v": ("to cut off, chop off", "impf."),
        "zanositi|v": ("to carry away, enchant, sway", "impf."),
        "oduševljavati|v": ("to inspire, thrill, delight", "impf."),
        "dažditi|v": ("to rain, pour down rain", "impf."),
        "klonuti|v": ("to lose heart, droop, falter, sink", "perf."),
        "ogorčivati|v": ("to embitter, provoke, exasperate", "impf."),
        "ogorčavati|v": ("to embitter, provoke, exasperate", "impf."),
        "ljubiti|v": ("to love; to kiss", "impf."),
        "presti|v": ("to spin (yarn/thread); to purr", "impf."),
        "spasenije|n": ("salvation, deliverance", "n."),
        "drktanje|n": ("trembling, shivering", "n."),
        "blagodat|n": ("grace, blessing, favor", "f."),
        "kraljevanje|n": ("reign, kingship, rule", "n."),
        "sjenica|n": ("arbor, booth, tabernacle; tit (bird)", "f."),
        "gospodin|n": ("Lord; gentleman, sir, Mr.", "m.anim."),
        "klijet|n": ("chamber, inner room, cellar", "f."),
        "sit|a": ("full, satiated, satisfied", ""),
        "čudo|n": ("miracle, wonder, marvel", "n."),
        "mrtav|a": ("dead", ""),
        "lijep|a": ("beautiful, pretty, fine", ""),
        "čudan|a": ("strange, odd, wondrous", ""),
        "glavat|a": ("big-headed, prominent", ""),
        # Round 3 curated BHS verbs & homonym gloss fixes
        "navesti|v": ("to lead, guide, induce; to cite, state", "perf."),
        "odvratiti|v": ("to reply, answer; to avert, dissuade", "perf."),
        "tlačiti|v": ("to oppress, crush, press", "impf."),
        "navješćivati|v": ("to proclaim, announce, preach", "impf."),
        "izliječiti|v": ("to heal, cure", "perf."),
        "izliti|v": ("to pour out, shed", "perf."),
        "zagledati|v": ("to gaze at, look into", "perf."),
        "ćutjeti|v": ("to feel, sense; to keep silent", "impf."),
        "umnožiti|v": ("to multiply, increase", "perf."),
        "umnožavati|v": ("to multiply, increase", "impf."),
        "zapjevati|v": ("to begin to sing, break into song", "perf."),
        "svaliti|v": ("to roll down, tumble, cast upon", "perf."),
        "proždirati|v": ("to devour, gulp down", "impf."),
        "snositi|v": ("to bear, endure; to bring down", "impf."),
        "usnuti|v": ("to fall asleep", "perf."),
        "napojiti|v": ("to give to drink, water", "perf."),
        "uzlaziti|v": ("to ascend, go up", "impf."),
        "okaljati|v": ("to defile, stain, soil", "perf."),
        "uslišati|v": ("to hear, heed, grant (a prayer)", "perf."),
        "prorokovati|v": ("to prophesy", "impf."),
        "priskočiti|v": ("to jump to help, rush up", "perf."),
        "dosjetiti|v": ("to recall, think of, figure out", "perf."),
        "okrijepiti|v": ("to refresh, strengthen, restore", "perf."),
        "pogaziti|v": ("to trample, tread down, violate", "perf."),
        "skriviti|v": ("to be guilty of, commit a fault", "perf."),
        "viriti|v": ("to peek, peer, stick out", "impf."),
        "protumačiti|v": ("to interpret, explain", "perf."),
        "okupati|v": ("to bathe, wash", "perf."),
        "iznemoći|v": ("to grow faint, become exhausted", "perf."),
        "uskrisiti|v": ("to resurrect, raise from the dead", "perf."),
        "zaokupiti|v": ("to occupy, seize, engross", "perf."),
        "zazivati|v": ("to call upon, invoke", "impf."),
        "izvršivati|v": ("to carry out, execute, fulfill", "impf."),
        "slaziti|v": ("to descend, come down", "impf."),
        "ružiti|v": ("to revile, reproach, scold", "impf."),
        "prositi|v": ("to beg, ask for alms; to propose", "impf."),
        "zatrti|v": ("to wipe out, destroy, exterminate", "perf."),
        "oskvrniti|v": ("to defile, profane, desecrate", "perf."),
        "raskopati|v": ("to dig up, tear down, demolish", "perf."),
        "izbrojiti|v": ("to count, number", "perf."),
        "zarobiti|v": ("to capture, take captive, enslave", "perf."),
        "opraviti|v": ("to repair, fix; to send, outfit", "perf."),
        "ušutiti|v": ("to fall silent, hush", "perf."),
        "ušutjeti|v": ("to fall silent, hush", "perf."),
        "zapovijediti|v": ("to command, order", "perf."),
        "gnjeviti|v": ("to anger, provoke to wrath", "impf."),
        "popadati|v": ("to fall down (one after another)", "perf."),
        "stražiti|v": ("to keep watch, stand guard", "impf."),
        "začuti|v": ("to hear, catch sound of", "perf."),
        "faliti|v": ("to be missing, lack; to praise", "impf."),
        "kapnuti|v": ("to drip, drop", "perf."),
        "zamuknuti|v": ("to fall silent, hush", "perf."),
        "poskakati|v": ("to leap, jump in", "perf."),
        "nataći|v": ("to put on, impale, slip onto", "perf."),
        "vucariti|v": ("to drag around, wander", "impf."),
        "tetošiti|v": ("to pamper, coddle", "impf."),
        "mio|a": ("dear, beloved, sweet, pleasing", ""),
        "nevaljao|a": ("wicked, bad, worthless", ""),
        "plemenit|a": ("noble, generous", ""),
        "sijed|a": ("gray-haired, hoary", ""),
        "nečist|a": ("unclean, impure", ""),
        "kamila|n": ("camel", "f."),
        "naočare|n": ("eyeglasses, spectacles", "f."),
        "naočale|n": ("eyeglasses, spectacles", "f."),
        "magare|n": ("donkey, ass", "n."),
        # Round 4 curated BHS verbs, nouns & homonym fixes
        "spavati|v": ("to sleep", "impf."),
        "imati|v": ("to have, possess, own", "impf."),
        "spor|a": ("slow, sluggish", ""),
        "spor|n": ("dispute, conflict, quarrel", "m.inan."),
        "sikal|n": ("shekel", "m.inan."),
        "val|n": ("wave", "m.inan."),
        "guska|n": ("goose", "f."),
        "praštanje|n": ("forgiveness, pardon", "n."),
        "krotost|n": ("meekness, gentleness, humility", "f."),
        "navući|v": ("to pull on, draw over; to bring upon", "perf."),
        "sjajiti|v": ("to shine, gleam, glow", "impf."),
        "zaigrati|v": ("to begin to play/dance, leap", "perf."),
        "ogriješiti|v": ("to sin, transgress", "perf."),
        "uspraviti|v": ("to straighten up, stand upright", "perf."),
        "navijestiti|v": ("to announce, proclaim, foretell", "perf."),
        "stolovati|v": ("to hold court, reside as ruler", "impf."),
        "zaskočiti|v": ("to ambush, jump upon, catch off guard", "perf."),
        "naučavati|v": ("to teach, preach, instruct", "impf."),
        "oglasiti|v": ("to announce, sound forth, declare", "perf."),
        "ukrijepiti|v": ("to strengthen, fortify, refresh", "perf."),
        "pokarati|v": ("to rebuke, reprimand, chasten", "perf."),
        "raspaliti|v": ("to kindle, inflame, blaze up", "perf."),
        "huliti|v": ("to blaspheme, revile, malign", "impf."),
        "zavoditi|v": ("to lead astray, seduce, deceive", "impf."),
        "nabosti|v": ("to impale, pierce, skewer", "perf."),
        "uvrtjeti|v": ("to screw in, get into one's head", "perf."),
        "pomrijeti|v": ("to die off, perish", "perf."),
        "doletjeti|v": ("to fly up, arrive flying", "perf."),
        "izgorjeti|v": ("to burn down, burn up", "perf."),
        # Round 5 curated BHS fixes
        "paperje|n": ("down, eiderdown, soft feathers", "n."),
        "poganin|n": ("pagan, heathen, gentile", "m.anim."),
        "vaskrsenije|n": ("resurrection", "n."),
        "sjahati|v": ("to dismount (a horse)", "perf."),
        "sricati|v": ("to spell out, read haltingly", "impf."),
        "žudjeti|v": ("to long for, yearn, crave", "impf."),
        "uzdahnuti|v": ("to sigh, heave a sigh", "perf."),
        "jak|a": ("strong, powerful, mighty", ""),
        "stražariti|v": ("to stand guard, keep watch", "impf."),
        "zaljubljen|a": ("in love, enamored", ""),
        "primetnuti|v": ("to remark, add (a comment)", "perf."),
        "poletjeti|v": ("to fly off, dart off; to take off", "perf."),
    }
    for ck, (cg, ctag) in curated_overrides.items():
        w = ck.split("|", 1)[0]
        for target_dict, freq_dict in ((hr_main, hr_freq), (bs_main, bs_freq)):
            if ck in target_dict:
                target_dict[ck][0] = cg
                if ctag and not target_dict[ck][2]:
                    target_dict[ck][2] = ctag
            else:
                target_dict[ck] = [cg, max(freq_dict.get(w, 0), 500), ctag, 3]

    print(f"  [Pass 2] Inherited {inherited_hr:,} hr & {inherited_bs:,} bs aspect-pair/alt-of glosses", flush=True)

    for fname, data in [
        ("hr.json", hr_main),
        ("hr_extra.json", hr_extra),
        ("bs.json", bs_main),
        ("bs_extra.json", bs_extra),
        ("bhs_kaikki_infl.json", kaikki_infl),
    ]:
        out_p = LEX_DIR / fname
        out_p.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"  [OK] raw_data/lexicons/{fname:22s}: {len(data):6,d} entries ({out_p.stat().st_size/1e6:.2f} MB)", flush=True)

    print(f"Parsed {lines_read:,} Kaikki sh.jsonl entries in {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
