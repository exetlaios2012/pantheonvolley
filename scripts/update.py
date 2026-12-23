#!/usr/bin/env python3
"""Τραβάει αγώνες και αποτελέσματα από την ΕΣΠΕΜ και γράφει site/data.json.

Μόνο standard library. Τρέχει από το GitHub Actions (βλ. .github/workflows/update.yml).
Αν κάτι πάει στραβά, ΔΕΝ πειράζει το παλιό data.json και βγαίνει με σφάλμα,
ώστε η εργασία να φαίνεται κόκκινη στο GitHub.
"""
import html.parser, json, os, re, sys, unicodedata, urllib.request, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "site", "data.json")
BASE = "https://www.espem.gr/protathlimata.jsp?sub="
UA = "Mozilla/5.0 (compatible; pantheonvolley-updater; +https://pantheonvolley.gr)"

MONTHS = {"ΙΑΝΟΥΑΡΙΟΥ": 1, "ΦΕΒΡΟΥΑΡΙΟΥ": 2, "ΜΑΡΤΙΟΥ": 3, "ΑΠΡΙΛΙΟΥ": 4, "ΜΑΙΟΥ": 5, "ΙΟΥΝΙΟΥ": 6,
          "ΙΟΥΛΙΟΥ": 7, "ΑΥΓΟΥΣΤΟΥ": 8, "ΣΕΠΤΕΜΒΡΙΟΥ": 9, "ΟΚΤΩΒΡΙΟΥ": 10, "ΝΟΕΜΒΡΙΟΥ": 11, "ΔΕΚΕΜΒΡΙΟΥ": 12}
DAYS = r"(?:ΔΕΥΤΕΡΑ|ΤΡΙΤΗ|ΤΕΤΑΡΤΗ|ΠΕΜΠΤΗ|ΠΑΡΑΣΚΕΥΗ|ΣΑΒΒΑΤΟ|ΚΥΡΙΑΚΗ)"
GROUP_LETTERS = ["Α", "Β", "Γ", "Δ", "Ε", "ΣΤ", "Ζ", "Η"]
STOP = {"ΑΣ", "ΓΑΣ", "ΜΑΣ", "ΣΦΚ", "ΑΟ", "ΓΣ", "ΑΣΠ", "ΑΟΠ", "ΑΠΣ", "ΑΠ", "ΑΟΚ", "ΦΟ", "ΑΚΑΔ", "ΑΚΑΔΗΜΙΑ", "ΣΩΜΑΤΕΙΟ", "ΠΕΤΟΣΦΑΙΡΙΣΗΣ", "ΒΟΛΕΙ", "ΟΜΙΛΟΣ", "ΑΘΛΗΤΙΚΟΣ", "ΣΥΛΛΟΓΟΣ"}


def log(*a, **k):
    print(*a, flush=True, **k)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "el"})
    with urllib.request.urlopen(req, timeout=40) as r:
        raw = r.read()
        ct = r.headers.get_content_charset() or ""
    for enc in ([ct] if ct else []) + ["utf-8", "windows-1253", "iso-8859-7"]:
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


class Text(html.parser.HTMLParser):
    BLOCK = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "table", "ul", "ol", "section", "td", "th", "a"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, t, a):
        if t in ("script", "style"):
            self.skip += 1
        if t in self.BLOCK and t not in ("td", "th", "a"):
            self.out.append("\n")
        if t in ("td", "th"):
            self.out.append(" ")

    def handle_endtag(self, t):
        if t in ("script", "style") and self.skip:
            self.skip -= 1
        if t in self.BLOCK and t not in ("td", "th", "a"):
            self.out.append("\n")

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def lines_of(src):
    p = Text()
    p.feed(src)
    txt = "".join(p.out).replace("\xa0", " ")
    return [re.sub(r"\s+", " ", l).strip() for l in txt.split("\n") if l.strip()]


def norm(s):
    s = unicodedata.normalize("NFD", s.upper())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn").replace("Σ", "Σ")
    s = re.sub(r"[^A-ZΑ-Ω0-9 ]", " ", s)
    # κόβουμε τις καταλήξεις (Μελική/ΜΕΛΙΚΗΣ, Βαφύρας/ΒΑΦΥΡΑΣ) κρατώντας τα 5 πρώτα γράμματα
    return [t[:5] for t in s.split() if t not in STOP and (len(t) > 1 or t.isdigit())]


