"""Build the book dashboard -> site/index.html
  books.csv     your reading log (read / reading / owned / want / dnf)
  shopping.csv  the ThriftBooks shopping list, as exported from the Sheet (prices, where cheapest, why)
  recs.csv      hand-picked recommendations, grouped by taste
  + automatic:  new releases and the most-read other books by the authors you like (Open Library)
Covers, descriptions, page counts and ISBNs come from Open Library (free, no key) and are cached in
state/. Sample pages are shown with Google Books' embedded viewer (by ISBN) in the reader's browser."""
import csv, json, os, re, shutil, sys, time, unicodedata, urllib.request
from datetime import datetime, timezone
from urllib.parse import quote

UA = {"User-Agent": "books-dashboard (GitHub Actions; personal reading list)"}
OFFLINE = os.environ.get("OFFLINE") == "1"
os.makedirs("state/covers", exist_ok=True)
os.makedirs("site/covers", exist_ok=True)
cfg = json.load(open("config.json"))


def get(url, raw=False):
    if OFFLINE: return None
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                b = r.read()
                return b if raw else json.loads(b)
        except Exception as e:  # noqa: BLE001
            if getattr(e, "code", None) == 404: return None
            if i == 2: print("WARN", url, e, file=sys.stderr); return None
            time.sleep(2 * (i + 1))


def fold(s): return re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()).strip()
def key(t, a): return fold(t) + "|" + fold((a or "").split(",")[0])
def num(v):
    try: return float(re.sub(r"[^0-9.\-]", "", str(v))) if str(v).strip() else None
    except ValueError: return None
def date(v):
    v = (v or "").strip()
    for f in ("%Y-%m-%d", "%m/%d/%Y", "%d.%m.%Y", "%Y/%m/%d", "%b %d, %Y"):
        try: return datetime.strptime(v, f).strftime("%Y-%m-%d")
        except ValueError: pass
    return None


STATUS = {"no": "no", "not interested": "no", "read": "read", "finished": "read", "luettu": "read", "reading": "reading", "currently reading": "reading", "lukee": "reading",
          "want": "want", "want to read": "want", "to read": "want", "wishlist": "want", "owned": "owned", "got it": "owned", "on my shelf": "owned",
          "dnf": "dnf", "did not finish": "dnf", "abandoned": "dnf"}

# ---------- your reading log
books = {}
if os.path.exists("books.csv"):
    for r in csv.DictReader(open("books.csv", encoding="utf-8-sig")):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        if not r.get("title"): continue
        b = {"t": r["title"], "a": r.get("author", ""), "st": STATUS.get(r.get("status", "").lower(), "read"), "r": num(r.get("rating")),
             "start": date(r.get("started")), "fin": date(r.get("finished")), "cp": num(r.get("current_page")), "pages": num(r.get("pages")),
             "isbn": re.sub(r"[^0-9Xx]", "", r.get("isbn", "")), "notes": r.get("notes", "")}
        books[key(b["t"], b["a"])] = b

# ---------- the shopping list (export of the ThriftBooks Sheet: Got it, Title, Author, Used price, Cheapest at, ..., Because you liked, Why it fits, Buying tip)
def col(r, *names):
    for k, v in r.items():
        kl = (k or "").lower()
        if any(n in kl for n in names): return (v or "").strip()
    return ""
if os.path.exists("shopping.csv"):
    for r in csv.DictReader(open("shopping.csv", encoding="utf-8-sig")):
        t, a = col(r, "title"), col(r, "author")
        if not t: continue
        got = col(r, "got").lower() in ("true", "yes", "x", "1", "✓", "kyllä")
        shop = {"price": num(col(r, "used price", "price")), "where": col(r, "cheapest"), "amazon_price": num(col(r, "amazon used")),
                "liked": col(r, "because", "liked"), "why": col(r, "why"), "tip": col(r, "tip"), "got": got}
        k = key(t, a)
        if k in books: books[k].update(shop)   # your log wins on status
        else: books[k] = {"t": t, "a": a, "st": "owned" if got else "want", "r": None, "start": None, "fin": None, "cp": None, "pages": None, "isbn": "", "notes": "", **shop}

# ---------- hand-picked recommendations
if os.path.exists("recs.csv"):
    for r in csv.DictReader(open("recs.csv", encoding="utf-8-sig")):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        if not r.get("title"): continue
        k = key(r["title"], r.get("author"))
        rec = {"group": r.get("group", ""), "why": r.get("why", ""), "liked": r.get("because_you_liked", "")}
        if k in books: books[k].update({kk: v for kk, v in rec.items() if not books[k].get(kk)})
        else: books[k] = {"t": r["title"], "a": r.get("author", ""), "st": "rec", "r": None, "start": None, "fin": None, "cp": None, "pages": None, "isbn": "", "notes": "", **rec}

