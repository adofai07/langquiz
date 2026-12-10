"""
Targeted, idempotent repair for verified book translation issues across VERBA:
  1. Re-translates MarianMT beam-search repetition loops in fr/hr/bs books on GPU
     with no_repeat_ngram_size=3 + repetition_penalty=1.35 (updating both
     raw_data/translations_*.json caches and public/data/*/chunks/*.json).
  2. Repairs verified localized off-by-1 shift windows and truncated dialogue lines
     in de/pl/cs/es books (de-doyle-scarlet, de-verne-80days, pl-carroll-alice,
     pl-doyle-scarlet, pl-dumas-musketeers, pl-verne-20k, cs-doyle-baskerville,
     cs-kipling-jungle, es-cervantes-quijote, es-verne-20k, es-verne-80days).
  3. Cleans the remaining nested-paren gloss on French 'plier'.
"""

from __future__ import annotations

import glob
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

sys.modules["torchao"] = None

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "public" / "data"
RAW_DIR = ROOT / "raw_data"

REP_LOOP_RE = re.compile(r"(.{2,30}?)\1{3,}", re.I)
BENIGN_PUNCT_RE = re.compile(r"(?:\.\.\.\.|----|____|\*\*\*\*)")


def is_mt_repetition_loop(orig: str, trans: str) -> bool:
    if not trans or BENIGN_PUNCT_RE.search(trans):
        return False
    m = REP_LOOP_RE.search(trans)
    if not m:
        return False
    unit = m.group(1).strip().lower()
    # Allow genuine short laughter ("ha, ha, ha, ha" / "hahahaha") when original also laughs and length is proportional
    if unit in ("ha", "ha,", "ha ", "ha, ", "he", "ho") and len(trans) <= len(orig) * 2.2:
        return False
    return True


def _load_chunk(cid: str, bid: str) -> Tuple[Path, List[dict]]:
    cdir = DATA_DIR / cid
    m = json.loads((cdir / "manifest.json").read_text(encoding="utf-8"))
    b = next(x for x in m["books"] if x["id"] == bid)
    cp = cdir / b["chunkFile"]
    return cp, json.loads(cp.read_text(encoding="utf-8"))