def title(s):
    toks = [t for t in re.sub(r"\s+", " ", s).split(" ")]
    keep = [t for t in toks if norm(t)]
    return " ".join(t.capitalize() if t.isupper() else t for t in keep) or s


class Teams:
    def __init__(self, path):
        self.t = json.load(open(path, encoding="utf8"))
        self.keys = {c: norm(v["name"]) for c, v in self.t.items()}
        self.new = []

    @staticmethod
    def sim(a, b):
        def eq(x, y):
            return x == y or (min(len(x), len(y)) >= 2 and (x.startswith(y) or y.startswith(x)))
        inter = sum(1 for x in a if any(eq(x, y) for y in b))
        return inter / (len(a) + len(b) - inter) if (a or b) else 0.0

    def code(self, full):
        toks = norm(full)
        if not toks:
            raise ValueError("empty team name: %r" % full)
        best, score = None, 0.0
        for c, ks in self.keys.items():
            j = self.sim(toks, ks)
            if j > score:
                best, score = c, j
        if best and score >= 0.6:
            return best
        slug = re.sub(r"[^a-z0-9]", "", "".join(GREEK2LAT.get(ch, ch) for ch in "".join(norm(full)).lower())) or "t"
        slug = slug[:12]
        c, i = slug, 2
        while c in self.t:
            c = "%s%d" % (slug, i)
            i += 1
        self.t[c] = {"name": title(full), "town": ""}
        self.keys[c] = toks
        self.new.append((c, full))
        return c


GREEK2LAT = dict(zip("αβγδεζηθικλμνξοπρστυφχψω", "avgdeziTiklmnxoprstyfhpo"))
GREEK2LAT.update({"θ": "th", "χ": "ch", "ψ": "ps", "ς": "s", "η": "i", "υ": "y", "ω": "o"})


def parse(lines, teams):
    """Επιστρέφει {group_letter: [match,...]}, με match=(mmdd,hhmm,h,a,score|'-')."""
    groups, cur, date = {}, "?", None
    drx = re.compile(r"(?:%s)?\s*(\d{1,2})\s+(%s)\s+(\d{4})" % (DAYS, "|".join(MONTHS)))
    grx = re.compile(r"^(\S+?)['΄’ʹ]?\s+ΟΜΙΛΟΣ$")
    mrx = re.compile(r"(\d{1,2}):(\d{2})\s+(.+?)\s+-\s+(.+?)(?:\s+(\d{1,2})\s*-\s*(\d{1,2})\s*[Α-ΩA-Z]{0,2})?$")
    for l in lines:
        u = l.upper().lstrip("-• ").strip()
        g = grx.match(u)
        if g:
            L = g.group(1).strip("'΄’")
            cur = chr(ord("A") + GROUP_LETTERS.index(L)) if L in GROUP_LETTERS else L
            continue
        if re.search(r"ΤΕΛΙΚΗ ΦΑΣΗ|ΗΜΙΤΕΛΙΚ|ΤΕΛΙΚΟΣ|ΤΕΛΙΚΟΙ|PLAY", u) and not mrx.search(u):
            cur = "?"
            continue
        d = drx.search(u)
        if d and MONTHS.get(d.group(2)):
            date = (MONTHS[d.group(2)], int(d.group(1)))
            u = u[d.end():].strip()
        m = mrx.search(u)
        if not m or not date:
            continue
        try:
            h, a = teams.code(m.group(3)), teams.code(m.group(4))
        except ValueError:
            continue
        sc = "%s-%s" % (m.group(5), m.group(6)) if m.group(5) else "-"
        groups.setdefault(cur, []).append(("%02d%02d" % date, "%02d%02d" % (int(m.group(1)), int(m.group(2))), h, a, sc))
    return groups