# ---------- Open Library metadata + covers (cached between runs in state/)
META = json.load(open("state/meta.json")) if os.path.exists("state/meta.json") else {}
FIELDS = "key,title,author_name,first_publish_year,number_of_pages_median,cover_i,subject,ratings_average,ratings_count,isbn,ia,ebook_access,language"
def en_isbns(lst):
    """English-language ISBNs first (group 0/1), 13-digit before 10-digit, at most 8."""
    l = [i for i in (lst or []) if re.fullmatch(r"97[89][01]\d{9}|[01]\d{8}[\dX]", i)]
    return sorted(set(l), key=lambda i: (len(i) != 13, l.index(i)))[:8]
def isbn10(i13):
    if not i13 or not i13.startswith("978") or len(i13) != 13: return i13 if i13 and len(i13) == 10 else None
    b = i13[3:12]; c = (11 - sum((10 - n) * int(x) for n, x in enumerate(b)) % 11) % 11
    return b + ("X" if c == 10 else str(c))
def lookup(b):
    k = key(b["t"], b["a"]) + "|" + b["isbn"]
    m = META.get(k)
    if m and (m.get("ok") and "isbns" in m or not m.get("ok") and time.time() - m.get("at", 0) < 7 * 86400): return m
    q = f"q=isbn:{b['isbn']}" if b["isbn"] else f"title={quote(b['t'])}&author={quote(b['a'])}"
    j = get(f"https://openlibrary.org/search.json?{q}&limit=1&fields={FIELDS}")
    if j is None and m: return m          # offline or failed: keep what we had
    d = ((j or {}).get("docs") or [None])[0]
    if not d and not b["isbn"]:          # second try: title only
        j = get(f"https://openlibrary.org/search.json?title={quote(b['t'])}&limit=1&fields={FIELDS}"); d = ((j or {}).get("docs") or [None])[0]
    m = {"ok": bool(d), "at": time.time()}
    if d:
        w = get(f"https://openlibrary.org{d['key']}.json") or {}
        desc = w.get("description"); desc = desc.get("value") if isinstance(desc, dict) else desc
        desc = re.split(r"\n\s*(-{3,}|\*\*|See also|Contains|\(\[source\])", desc or "")[0].strip()
        m.update({"ol": d["key"], "cov": d.get("cover_i"), "yr": d.get("first_publish_year"), "pg": d.get("number_of_pages_median"),
                  "subj": [s for s in (d.get("subject") or []) if not s.lower().startswith(("nyt:", "new york times", "large type", "accessible book", "protected daisy", "in library", "open library"))][:25],
                  "olr": round(d["ratings_average"], 2) if d.get("ratings_average") else None, "olrn": d.get("ratings_count"), "desc": desc[:1400],
                  "isbns": ([b["isbn"]] if b["isbn"] else []) + en_isbns(d.get("isbn")), "ia": (d.get("ia") or [None])[0], "ebook": d.get("ebook_access")})
        time.sleep(0.3)
    META[k] = m
    return m

GENRES = [("Romantasy", r"romantasy|fae|faerie|fairies|dragons?\b.*romance|romance.*fantasy"), ("Fantasy", r"fantasy|magic|dragons?|fairies"),
          ("Science fiction", r"science fiction|sci-fi|dystop|post-apocalyp|zombies?|cloning|robots?|artificial intelligence|space"),
          ("Horror", r"horror|vampires|zombie"), ("Thriller & crime", r"thriller|crime|murder|detective|mystery|serial killer|suspense|police|forensic|medical examiner"),
          ("Romance", r"romance|love stories"), ("Historical fiction", r"historical fiction|world war|19th century|20th century|1920|history.*fiction"),
          ("Biography & memoir", r"biograph|memoir|autobiograph"), ("History", r"^history|history$"), ("Science", r"^science|physics|biology"),
          ("Business", r"business|economics|management|leadership"), ("Self-help", r"self-help|self help|personal development"),
          ("Literary & family drama", r"family|domestic fiction|sisters|brothers|literary|psychological fiction|fiction")]
def genre(m):
    s = " | ".join(m.get("subj") or []).lower()
    for g, rx in GENRES:
        if re.search(rx, s): return g
    return "Other"