def _save_chunk(cp: Path, entries: List[dict]) -> None:
    cp.write_text(json.dumps(entries, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def fix_localized_book_alignments() -> None:
    """Fix exact verified localized shift windows & truncated lines in de/pl/cs/es books."""
    fixed_count = 0

    # A. Localized shift-down (+1) repairs (checked idempotently by sentinel text on first shifted verse!)
    # 1. de-verne-80days ch1 (v=65..69): split on "2. October"
    cp, es = _load_chunk("de-verne-80days", "ch1")
    by_v = {e["v"]: e for e in es}
    if by_v[66]["t"].startswith("Thereupon Phileas Fogg rose"):
        by_v[69]["t"] = by_v[68]["t"]
        by_v[68]["t"] = by_v[67]["t"]
        by_v[67]["t"] = by_v[66]["t"]
        by_v[65]["t"] = '"Henceforth, from this moment, eleven twenty-nine in the forenoon, Wednesday, the 2nd of'
        by_v[66]["t"] = 'October 1872, you are in my service."'
        _save_chunk(cp, es)
        fixed_count += 5

    # 2. de-verne-80days ch15 (v=88..104): split on "20. October"
    cp, es = _load_chunk("de-verne-80days", "ch15")
    by_v = {e["v"]: e for e in es}
    if by_v[89]["t"].startswith('"Three hundred pounds?"'):
        for v in range(104, 89, -1):
            by_v[v]["t"] = by_v[v - 1]["t"]
        by_v[88]["t"] = '"Considering," the judge went on, "considering that English law grants equally strict protection to all religions of the Indian population, and that Mr. Passepartout has confessed his offence and has been convicted of having, on the 20th of'
        by_v[89]["t"] = 'October, set foot unshod on the soil of the Pagoda of Malebar Hill at Bombay: the said Passepartout is hereby sentenced to fourteen days\' imprisonment and a fine of three hundred pounds."'
        _save_chunk(cp, es)
        fixed_count += 17

    # 3. de-verne-80days ch21 (v=81..99): split on "Ew. Gnaden"
    cp, es = _load_chunk("de-verne-80days", "ch21")
    by_v = {e["v"]: e for e in es}
    if by_v[82]["t"].startswith("– Yes, indeed"):
        for v in range(99, 82, -1):
            by_v[v]["t"] = by_v[v - 1]["t"]
        by_v[81]["t"] = '"May one speak with Your'
        by_v[82]["t"] = 'Grace openly?"'
        _save_chunk(cp, es)
        fixed_count += 19

    # 4. de-verne-80days ch35 (v=100..106): split on "Se. Ehrwürden"
    cp, es = _load_chunk("de-verne-80days", "ch35")
    by_v = {e["v"]: e for e in es}
    if by_v[101]["t"].startswith("Passepartout replied"):
        for v in range(106, 101, -1):
            by_v[v]["t"] = by_v[v - 1]["t"]
        by_v[100]["t"] = "Mr. Fogg asked him whether it would not be too late to call the"
        by_v[101]["t"] = "Reverend Samuel Wilson, the pastor of Marylebone."
        _save_chunk(cp, es)
        fixed_count += 7

    # 5. pl-carroll-alice ch3 (v=79..87): merged quote on v=79
    cp, es = _load_chunk("pl-carroll-alice", "ch3")
    by_v = {e["v"]: e for e in es}
    if by_v[80]["t"].startswith('"I officially declare'):
        for v in range(87, 80, -1):
            by_v[v]["t"] = by_v[v - 1]["t"]
        by_v[79]["t"] = '"It\'s worse than ever," thought the poor little girl.'
        by_v[80]["t"] = '"For I was never so small before, never, never!'
        _save_chunk(cp, es)
        fixed_count += 9

    # 6. pl-carroll-alice ch15 (v=131..141): skipped line on v=131
    cp, es = _load_chunk("pl-carroll-alice", "ch15")
    by_v = {e["v"]: e for e in es}
    if by_v[131]["t"].startswith('"Oh, what a strange dream'):
        for v in range(141, 131, -1):
            by_v[v]["t"] = by_v[v - 1]["t"]
        by_v[131]["t"] = '"What a long sleep you\'ve had!"'
        _save_chunk(cp, es)
        fixed_count += 11

    # 7. cs-kipling-jungle ch4 (v=167..173): split v=167 across 167+168
    cp, es = _load_chunk("cs-kipling-jungle", "ch4")
    by_v = {e["v"]: e for e in es}
    if by_v[167]["t"] == 'Grandfather!"' and by_v[168]["t"].startswith("while the Sea Sorcerer"):
        by_v[167]["t"] = 'Grandfather!" while the Sea Sorcerer rolled from side to side, grunting and snorting.'
        for v in range(168, 173):
            by_v[v]["t"] = by_v[v + 1]["t"]
        by_v[173]["t"] = "There he found that no one shared his interest in trying to find a quiet place for the seals."
        _save_chunk(cp, es)
        fixed_count += 7

    # B. Exact single-line overrides (Sherlock Holmes list in de-doyle-scarlet ch2 + isolated truncated/mismatched book lines)
    exact_fixes: List[Tuple[str, str, int, str]] = [
        ("de-doyle-scarlet", "ch2", 49, "1. Knowledge of Literature — With distinction."),
        ("de-doyle-scarlet", "ch2", 50, "2. Philosophy — Nil."),
        ("de-doyle-scarlet", "ch2", 51, "3. Astronomy — Nil."),
        ("de-doyle-scarlet", "ch2", 52, "4. Politics — Feeble."),
        ("de-doyle-scarlet", "ch2", 59, "7. Chemistry — Profound."),
        ("de-doyle-scarlet", "ch2", 60, "8. Anatomy — Accurate, but unsystematic."),
        ("de-doyle-scarlet", "ch2", 61, "9. Criminal Statistics — Immense."),
        ("de-doyle-scarlet", "ch2", 62, "He appears to know every detail of every horror perpetrated in the century."),
        ("de-doyle-scarlet", "ch2", 63, "10. Plays the violin well."),
        ("de-doyle-scarlet", "ch2", 64, "11. Is an expert boxer and swordsman."),
        ("de-doyle-scarlet", "ch2", 65, "12. Has a thorough practical knowledge of British law."),
        ("de-doyle-scarlet", "ch3", 33, '"Yours faithfully, Tobias Gregson."'),
        ("de-verne-80days", "ch33", 18, "So if the sea did not grow too rough, if the wind did not shift, if the vessel did not suffer damage, and no accident befell the engine, it was possible for the Henrietta, in the nine days from the 12th to the 21st of"),
        ("de-verne-80days", "ch33", 19, "December, to cover the three thousand miles to Liverpool."),
        ("cs-doyle-baskerville", "ch2", 10, '"The exact date is 1742."'),
        ("cs-doyle-baskerville", "ch2", 11, "Dr. Mortimer drew the manuscript from his pocket."),
        ("cs-doyle-baskerville", "ch4", 114, '"In my judgment, everything that departs from the ordinary course of life is worth reporting."'),
        ("cs-doyle-baskerville", "ch4", 115, "Sir Henry smiled."),
        ("es-cervantes-quijote", "ch58", 28, '"I am not green, but swarthy," said Sancho, "yet even if I were motley, I would keep my word."'),
        ("es-cervantes-quijote", "ch58", 31, '"Come, sir," said Sancho, "for the beards and tears of these ladies are pierced into my heart, and I shall not eat a bite that tastes good to me until I see them restored to their former smoothness."'),
        ("es-cervantes-quijote", "ch58", 36, '"There is no need for that," said the Afflicted One, "for I vouch for him and know that Malambruno has nothing malicious or treacherous in him; your worship, Señor Don Quixote, may mount without any fear, and on my head be it if any harm befalls you."'),
        ("es-verne-20k", "ch6", 60, '"And with your permission, sir," added the harpooner, "tomorrow at daybreak we will have a couple of words with our neighbor."'),
        ("es-verne-20k", "ch6", 63, '"To get close to it," said the commander, "I suppose I will have to put a whaleboat at your disposal."'),
        ("es-verne-20k", "ch6", 65, '"And mine," replied the harpooner with the greatest simplicity.'),
        ("es-verne-20k", "ch31", 42, '"A similar barrier," I added, "exists between Gibraltar and Ceuta, which in geological times completely closed off the Mediterranean."'),
        ("es-verne-20k", "ch34", 68, '"Indeed," I replied, "here you are in complete safety, Captain Nemo."'),
        ("es-verne-20k", "ch36", 124, '"Well, Ned," I said, borrowing an expression from the Canadian, "are we to believe him?"'),
        ("es-verne-80days", "ch31", 35, '"This is serious," said the captain.'),
        ("pl-doyle-scarlet", "ch2", 147, '"So you maintain," I said, "that without leaving your room you can unravel a knot which others, though they have examined every detail on the spot, find obscure?"'),
        ("pl-dumas-musketeers", "ch6", 327, '"Not to mention," put in Athos, "that had he not snatched me from Bicarat\'s hands, I should certainly not have the honor at this moment of making my most humble bow to Your Majesty."'),
        ("pl-dumas-musketeers", "ch27", 132, '"Again?..." cried d\'Artagnan, whose ears were terribly grated by the word "forger."'),
        ("pl-verne-20k", "ch1", 28, 'Its witty writers, parodying a saying of Linnaeus quoted by the opponents of the monster, maintained that indeed "nature did not make fools" and implored their contemporaries not to wrong her by supposing the existence of krakens, sea serpents, Moby Dicks, and other laboriously contrived maritime absurdities.'),
        ("pl-verne-20k", "ch1", 29, "At last, in an article in one of the most dangerous satirical journals, one of its editors threw himself upon the monster like Hippolytus, dealt it the final blow, and finished it off amid loud bursts of general laughter."),
    ]
    by_chunk: Dict[Tuple[str, str], List[Tuple[int, str]]] = {}
    for cid, bid, vs, new_t in exact_fixes:
        by_chunk.setdefault((cid, bid), []).append((vs, new_t))
    for (cid, bid), pairs in by_chunk.items():
        cp, es = _load_chunk(cid, bid)
        by_v = {e["v"]: e for e in es}
        dirty = False
        for vs, new_t in pairs:
            if vs in by_v and by_v[vs]["t"] != new_t:
                by_v[vs]["t"] = new_t
                dirty = True
                fixed_count += 1
        if dirty:
            _save_chunk(cp, es)

    print(f"  [books] Repaired {fixed_count} localized shifted/truncated book translations in de/pl/cs/es", flush=True)


def fix_fr_plier_gloss() -> None:
    patched = 0
    for gp in sorted(glob.glob(str(DATA_DIR / "fr-*" / "glossary.json"))):
        p = Path(gp)
        gl = json.loads(p.read_text(encoding="utf-8"))
        if gl.get("plier") and gl["plier"].count("(") != gl["plier"].count(")"):
            gl["plier"] = "to fold, bend"
            p.write_text(json.dumps(gl, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            patched += 1
    print(f"  [fr] Cleaned unbalanced 'plier' gloss in {patched} French corpora", flush=True)


def fix_mt_repetition_loops() -> None:
    """Re-translate all MarianMT repetition loops in fr/hr/bs using no_repeat_ngram_size=3 + repetition_penalty=1.35."""
    by_model: Dict[str, List[Tuple[str, str, int, int, str, str]]] = {"fr": [], "bhs": []}
    for lang_grp, pat in [("fr", "fr-*"), ("bhs", "hr-*"), ("bhs", "bs-*")]:
        for mf in sorted(glob.glob(str(DATA_DIR / pat / "manifest.json"))):
            cdir = Path(mf).parent
            m = json.loads(Path(mf).read_text(encoding="utf-8"))
            cid = m["id"]
            for b in m["books"]:
                cp = cdir / b["chunkFile"]
                es = json.loads(cp.read_text(encoding="utf-8"))
                for idx, e in enumerate(es):
                    if is_mt_repetition_loop(e["o"], e["t"]):
                        by_model[lang_grp].append((cid, b["chunkFile"], idx, e["c"], e["v"], e["o"]))

    total_loops = len(by_model["fr"]) + len(by_model["bhs"])
    print(f"  [mt-loops] Found {len(by_model['fr'])} French + {len(by_model['bhs'])} BHS repetition loops ({total_loops} total)", flush=True)
    if total_loops == 0:
        return

    import torch
    from transformers import MarianMTModel, MarianTokenizer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model_names = {
        "fr": "Helsinki-NLP/opus-mt-fr-en",
        "bhs": "Helsinki-NLP/opus-mt-tc-big-zls-en",
    }

    for grp in ("fr", "bhs"):
        items = by_model[grp]
        if not items:
            continue
        mname = model_names[grp]
        print(f"  [mt-loops] Loading {mname} on {device} for {len(items)} sentences...", flush=True)
        tok = MarianTokenizer.from_pretrained(mname)
        mod = MarianMTModel.from_pretrained(mname)
        mod = (mod.half() if device == "cuda" else mod).to(device).eval()

        texts = [x[5] for x in items]
        translated: List[str] = []
        bsz = 32
        for i in range(0, len(texts), bsz):
            batch = texts[i : i + bsz]
            with torch.no_grad():
                inp = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=256).to(device)
                out = mod.generate(
                    **inp,
                    max_new_tokens=160,
                    num_beams=4,
                    no_repeat_ngram_size=3,
                    repetition_penalty=1.4,
                    early_stopping=True,
                )
                dec = tok.batch_decode(out, skip_special_tokens=True)
            translated.extend(s.strip() for s in dec)

        # Apply to chunks AND update raw_data/translations_*.json caches
        chunk_updates: Dict[Path, List[Tuple[int, str]]] = {}
        cache_updates: Dict[str, List[Tuple[int, int, str, str]]] = {}
        for (cid, cfile, idx, ch_num, v_num, orig_txt), new_t in zip(items, translated):
            # Final safety guard: collapse any residual 3+ repeated punctuation/word stutters
            new_t = re.sub(r"\b(\w+(?:,\s*\w+)?)(?:[,\s]+\1){3,}\b", r"\1, \1", new_t, flags=re.I)
            chunk_updates.setdefault(DATA_DIR / cid / cfile, []).append((idx, new_t))
            cache_updates.setdefault(cid, []).append((ch_num, v_num, orig_txt, new_t))

        for cp, upds in chunk_updates.items():
            es = json.loads(cp.read_text(encoding="utf-8"))
            for idx, new_t in upds:
                es[idx]["t"] = new_t
            _save_chunk(cp, es)

        for cid, upds in cache_updates.items():
            cache_p = RAW_DIR / f"translations_{cid}.json"
            if cache_p.exists():
                tr_cache = json.loads(cache_p.read_text(encoding="utf-8"))
                for ch_num, v_num, orig_txt, new_t in upds:
                    hkey = "h:" + hashlib.sha1(orig_txt.encode("utf-8")).hexdigest()[:16]
                    lkey = f"ch{ch_num}:{v_num}"
                    if hkey in tr_cache or grp == "bhs":
                        tr_cache[hkey] = new_t
                    if lkey in tr_cache:
                        tr_cache[lkey] = new_t
                cache_p.write_text(json.dumps(tr_cache, ensure_ascii=False), encoding="utf-8")

        print(f"  [OK] Repaired {len(items)} {grp} repetition loops & updated caches", flush=True)
        del mod, tok
        if device == "cuda":
            torch.cuda.empty_cache()


def main() -> None:
    fix_localized_book_alignments()
    fix_fr_plier_gloss()
    fix_mt_repetition_loops()


if __name__ == "__main__":
    main()