def build_cat(cid, sub, teams):
    src = fetch(BASE + str(sub))
    lines = lines_of(src)
    groups = parse(lines, teams)
    allm = [m for k in groups for m in groups[k]]  # με τη σειρά που εμφανίζονται στη σελίδα
    # Στον όμιλο παίζουν όλες οι ομάδες μεταξύ τους δύο φορές. Άρα ζευγάρια που παίζουν ≥2 φορές = ίδιος όμιλος.
    cnt = {}
    for _, _, h, a, _ in allm:
        k = frozenset((h, a))
        cnt[k] = cnt.get(k, 0) + 1
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for _, _, h, a, _ in allm:
        find(h), find(a)
    for k, n in cnt.items():
        if n >= 2:
            h, a = tuple(k)
            parent[find(h)] = find(a)
    order, comp = [], {}
    for _, _, h, a, _ in allm:
        for t in (h, a):
            r = find(t)
            if r not in comp:
                comp[r] = []
                order.append(r)
            if t not in comp[r]:
                comp[r].append(t)
    G = {}
    for i, r in enumerate(order):
        G[chr(ord("A") + i)] = " ".join(comp[r])
    M = "|".join(" ".join(x) for x in allm)
    return {"G": G, "M": M}, len(allm), src


def check_groups(cid, data):
    """Αν οι όμιλοι δεν βγαίνουν λογικοί, δεν αλλάζουμε τίποτα."""
    G = data["G"]
    if not (2 <= len(G) <= 8):
        return "%s: ύποπτος αριθμός ομίλων (%d)" % (cid, len(G))
    for k, v in G.items():
        n = len(v.split())
        if not (3 <= n <= 9):
            return "%s: ύποπτο μέγεθος ομίλου %s (%d ομάδες)" % (cid, k, n)
    if not any("pan" in v.split() for v in G.values()):
        return "%s: δεν βρέθηκε το Πάνθεον σε κανέναν όμιλο" % cid
    return None


def main():
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf8"))
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) + datetime.timedelta(hours=2)  # ώρα Ελλάδας (προσεγγιστικά)
    prev = json.load(open(OUT, encoding="utf8")) if os.path.exists(OUT) else {}
    out = dict(prev)
    out["checked"] = now.strftime("%d/%m/%Y")
    out["season_start"] = cfg["season_start"]
    season = cfg.get("seasons", {}).get(str(cfg["season_start"]), {})
    out["pen"] = season.get("penalties", {})
    out["ko"] = season.get("ko", {})
    # Απρίλιος–Αύγουστος: καμία ανάγνωση, μόνο σημείο ζωής
    if now.month in (4, 5, 6, 7, 8) and not os.environ.get("FORCE"):
        log("Εκτός περιόδου πρωταθλημάτων, δεν διαβάζω την ΕΣΠΕΜ.")
        json.dump(out, open(OUT, "w", encoding="utf8"), ensure_ascii=False, indent=1)
        return 0
    teams = Teams(os.path.join(ROOT, "teams.json"))
    cats, bad = {}, []
    os.makedirs(os.path.join(ROOT, "debug"), exist_ok=True)
    for cid, c in cfg["cats"].items():
        try:
            data, total, src = build_cat(cid, c["sc"], teams)
        except Exception as e:
            bad.append("%s: %s" % (cid, e))
            continue
        old = prev.get("cats", {}).get(cid)
        old_n = len([x for x in old["M"].replace("\n", "|").split("|") if x.strip()]) if old else 0
        log("%s: %d αγώνες (πριν: %d), όμιλοι: %s" % (cid, total, old_n, ",".join(data["G"])))
        open(os.path.join(ROOT, "debug", "%s.html" % cid), "w", encoding="utf8").write(src)
        why = check_groups(cid, data)
        if why:
            bad.append(why)
            continue
        if total == 0 or (old_n and total < old_n * 0.6):
            bad.append("%s: ύποπτα λίγοι αγώνες (%d αντί για %d)" % (cid, total, old_n))
            continue
        cats[cid] = data
    for cid, v in cats.items():
        out.setdefault("cats", {})[cid] = v
    out["names"] = {c: v["name"] for c, v in teams.t.items()}
    out["town"] = {c: v["town"] for c, v in teams.t.items()}
    if teams.new:
        log("ΝΕΕΣ ΟΜΑΔΕΣ (ελέγξτε το teams.json):", teams.new)
    if cats:
        out["fetched"] = now.strftime("%d/%m/%Y")
    json.dump(out, open(OUT, "w", encoding="utf8"), ensure_ascii=False, indent=1)
    json.dump(teams.t, open(os.path.join(ROOT, "teams.json"), "w", encoding="utf8"), ensure_ascii=False, indent=1)
    if bad:
        log("ΠΡΟΒΛΗΜΑΤΑ:", *bad, sep="\n- ")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