def cover(m):
    c = m.get("cov")
    if not c: return None
    fn = f"state/covers/{c}.jpg"
    if not os.path.exists(fn):
        b = get(f"https://covers.openlibrary.org/b/id/{c}-M.jpg?default=false", raw=True)
        if not b or len(b) < 1500: return None
        open(fn, "wb").write(b)
    shutil.copy(fn, f"site/covers/{c}.jpg")
    return f"covers/{c}.jpg"

# ---------- automatic discovery from the authors you like (Open Library), cached 3 days per author
YEAR = datetime.now(timezone.utc).year
SKIP = re.compile(r"box(ed)? set|collection|omnibus|books? \d+ ?[-–&] ?\d+|trilogy set|series set|\bset\b|summary|study guide|sparknotes|cliffsnotes|coloring|calendar|journal|untitled|"
                  r"deluxe|edition|anniversary|compendium|\bvol(ume)?\b|#\d|\bthe art of\b|book club|/|\bcomic|graphic novel|sampler|preview|excerpt|healthy|cookbook|writing|anthology|best american", re.I)
def english_title(t):
    """reject translated titles: non-ASCII letters or common Spanish/French/German/Nordic/Dutch words"""
    if re.search(r"[^\x00-\x7F\u00C0-\u00FF’‘“”–—…]", t) or re.search(r"\s\d+$", t): return False
    return not re.search(r"\b(el|la|los|las|del|une?|le|les|des|der|die|das|und|och|og|het|een|y|tan|solo|nacida|sangre|tote|uitschot|dans|ville|palacio|papel)\b", t, re.I)
def norm_title(t): return fold(re.sub(r"\(.*?\)|:.*$|^(the|a|an) ", "", t.strip(), flags=re.I))
AUTH = json.load(open("state/authors.json")) if os.path.exists("state/authors.json") else {}
def author_books(name, sort):
    k = fold(name) + "|" + sort
    c = AUTH.get(k)
    if c and time.time() - c["at"] < 3 * 86400: return c["docs"]
    j = get(f"https://openlibrary.org/search.json?author={quote(name)}&sort={sort}&limit=12&fields=key,title,author_name,first_publish_year,language,cover_i")
    if j is None and c: return c["docs"]
    docs = [d for d in (j or {}).get("docs", []) if fold(name) in [fold(x) for x in d.get("author_name", [])]
            and "eng" in (d.get("language") or []) and not SKIP.search(d.get("title", "")) and english_title(d.get("title", ""))]
    AUTH[k] = {"at": time.time(), "docs": [{"t": d["title"], "a": name, "yr": d.get("first_publish_year")} for d in docs]}
    time.sleep(0.3)
    return AUTH[k]["docs"]
known_titles = {norm_title(b["t"]) for b in books.values()}
known_authors = {fold(b["a"]) for b in books.values()}
fav = sorted({b["a"] for b in books.values() if b["st"] in ("read", "reading", "owned") and b["a"]} |
             {b["liked"] for b in books.values() if b.get("liked") and fold(b["liked"]) in known_authors} |
             {a.strip() for a in cfg.get("favorite_authors", [])})
follow = sorted(set(fav) | {b["a"] for b in books.values() if b["st"] in ("want", "owned") and b["a"]})   # favourites + authors on your shopping list
for a in follow:                     # new releases (this year and last), English, not already listed, at most 3 per author
    n = 0
    for d in author_books(a, "new"):
        if n >= 3: break
        if d["yr"] and d["yr"] >= YEAR - 1 and norm_title(d["t"]) not in known_titles and not SKIP.search(d["t"]) and english_title(d["t"]):
            known_titles.add(norm_title(d["t"])); n += 1
            books[key(d["t"], a)] = {"t": d["t"], "a": a, "st": "new", "r": None, "start": None, "fin": None, "cp": None, "pages": None, "isbn": "", "notes": "",
                                     "why": f"New from {a}" + (" — an author you like" if a in fav else " — on your lists"), "fav": a in fav}
for a in fav:                        # their most-read other books
    n = 0
    for d in author_books(a, "readinglog"):
        if norm_title(d["t"]) in known_titles or n >= 2 or SKIP.search(d["t"]) or not english_title(d["t"]): continue
        known_titles.add(norm_title(d["t"])); n += 1
        books[key(d["t"], a)] = {"t": d["t"], "a": a, "st": "more", "r": None, "start": None, "fin": None, "cp": None, "pages": None, "isbn": "", "notes": "",
                                 "why": f"One of {a}'s most-read books", "yr0": d["yr"]}
json.dump(AUTH, open("state/authors.json", "w"), ensure_ascii=False)

