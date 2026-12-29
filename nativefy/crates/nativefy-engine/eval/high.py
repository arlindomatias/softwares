"""Decides which rules may be High. Results are in docs/SAFE_RULES_REPORT.md.

Run in an empty folder. The texts are not stored in this repository.
  high.py plos          newer abstracts, CC BY
  high.py news          older Wikinews articles, CC BY. Slow, to respect its limits
  high.py inject SPLIT  tune or held: known errors placed into those texts
  high.py score SPLIT   after `prose us x.tsv > x.alerts` for each x.tsv

Only High findings are scored. A rule keeps High if, on `held`, the Wilson 95%
lower bound of exact repairs is at least 95% and at most one High finding per
25,000 words of published text is wrong. `score` prints all of those findings
for that reading. The simple cases in `is_unproven` were chosen on `tune`.
"""
import collections, hashlib, json, math, random, re, sys, time, urllib.parse, urllib.request

UA = {"User-Agent": "text-quality-check/0.1"}
JOURNALS = ["PLOS ONE", "PLOS Medicine", "PLOS Biology", "PLOS Computational Biology", "PLOS Genetics", "PLOS Neglected Tropical Diseases"]
MONTHS = {"tune": "[2023-07-01T00:00:00Z TO 2023-09-30T00:00:00Z]", "held": "[2023-10-01T00:00:00Z TO 2023-12-31T00:00:00Z]"}
LIMIT = 25_000

def get(url):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25))

def write(source, texts):
    for split, rows in texts.items():
        open(f"{split}.{source}", "w").write("".join(f"{i}\t{t}\n" for i, t in rows))
        print(source, split, len(rows), "texts", sum(len(t.split()) for _, t in rows), "words")

def plos():
    texts = {"tune": [], "held": []}
    for split, dates in MONTHS.items():
        for journal in JOURNALS:
            q = urllib.parse.urlencode({"q": f'journal:"{journal}" AND publication_date:{dates} AND article_type:"Research Article"', "fq": "doc_type:full", "fl": "id,abstract", "rows": 90, "wt": "json", "sort": "id asc"})
            for d in get("https://api.plos.org/search?" + q)["response"]["docs"]:
                t = re.sub(r"\s+", " ", " ".join(d.get("abstract") or [])).strip()
                if len(t) > 400:
                    texts[split].append((d["id"], t))
            time.sleep(1)
    write("plos", texts)

def news():
    texts, more, count = {"tune": [], "held": []}, {}, 0
    while count < 240:
        q = {"action": "query", "generator": "categorymembers", "gcmtitle": "Category:Published", "gcmlimit": 20, "gcmsort": "timestamp", "gcmdir": "asc", "prop": "extracts", "explaintext": 1, "exlimit": "max", "exintro": 1, "format": "json", **more}
        r = get("https://en.wikinews.org/w/api.php?" + urllib.parse.urlencode(q))
        for p in r.get("query", {}).get("pages", {}).values():
            t = p.get("extract", "").split("\n==")[0]
            t = " ".join(x.strip() for x in t.split("\n") if len(x.strip()) > 120).replace("\t", " ")
            if t:
                i = f"wn{p['pageid']}"
                texts["held" if hashlib.sha256(i.encode()).digest()[0] % 2 else "tune"].append((i, t))
                count += 1
        more = r.get("continue") or {}
        if not more:
            break
        time.sleep(8)
    write("news", texts)

# (rule, what to find, what the group "x" becomes)
ERRORS = [
    ("RepeatedWords", r"(?<= )(?P<x>[a-z]{2,})(?= [a-z])", lambda x: f"{x} {x}"),
    ("Spaces", r"(?<=[a-z,;])(?P<x> )(?=[a-z])", lambda x: "  "),
    ("CommaFixes", r"(?<=[a-z]{2})(?P<x>, )(?=[a-z])", lambda x: " , "),
    ("AnA", r"(?<= )(?P<x>an?)(?= [a-z])", lambda x: "a" if x == "an" else "an"),
]

def inject(split):
    both = open(f"{split}.plos").read() + open(f"{split}.news").read()
    open(f"{split}.published.tsv", "w").write(both)
    rows = [l.split("\t", 1) for l in both.splitlines()]
    for rule, pattern, spoil in ERRORS:
        rnd, out, key = random.Random(11), [], []
        for i, t in rows:
            found, pick = list(re.finditer(pattern, t)), []
            rnd.shuffle(found)
            for m in found:
                if len(pick) < 2 and all(abs(m.start("x") - p.start("x")) > 80 for p in pick):
                    pick.append(m)
            made, at = "", 0
            for m in sorted(pick, key=lambda m: m.start("x")):
                made += t[at:m.start("x")]
                bad = spoil(m["x"])
                key.append((i, len(made.encode()), len(bad.encode()), m["x"]))
                made, at = made + bad, m.end("x")
            if pick:
                out.append(f"{i}\t{made}{t[at:]}\n")
        open(f"{split}.{rule}.tsv", "w").write("".join(out))
        json.dump(key, open(f"{split}.{rule}.key", "w"))
        print(rule, len(key))

def alerts(path):
    return [l.rstrip("\n").split("\t") for l in open(path)]

def lower(good, n, z=1.96):
    if not n:
        return 0.0
    p = good / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)

def score(split):
    published = [a for a in alerts(f"{split}.published.alerts") if a[7] == "High"]
    rows = dict(l.rstrip("\n").split("\t", 1) for l in open(f"{split}.published.tsv"))
    words = sum(len(t.split()) for t in rows.values())
    print(f"Words of published text: {words:,}\n")
    print("| Rule | Injected | High findings on them | Exact first repair | Lower bound | High findings on published text |")
    print("|---|---:|---:|---:|---:|---:|")
    for rule, *_ in ERRORS:
        texts = dict(l.rstrip("\n").split("\t", 1) for l in open(f"{split}.{rule}.tsv"))
        by = collections.defaultdict(list)
        for a in alerts(f"{split}.{rule}.alerts"):
            if a[1] == rule and a[7] == "High":
                by[a[0]].append(a)
        key, hit, exact = json.load(open(f"{split}.{rule}.key")), 0, 0
        for i, p, n, good in key:
            source = texts[i].encode()
            right = source[:p] + good.encode() + source[p + n:]
            for a in by[i]:
                s, e = int(a[2]), int(a[3])
                if s < p + n and p < e:
                    hit += 1
                    fixed = source[:s] + a[5].split("|")[0].encode() + source[e:]
                    exact += fixed == right
                    if fixed != right:
                        print("wrong repair", rule, source[s - 20:e + 20], a[5], file=sys.stderr)
                    break
        noise = sum(a[1] == rule for a in published)
        print(f"| {rule} | {len(key):,} | {hit:,} | {exact:,} | {100 * lower(exact, hit):.1f}% | {noise} |")
    print("\nHigh findings on published text:\n")
    for a in published:
        source = rows[a[0]].encode()
        show = lambda s, e: source[s:e].decode(errors="ignore")
        s, e = int(a[2]), int(a[3])
        print(f"- {a[1]}: `{show(max(0, s - 25), s)}[{a[4]}]{show(e, e + 25)}`")

{"plos": plos, "news": news, "inject": lambda: inject(sys.argv[2]), "score": lambda: score(sys.argv[2])}[sys.argv[1]]()
