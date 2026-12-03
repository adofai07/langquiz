"""
Fetch human-proofread public-domain Croatian (hr) and Bosnian (bs) classic books
from Wikisource (hr.wikisource.org, bs.wikisource.org, sr.wikisource.org) into
clean structured JSON chapters inside raw_data/books/bhs/.

Every author included is strictly public domain (deceased <= 1955):
  Croatian (hr):
    - Ivana Brlić-Mažuranić (1874–1938): Čudnovate zgode šegrta Hlapića (1913), Priče iz davnine (1916)
    - August Šenoa (1838–1881): Zlatarevo zlato (1871), Seljačka buna (1877), Prijan Lovro (1873)
    - Ante Kovačić (1854–1889): U registraturi (1888)
    - Vjenceslav Novak (1859–1905): Posljednji Stipančići (1899)
    - Josip Kozarac (1858–1906): Mrtvi kapitali (1889) & Tena (1894)
    - Dinko Šimunović (1873–1933): Alkar (1908)
  Bosnian (bs — authentic Bosnian & Herzegovinian Ijekavian):
    - Osman-Aziz (Osman Nuri Hadžić 1869–1937 & Ivan Milićević 1868–1950): Bez nade (1895)
    - Svetozar Ćorović (Mostar, 1875–1919): Đul-begova Zejna i priče iz Mostara; Hercegovačke pripovijetke
    - Petar Kočić (Banja Luka / Zmijanje, 1877–1916): S planine i ispod planine; Jazavac pred sudom i Simeun Đak
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "raw_data" / "books" / "bhs"
OUT_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {"User-Agent": "VERBA-LanguageQuiz/1.0 (https://github.com/adofai07/langquiz)"}

# Exact lossless 1-to-1 Serbian/Bosnian Cyrillic -> Gaj's Latin bijection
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
CYR_DIGRAPHS = {"Љ": ("Lj", "LJ"), "Њ": ("Nj", "NJ"), "Џ": ("Dž", "DŽ"), "љ": ("lj", "lj"), "њ": ("nj", "nj"), "џ": ("dž", "dž")}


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


def fetch_json(url: str) -> dict:
    for attempt in range(4):
        try:
            time.sleep(0.3)
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except Exception as e:
            if attempt == 3:
                raise
            time.sleep(1.5 * (attempt + 1))
    return {}


def roman_to_int(s: str) -> int:
    s = s.strip().upper().rstrip(".")
    vals = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
    if not s or any(c not in vals for c in s):
        return 9999
    tot = 0
    prev = 0
    for c in reversed(s):
        v = vals[c]
        tot += -v if v < prev else v
        prev = v
    return tot


def chapter_sort_key(title: str) -> Tuple:
    parts = title.split("/")
    key = []
    for p in parts[1:]:
        p_clean = p.strip().rstrip(".")
        if p_clean.isdigit():
            key.append((0, int(p_clean), p_clean))
        else:
            rv = roman_to_int(p_clean)
            if rv < 9999:
                key.append((0, rv, p_clean))
            else:
                # Hlapić day ordering
                day_order = {
                    "Kod majstora Mrkonje": 1,
                    "Prvi dan putovanja": 2,
                    "Drugi dan putovanja": 3,
                    "Treći dan putovanja": 4,
                    "Četvrti dan putovanja": 5,
                    "Peti dan putovanja": 6,
                    "Šesti dan putovanja": 7,
                    "Sedmi dan putovanja": 8,
                    "Zaglavak": 9,
                    "Prvi dio": 1,
                    "Drugi dio": 2,
                    "Treći dio": 3,
                    "Predgovor": 0,
                }
                if p_clean in day_order:
                    key.append((0, day_order[p_clean], p_clean))
                else:
                    key.append((1, 0, p_clean))
    return tuple(key)


def clean_wikitext(raw: str) -> List[str]:
    """Strip MediaWiki templates, references, categories, and markup into clean prose paragraphs."""
    s = raw
    # Remove HTML comments
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    # Remove <ref>...</ref> footnotes and <noinclude>...</noinclude>
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S | re.I)
    s = re.sub(r"<ref[^>]*/>", "", s, flags=re.I)
    s = re.sub(r"<noinclude>.*?</noinclude>", "", s, flags=re.S | re.I)
    # Remove nested {{...}} templates iteratively
    for _ in range(6):
        ns = re.sub(r"\{\{[^{}]*\}\}", "", s)
        if ns == s:
            break
        s = ns
    # Remove [[Kategorija:...]], [[Категорија:...]], [[Datoteka:...]], [[File:...]]
    s = re.sub(r"\[\[(?:Kategorija|Категорија|Category|Datoteka|File|Slika|Слика):[^\]]+\]\]", "", s, flags=re.I)
    # Unwrap wiki links [[target|display]] -> display, [[target]] -> target
    s = re.sub(r"\[\[[^|\]]+\|([^\]]+)\]\]", r"\1", s)
    s = re.sub(r"\[\[([^\]]+)\]\]", r"\1", s)
    # Remove wiki headings == ... ==
    s = re.sub(r"^=+.*?=+\s*$", "", s, flags=re.M)
    # Strip HTML tags (keeping line breaks)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</?(?:poem|div|span|p|center|font|small|big|b|i|u|sup|sub|blockquote|section|onlyinclude|includeonly)[^>]*>", "", s, flags=re.I)
    # Remove bold/italic wiki quotes
    s = s.replace("'''", "").replace("''", "")
    # Remove magic words & horizontal rules
    s = re.sub(r"__[A-Z]+__", "", s)
    s = re.sub(r"^-{4,}\s*$", "", s, flags=re.M)
    s = html.unescape(s)
    # Remove stray leading/trailing whitespace & split paragraphs
    paras: List[str] = []
    for block in re.split(r"\n\s*\n+", s):
        # Join wrapped lines within a paragraph
        cleaned = " ".join(line.strip() for line in block.splitlines() if line.strip())
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        # Skip table syntax, stage directions alone, or very short headers
        if not cleaned or cleaned.startswith(("{|", "|}", "|-", "|", "!")):
            continue
        if len(cleaned) < 20:
            continue
        paras.append(cleaned)
    return paras


def clean_parsed_html(raw_html: str) -> List[str]:
    """Extract clean prose paragraphs from MediaWiki action=parse HTML (used when wikitext transcludes <pages>)."""
    s = raw_html
    s = re.sub(r"<table[^>]*>.*?</table>", "", s, flags=re.S | re.I)
    s = re.sub(r"<div[^>]*class=\"[^\"]*(?:ws-header|header|nav|toc|printfooter|catlinks|prp-pages-output-header|mw-heading)[^\"]*\"[^>]*>.*?</div>", "", s, flags=re.S | re.I)
    s = re.sub(r"<sup[^>]*class=\"reference\"[^>]*>.*?</sup>", "", s, flags=re.S | re.I)
    s = re.sub(r"<ol[^>]*class=\"references\"[^>]*>.*?</ol>", "", s, flags=re.S | re.I)
    s = re.sub(r"<style[^>]*>.*?</style>", "", s, flags=re.S | re.I)
    # Extract <p> blocks
    paras: List[str] = []
    for m in re.finditer(r"<p\b[^>]*>(.*?)</p>", s, flags=re.S | re.I):
        txt = re.sub(r"<[^>]+>", " ", m.group(1))
        txt = html.unescape(txt)
        txt = re.sub(r"\s+", " ", txt).strip()
        if len(txt) >= 20:
            paras.append(txt)
    return paras


def fetch_pages_batch(site: str, titles: List[str]) -> Dict[str, List[str]]:
    """Fetch prose paragraphs for a list of Wikisource page titles (auto-resolving <pages> transclusions)."""
    out: Dict[str, List[str]] = {}
    need_parse: List[str] = []

    for i in range(0, len(titles), 20):
        batch = titles[i : i + 20]
        u = (
            f"https://{site}/w/api.php?action=query&prop=revisions&rvprop=content&rvslots=main"
            f"&titles={urllib.parse.quote('|'.join(batch))}&format=json"
        )
        d = fetch_json(u)
        for p in d.get("query", {}).get("pages", {}).values():
            t = p.get("title", "")
            revs = p.get("revisions")
            if not revs:
                continue
            wt = revs[0].get("slots", {}).get("main", {}).get("*", "")
            if "<pages" in wt.lower() or "#lst" in wt.lower():
                need_parse.append(t)
            else:
                out[t] = clean_wikitext(wt)

    for t in need_parse:
        u = f"https://{site}/w/api.php?action=parse&page={urllib.parse.quote(t)}&prop=text&format=json"
        d = fetch_json(u)
        h = d.get("parse", {}).get("text", {}).get("*", "")
        out[t] = clean_parsed_html(h)

    return out


def list_prefix_pages(site: str, prefix: str) -> List[str]:
    u = (
        f"https://{site}/w/api.php?action=query&list=allpages"
        f"&apprefix={urllib.parse.quote(prefix)}&aplimit=100&format=json"
    )
    d = fetch_json(u)
    return [p["title"] for p in d.get("query", {}).get("allpages", [])]


def save_book(book_id: str, chapters: List[dict], transliterate: bool = False) -> None:
    cleaned_chs = []
    for ch in chapters:
        title = cyr_to_lat(ch["title"]) if transliterate else ch["title"]
        paras = [cyr_to_lat(p) if transliterate else p for p in ch["paragraphs"]]
        paras = [p for p in paras if len(p) >= 20]
        if paras:
            cleaned_chs.append({"title": title, "paragraphs": paras})
    tot_chars = sum(len(p) for c in cleaned_chs for p in c["paragraphs"])
    dest = OUT_DIR / f"{book_id}.json"
    dest.write_text(json.dumps(cleaned_chs, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [OK] {book_id:26s}: {len(cleaned_chs):2d} chapters, {tot_chars:7,d} chars", flush=True)


def fetch_croatian_books() -> None:
    print("=== Fetching 9 Croatian Wikisource classics ===", flush=True)
    site = "hr.wikisource.org"

    # 1. Prefix-based multi-chapter novels
    prefix_specs = [
        ("hr_brlic_hlapic", "Čudnovate zgode šegrta Hlapića/"),
        ("hr_senoa_zlato", "Zlatarevo zlato/"),
        ("hr_senoa_buna", "Seljačka buna/"),
        ("hr_kovacic_registratura", "U registraturi/"),
        ("hr_novak_stipancici", "Posljednji Stipančići/"),
        ("hr_simunovic_alkar", "Alkar/"),
    ]
    for bid, pref in prefix_specs:
        if (OUT_DIR / f"{bid}.json").exists():
            print(f"  [CACHED] {bid}", flush=True)
            continue
        pages = list_prefix_pages(site, pref)
        # Exclude index-only parent sections that only link to subchapters
        pages = [p for p in pages if not p.endswith("/Predgovor")]
        pages.sort(key=chapter_sort_key)
        fetched = fetch_pages_batch(site, pages)
        chs = []
        for p in pages:
            ps = fetched.get(p, [])
            if sum(len(x) for x in ps) >= 300:
                short_title = p[len(pref):].replace("/", " · ") or p
                chs.append({"title": short_title, "paragraphs": ps})
        save_book(bid, chs)

    # 2. Prijan Lovro
    if not (OUT_DIR / "hr_senoa_lovro.json").exists():
        pages = ["Prijan Lovro/Pripovjetka"]
        fetched = fetch_pages_batch(site, pages)
        ps = fetched.get("Prijan Lovro/Pripovjetka", [])
        # Split into balanced ~40-paragraph sections for smooth chapter browsing
        chs = [
            {"title": f"Dio {i // 45 + 1}", "paragraphs": ps[i : i + 45]}
            for i in range(0, len(ps), 45)
        ]
        save_book("hr_senoa_lovro", chs)

    # 3. Josip Kozarac: Tena & Mrtvi kapitali
    if not (OUT_DIR / "hr_kozarac_tena.json").exists():
        tena_pages = sorted(list_prefix_pages(site, "Tena/"), key=chapter_sort_key)
        mk_pages = sorted(list_prefix_pages(site, "Mrtvi kapitali/"), key=chapter_sort_key)
        all_p = tena_pages + mk_pages
        fetched = fetch_pages_batch(site, all_p)
        chs = []
        for p in all_p:
            ps = fetched.get(p, [])
            if sum(len(x) for x in ps) >= 300:
                chs.append({"title": p.replace("/", " · "), "paragraphs": ps})
        save_book("hr_kozarac_tena", chs)

    # 4. Ivana Brlić-Mažuranić: Priče iz davnine (8 iconic tales, each split into /I, /II... subpages)
    if not (OUT_DIR / "hr_brlic_price.json").exists() or (OUT_DIR / "hr_brlic_price.json").stat().st_size < 1000:
        tales = [
            "Šuma Striborova",
            "Regoč",
            "Kako je Potjeh tražio istinu",
            "Ribar Palunko i njegova žena",
            "Jagor",
            "Bratac Jaglenac i sestrica Rutvica",
            "Lutonjica Toporko i devet župančića",
            "Sunce djever i Neva Nevičica",
        ]
        chs = []
        for t in tales:
            sub = sorted(list_prefix_pages(site, t + "/"), key=chapter_sort_key)
            targets = sub if sub else [t]
            fetched = fetch_pages_batch(site, targets)
            combined_paras: List[str] = []
            for p in targets:
                combined_paras.extend(fetched.get(p, []))
            if sum(len(x) for x in combined_paras) >= 300:
                chs.append({"title": t, "paragraphs": combined_paras})
        save_book("hr_brlic_price", chs)


def fetch_bosnian_books() -> None:
    print("\n=== Fetching 5 Bosnian & Herzegovinian Ijekavian Wikisource classics ===", flush=True)

    # 1. Osman-Aziz: Bez nade (1895) — bs.wikisource.org (Latin)
    if not (OUT_DIR / "bs_osmanaziz_beznade.json").exists():
        site = "bs.wikisource.org"
        pages = sorted(list_prefix_pages(site, "Bez nade/"), key=chapter_sort_key)
        fetched = fetch_pages_batch(site, pages)
        chs = [
            {"title": f"Glava {p.split('/', 1)[1]}", "paragraphs": fetched.get(p, [])}
            for p in pages
            if sum(len(x) for x in fetched.get(p, [])) >= 300
        ]
        save_book("bs_osmanaziz_beznade", chs, transliterate=False)

    # 2 & 3. Svetozar Ćorović (Mostar, Herzegovina, d. 1919) — sr.wikisource.org (Ijekavian Cyrillic -> Gaj's Latin)
    sr_site = "sr.wikisource.org"
    mostar_stories = [
        "Ђул-бегова Зејна",
        "Хоџа Салих",
        "Адем-бег",
        "Иза ифтара",
        "Иза хамама",
        "Авдага",
        "Хаџи-Пипун",
        "Птице у кафезу",
        "На води",
        "Чудо",
    ]
    herc_stories = [
        "Мајстор-Петрово срце",
        "Владика у Пољицама",
        "Поп Тандркало",
        "Баба Аинђина слава",
        "Баба Јованина смрт",
        "Маркова оставка",
        "Стана Ранковићева",
        "Он",
        "Догађај",
        "Другови",
        "Даша",
        "Јединац",
        "Куповина",
        "Латинка",
        "Испод врба",
    ]
    if not (OUT_DIR / "bs_corovic_mostar.json").exists():
        fetched = fetch_pages_batch(sr_site, mostar_stories)
        chs = [{"title": t, "paragraphs": fetched.get(t, [])} for t in mostar_stories if sum(len(x) for x in fetched.get(t, [])) >= 500]
        save_book("bs_corovic_mostar", chs, transliterate=True)

    if not (OUT_DIR / "bs_corovic_pripovijetke.json").exists():
        fetched = fetch_pages_batch(sr_site, herc_stories)
        chs = [{"title": t, "paragraphs": fetched.get(t, [])} for t in herc_stories if sum(len(x) for x in fetched.get(t, [])) >= 500]
        save_book("bs_corovic_pripovijetke", chs, transliterate=True)

    mahala_stories = [
        "Махмут-бег",
        "На бијеломе хљебу",
        "Осман-бегова шаргија",
        "Пуштеница",
        "У механи",
        "Шћепан наружник",
        "Теферич",
        "Посвадбица",
        "У затвору",
        "На мјесечини (Светозар Ћоровић)",
        "На сусрет",
        "Проклетство",
        "Тутор",
        "Стара прича",
        "Сан Мехе Фењерџије",
        "Мајстор Обрен",
    ]
    if not (OUT_DIR / "bs_corovic_mahmutbeg.json").exists():
        fetched = fetch_pages_batch(sr_site, mahala_stories)
        chs = [
            {"title": t.replace(" (Светозар Ћоровић)", ""), "paragraphs": fetched.get(t, [])}
            for t in mahala_stories
            if sum(len(x) for x in fetched.get(t, [])) >= 500
        ]
        save_book("bs_corovic_mahmutbeg", chs, transliterate=True)

    # 4 & 5. Petar Kočić (Banja Luka / Zmijanje, Bosnia, d. 1916) — sr.wikisource.org (Ijekavian Cyrillic -> Gaj's Latin)
    kocic_planine = [
        "Кроз мећаву",
        "Змијање",
        "Ђурини записи",
        "Вуков гај",
        "Мрачајски прото",
        "Низ друм",
        "Кроз маглу",
        "Гроб Слатке Душе",
        "Мргуда",
        "Јаблан",
        "„О, проклете вечерашње вечери!”",
        "Илица Одалица и Лазица Вуцалица",
    ]
    kocic_jazavac = [
        "Јазавац пред судом",
        "Мејдан Симеуна Ђака",
        "Зулум Симеуна Ђака",
        "Истинити зулум Симеуна Ђака",
        "Из староставне књиге Симеуна Ђака",
        "Јуре Пилиграп",
    ]
    if not (OUT_DIR / "bs_kocic_planine.json").exists():
        fetched = fetch_pages_batch(sr_site, kocic_planine)
        chs = [{"title": t, "paragraphs": fetched.get(t, [])} for t in kocic_planine if sum(len(x) for x in fetched.get(t, [])) >= 500]
        save_book("bs_kocic_planine", chs, transliterate=True)

    if not (OUT_DIR / "bs_kocic_jazavac.json").exists():
        fetched = fetch_pages_batch(sr_site, kocic_jazavac)
        chs = [{"title": t, "paragraphs": fetched.get(t, [])} for t in kocic_jazavac if sum(len(x) for x in fetched.get(t, [])) >= 500]
        save_book("bs_kocic_jazavac", chs, transliterate=True)


if __name__ == "__main__":
    fetch_croatian_books()
    fetch_bosnian_books()