out = []
for b in books.values():
    m = lookup(b)
    b.update({k: m.get(k) for k in ("ol", "yr", "pg", "subj", "olr", "olrn", "desc", "ia", "ebook")})
    b["isbns"] = m.get("isbns") or ([b["isbn"]] if b["isbn"] else [])
    b["i10"] = next((isbn10(i) for i in b["isbns"] if isbn10(i)), None)
    b["pages"] = b["pages"] or b.get("pg")
    b["cover"] = cover(m)
    b["genre"] = genre(m)
    if b["st"] == "new" and (b.get("yr") or YEAR) < YEAR - 1: continue
    out.append(b)
# ---------- smart picks: learn your taste from Open Library subjects of the books you read / own / want,
# then score popular books in those subjects. Ratings weigh in (5 = strong like, 1-2 = dislike); "no" = not interested.
US_PLACES = r"alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|wisconsin|wyoming|southern states|charleston|appalachian|united states|american"
GENERIC = re.compile(r"^(fiction|general|novel|novels|literature|english|american|fiction in english|large type books|reading level|accessible book|protected daisy|in library|lending library|"
                     r"open library|staff picks|bestsellers?|popular print disability|overdrive|nyt|new york times|literary|man-woman relationships|women|men|families|family|"
                     r"english fiction|american fiction|fiction, general|ficción|roman|romans|translations into english|audiobooks?|ebooks?|large print|textual|history|social life and customs)$|" + US_PLACES + r"|\d{4}", re.I)
def atoms(subj):
    out = set()
    for s0 in subj or []:
        for part in re.split(r"\s*[,;/]\s*|\s+--\s+", s0.lower()):
            part = re.sub(r"\s*\(.*?\)", "", part).strip(" .")
            if 3 <= len(part) <= 40 and not GENERIC.search(part): out.add(part)
    return out
import math
from collections import Counter, defaultdict
seeds = []
for b in out:
    w = {"read": 1.0, "reading": 1.0, "owned": 0.7, "want": 0.5, "dnf": -0.7, "no": -1.0, "more": 0.6}.get(b["st"])
    if b["st"] == "new" and b.get("fav"): w = 0.5            # new books by favourite authors (Kyla Stone, Rebecca Yarros, ...)
    if w is None: continue
    if b.get("r"): w = (b["r"] - 2.5) / 1.5          # 5 -> +1.7, 4 -> +1, 3 -> +0.3, 1 -> -1
    a_ = atoms(b.get("subj"))
    if a_: seeds.append((b, w, a_))
df = Counter(x for _, _, a_ in seeds for x in a_)
prof = Counter()
for b, w, a_ in seeds:
    for x in a_: prof[x] += w / math.sqrt(len(a_)) * (1 + math.log(len(seeds) / df[x]) if df[x] else 1)
top_subj = [x for x, v in prof.most_common(40) if v > 0][:14]
print("taste profile:", ", ".join(top_subj))
SUBJ = json.load(open("state/subjects.json")) if os.path.exists("state/subjects.json") else {}
def subject_books(sub):
    c = SUBJ.get(sub)
    if c and time.time() - c["at"] < 7 * 86400: return c["docs"]
    sq = quote('subject:"' + sub + '"')
    j = get(f"https://openlibrary.org/search.json?q={sq}&sort=readinglog&limit=60&language=eng"
            f"&fields=key,title,author_name,first_publish_year,cover_i,subject,language,ratings_average,ratings_count,readinglog_count")
    if j is None and c: return c["docs"]
    docs = [{"ol": d["key"], "t": d["title"], "a": (d.get("author_name") or [""])[0], "yr": d.get("first_publish_year"), "cov": d.get("cover_i"),
             "subj": (d.get("subject") or [])[:40], "olr": d.get("ratings_average"), "olrn": d.get("ratings_count") or 0, "rl": d.get("readinglog_count") or 0}
            for d in (j or {}).get("docs", []) if "eng" in (d.get("language") or ["eng"]) and d.get("author_name")]
    SUBJ[sub] = {"at": time.time(), "docs": docs}; time.sleep(0.3)
    return docs
known_t = {norm_title(b["t"]) for b in out}
known_a = {fold(b["a"]) for b in out if b["st"] in ("read", "reading", "owned", "want")}
no_a = {fold(b["a"]) for b in out if b["st"] == "no" or (b.get("r") or 3) <= 2}
fav_f = {fold(a) for a in fav}
young = re.compile(r"juvenile|children|picture books|young adult fiction|middle grade|school stories", re.I)
cand = {}
if top_subj and not OFFLINE:
    for sub in top_subj:
        for d in subject_books(sub):
            k = norm_title(d["t"])
            if k in known_t or SKIP.search(d["t"]) or not english_title(d["t"]) or fold(d["a"]) in no_a: continue
            if young.search(" ".join(d["subj"])) and not any(young.search(x) for x in top_subj): continue
            cand.setdefault(k, d)
