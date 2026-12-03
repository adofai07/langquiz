"""
Download tiny per-POS Kaikki Wiktionary JSONL extracts (adv, prep, conj, particle,
num, intj) for Polish, German, Czech, and Spanish, and save compact modern
invariable/adverb/function-word lexicons to raw_data/lexicons/{lang}_extra.json.

Each output file maps "lemma|kind" -> [gloss, freq_score, sub_tag, sense_count],
where kind is:
  - 'b': adverb (may have comparative/superlative forms!)
  - 'x': preposition, conjunction, particle, numeral, or interjection
"""

from __future__ import annotations

import concurrent.futures
import gzip
import json
import re
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "raw_data"
FREQ_DIR = RAW_DIR / "freq"
LEX_DIR = RAW_DIR / "lexicons"

LANG_NAMES = {
    "pl": "Polish",
    "de": "German",
    "cs": "Czech",
    "es": "Spanish",
    "fr": "French",
}

ALPHA_RE = {
    "pl": re.compile(r"^[A-Za-zĄąĆćĘęŁłŃńÓóŚśŹźŻż]+$"),
    "de": re.compile(r"^[A-Za-zÄäÖöÜüßẞ]+$"),
    "cs": re.compile(r"^[A-Za-zÁáČčĎďÉéĚěÍíŇňÓóŘřŠšŤťÚúŮůÝýŽž]+$"),
    "es": re.compile(r"^[A-Za-zÁáÉéÍíÑñÓóÚúÜü]+$"),
    "fr": re.compile(r"^[A-Za-zÀÂÆÇÉÈÊËÎÏÔŒÙÛÜŸàâæçéèêëîïôœùûüÿ]+$"),
}

# (kaikki_pos_slug, dict_kind, human_subtag)
EXTRA_POS = [
    ("adv", "b", "adv."),
    ("prep", "x", "prep."),
    ("conj", "x", "conj."),
    ("particle", "x", "particle"),
    ("num", "x", "num."),
    ("intj", "x", "interj."),
]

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
    r"^(?:inflection|plural|singular|comparative|superlative|diminutive|alternative (?:form|spelling)|"
    r"obsolete (?:form|spelling)|archaic (?:form|spelling)|misspelling|dated form|short form|"
    r"apocopated form|contraction of|clipping of)\b",
    re.IGNORECASE,
)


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


def load_freq_map(lang: str) -> Dict[str, int]:
    p = FREQ_DIR / f"{lang}_50k.txt"
    fmap: Dict[str, int] = {}
    if not p.exists():
        return fmap
    for line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].isdigit():
            w = parts[0].lower()
            cnt = int(parts[1])
            if cnt > fmap.get(w, 0):
                fmap[w] = cnt
    return fmap


def fetch_pos_file(lang: str, pos_slug: str) -> Path | None:
    lname = LANG_NAMES[lang]
    url = f"https://kaikki.org/dictionary/{lname}/pos-{pos_slug}/kaikki.org-dictionary-{lname}-by-pos-{pos_slug}.jsonl.gz"
    LEX_DIR.mkdir(parents=True, exist_ok=True)
    dest = LEX_DIR / f"_{lang}_{pos_slug}.jsonl.gz"
    res = subprocess.run(
        ["curl.exe", "-fsL", "--retry", "2", "--connect-timeout", "15", "-o", str(dest), url],
        capture_output=True,
    )
    if res.returncode != 0 or not dest.exists() or dest.stat().st_size == 0:
        dest.unlink(missing_ok=True)
        return None
    return dest


def process_lang_extra(lang: str) -> Tuple[str, int, float]:
    t0 = time.time()
    fmap = load_freq_map(lang)
    alpha_re = ALPHA_RE[lang]
    # key ("lemma|kind") -> [gloss, freq_score, subtags_list, sense_count, cmp_pair]
    raw_entries: Dict[str, list] = {}

    for pos_slug, kind, subtag in EXTRA_POS:
        gz_path = fetch_pos_file(lang, pos_slug)
        if gz_path is None:
            continue
        try:
            with gzip.open(gz_path, "rb") as gz:
                for raw_line in gz:
                    try:
                        obj = json.loads(raw_line)
                    except Exception:
                        continue
                    word = (obj.get("word") or "").strip()
                    if not word or len(word) < 1 or len(word) > 36 or not alpha_re.match(word):
                        continue
                    # Keep lowercase (single-char preps/conjs like 'w', 'z', 'i', 'a', 'o', 'u', 'k', 's', 'v', 'y' are vital!)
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

                    # Extract adverb comparative / superlative if listed in Wiktionary forms
                    cmp_f = ""
                    sup_f = ""
                    if kind == "b":
                        for fm in obj.get("forms") or ():
                            ftags = {t.lower() for t in (fm.get("tags") or ()) if isinstance(t, str)}
                            fval = (fm.get("form") or "").strip()
                            if not fval:
                                continue
                            if "comparative" in ftags and not cmp_f:
                                cmp_f = fval
                            elif "superlative" in ftags and not sup_f:
                                sup_f = fval

                    freq_score = fmap.get(word, 0)
                    gloss = "; ".join(good_glosses)
                    if len(gloss) > 72:
                        gloss = good_glosses[0]

                    key = f"{word}|{kind}"
                    prev = raw_entries.get(key)
                    if prev is None:
                        raw_entries[key] = [gloss, freq_score, [subtag], valid_senses, [cmp_f, sup_f]]
                    else:
                        if subtag not in prev[2]:
                            prev[2].append(subtag)
                        # Combine crisp glosses across e.g. particle + conj ("only, just; but")
                        if gloss.lower() not in prev[0].lower() and len(prev[0]) < 48:
                            merged_g = f"{prev[0]}; {good_glosses[0]}"
                            if len(merged_g) <= 72:
                                prev[0] = merged_g
                        if freq_score > prev[1]:
                            prev[1] = freq_score
                        prev[3] += valid_senses
                        if cmp_f and not prev[4][0]:
                            prev[4][0] = cmp_f
                        if sup_f and not prev[4][1]:
                            prev[4][1] = sup_f
        finally:
            gz_path.unlink(missing_ok=True)

    # Compact output: key -> [gloss, freq_score, " / ".join(subtags[:2]), sense_count, cmp_or_empty]
    out: Dict[str, list] = {}
    for key, (gloss, freq_score, subtags, senses, cmp_pair) in raw_entries.items():
        tag_str = " / ".join(subtags[:2])
        rec = [gloss, freq_score, tag_str, senses]
        if cmp_pair[0] or cmp_pair[1]:
            rec.append(cmp_pair)
        out[key] = rec

    out_path = LEX_DIR / f"{lang}_extra.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return lang, len(out), time.time() - t0


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--langs", nargs="*", default=["pl", "de", "cs", "es", "fr"])
    args = parser.parse_args()
    t0 = time.time()
    print(f"Fetching per-POS Kaikki extracts (adv, prep, conj, particle, num, intj) for {', '.join(args.langs)}...", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(args.langs)) as ex:
        futs = {ex.submit(process_lang_extra, lang): lang for lang in args.langs}
        for fut in concurrent.futures.as_completed(futs):
            lang, count, dt = fut.result()
            print(f"  [OK] raw_data/lexicons/{lang}_extra.json: {count:,} entries ({dt:.1f}s)", flush=True)
    print(f"All extra POS lexicons ready in {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