elif top_subj:                       # offline test: reuse whatever is cached
    for c in SUBJ.values():
        for d in c["docs"]:
            if norm_title(d["t"]) not in known_t: cand.setdefault(norm_title(d["t"]), d)
json.dump(SUBJ, open("state/subjects.json", "w"), ensure_ascii=False)
scored = []
for k, d in cand.items():
    a_ = atoms(d["subj"])
    if not a_: continue
    hits = sorted((x for x in a_ if prof.get(x, 0) > 0), key=lambda x: -prof[x])
    if len(hits) < 2: continue
    taste = sum(prof[x] for x in a_) / math.sqrt(len(a_))
    pop = math.log10(10 + d["rl"]) * (0.6 + 0.1 * (d["olr"] or 3.5) if d["olrn"] >= 5 else 0.95)
    score = taste * pop * (1.15 if fold(d["a"]) not in known_a else 1.0)
    best = max(seeds, key=lambda s_: (len(a_ & s_[2]) * s_[1], s_[1]))   # the book of yours it is most like
    scored.append((score, d, hits[:4], best[0] if best[1] > 0 and a_ & best[2] else None))
scored.sort(key=lambda x: -x[0])
picks, per_author = [], Counter()
for score, d, hits, like in scored:
    if per_author[fold(d["a"])] >= 2: continue
    per_author[fold(d["a"])] += 1
    picks.append((score, d, hits, like))
    if len(picks) >= 120: break        # a bigger pool: the page re-ranks it from your Want / Read / Not interested marks
for score, d, hits, like in picks:
    b = {"t": d["t"], "a": d["a"], "st": "match", "r": None, "start": None, "fin": None, "cp": None, "pages": None, "isbn": "", "notes": "",
         "why": "Matches your taste: " + ", ".join(hits[:3]) + ".", "liked": like["t"] if like else "", "score": round(score, 2),
         "newauthor": fold(d["a"]) not in known_a, "favauthor": fold(d["a"]) in fav_f}
    m = lookup(b)
    b.update({k: m.get(k) for k in ("ol", "yr", "pg", "subj", "olr", "olrn", "desc", "ia", "ebook")})
    b["pages"] = b.get("pg"); b["cover"] = cover(m) or cover({"cov": d["cov"]}); b["genre"] = genre(m)
    b["isbns"] = m.get("isbns") or []; b["i10"] = next((isbn10(i) for i in b["isbns"] if isbn10(i)), None)
    out.append(b)
# authors you might like: new-to-you authors whose books score highest overall
auth = defaultdict(lambda: [0.0, None, Counter()])
for score, d, hits, like in scored[:300]:
    fa = fold(d["a"])
    if fa in known_a or fa in no_a: continue
    auth[d["a"]][0] += score; auth[d["a"]][1] = auth[d["a"]][1] or d; auth[d["a"]][2].update(hits[:3])
for b in out: b["tags"] = sorted(atoms(b.get("subj")), key=lambda x: -abs(prof.get(x, 0)))[:30]   # topic tags for re-ranking in the browser
authors = [{"a": a, "score": round(v[0], 2), "top": v[1]["t"], "why": ", ".join(x for x, _ in v[2].most_common(3))} for a, v in sorted(auth.items(), key=lambda x: -x[1][0])[:12]]
print("smart picks", len(picks), "| authors to try", len(authors))
json.dump(META, open("state/meta.json", "w"), ensure_ascii=False)

data = {"gen": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "cfg": cfg, "books": out, "taste": top_subj, "authors": authors}
h = open("page/template.html", encoding="utf-8").read()
h = h.replace("__TITLE__", cfg.get("title", "My Reading")).replace("/*__DATA__*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
open("site/index.html", "w", encoding="utf-8").write(h)
print("new releases", sum(1 for b in out if b["st"] == "new"), "| more by favourites", sum(1 for b in out if b["st"] == "more"), "| recs", sum(1 for b in out if b["st"] == "rec"))
print("books", len(out), "| with cover", sum(1 for b in out if b["cover"]), "| read", sum(1 for b in out if b["st"] == "read"),
      "| want", sum(1 for b in out if b["st"] == "want"), "| owned", sum(1 for b in out if b["st"] == "owned"))
