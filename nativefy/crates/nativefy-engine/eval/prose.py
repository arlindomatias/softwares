"""Builds and scores the real prose sets of docs/PROSE_REPORT.md.

Run in an empty folder. The texts are not stored in this repository.
  prose.py fetch          PLOS abstracts and Wikinews articles, both CC BY
  prose.py fresh          other PLOS abstracts, February to May 2024
  prose.py build          split by source and insert real misspellings
  prose.py score DIALECT  after `prose DIALECT x.held.tsv > x.held.DIALECT.new`
                          for x in plos, news and inj
"""
import collections, hashlib, json, random, re, sys, time, urllib.parse, urllib.request

UA={"User-Agent":"text-quality-check/0.1"}
def get(u): return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=25))
def plos(start="2023-03-01", end="2023-06-30"):
    out=[]
    for j in ["PLOS ONE","PLOS Medicine","PLOS Biology","PLOS Computational Biology","PLOS Genetics","PLOS Neglected Tropical Diseases"]:
        q=urllib.parse.urlencode({"q":f'journal:"{j}" AND publication_date:[{start}T00:00:00Z TO {end}T00:00:00Z] AND article_type:"Research Article"',"fq":"doc_type:full","fl":"id,abstract","rows":70,"wt":"json","sort":"id asc"})
        for d in get("https://api.plos.org/search?"+q)["response"]["docs"]:
            t=re.sub(r"\s+"," "," ".join(d.get("abstract") or [])).strip()
            if len(t)>400: out.append((d["id"],t))
        time.sleep(1)
    return out
def news():
    out=[];c={}
    while len(out)<160:
        q={"action":"query","generator":"categorymembers","gcmtitle":"Category:Published","gcmlimit":20,"gcmsort":"timestamp","gcmdir":"desc","prop":"extracts","explaintext":1,"exlimit":"max","exintro":1,"format":"json",**c}
        r=get("https://en.wikinews.org/w/api.php?"+urllib.parse.urlencode(q))
        for p in r.get("query",{}).get("pages",{}).values():
            t=p.get("extract","").split("\n==")[0]
            ps=[x.strip() for x in t.split("\n") if len(x.strip())>120]
            if ps: out.append((f"wn{p['pageid']}"," ".join(ps)))
        c=r.get("continue") or {}
        if not c: break
        time.sleep(6)
    return out

MISSPELLINGS = "https://en.wikipedia.org/w/index.php?title=Wikipedia:Lists_of_common_misspellings/For_machines&action=raw"
def fetch():
    for n, f in (("plos", plos), ("news", news)):
        open(n + ".tsv", "w").write("".join(f"{i}\t{t}\n" for i, t in f()))
    r = urllib.request.Request(MISSPELLINGS, headers=UA)
    open("miss.txt", "wb").write(urllib.request.urlopen(r, timeout=25).read())
def fresh():
    open("fresh.tsv", "w").write("".join(f"{i}\t{t}\n" for i, t in plos("2024-02-01", "2024-05-31")))
def build():
    for n in ("plos", "news"):
        L=open(n+".tsv").read().splitlines(); a=[];b=[]
        for l in L: (a if hashlib.sha256(l.split("\t")[0].encode()).digest()[0]%2 else b).append(l)
        for s,x in (("tune",a),("held",b)): open(f"{n}.{s}.tsv","w").write("\n".join(x)+"\n"); print(n,s,len(x),sum(len(l.split())-1 for l in x),"words")
    # Real misspellings placed into real prose. Tuning and held-out use different pairs.
    pairs={}
    for l in open("miss.txt",encoding="utf8"):
        m=re.match(r"\s*([a-z]+)->([a-z]+)\s*(</pre>)?$",l.strip())
        if m: pairs.setdefault(m[2],[]).append(m[1])
    for split in ("tune","held"):
        P={}
        for g,b in pairs.items():
            b=[x for x in b if (hashlib.sha256(x.encode()).digest()[0]%2==1)==(split=="tune")]
            if b: P[g]=b
        rnd=random.Random(7); out=[];key=[];used={}
        for src in ("plos","news"):
            for l in open(f"{src}.{split}.tsv"):
                i,t=l.rstrip("\n").split("\t",1)
                c=[m for m in re.finditer(r"[a-z]{4,}",t) if m[0] in P and used.get(m[0],0)<4 and not re.match(r"[\w-]",t[m.end():m.end()+1] or " ") and not re.match(r"[\w-]",t[max(0,m.start()-1):m.start()] or " ")]
                rnd.shuffle(c); pick=[]
                for m in c:
                    if len(pick)<6 and all(abs(m.start()-p[0].start())>60 for p in pick): pick.append((m,rnd.choice(P[m[0]]))); used[m[0]]=used.get(m[0],0)+1
                s="";at=0
                for m,b in sorted(pick,key=lambda p:p[0].start()):
                    s+=t[at:m.start()]; key.append((i,len(s.encode()),b,m[0])); s+=b; at=m.end()
                out.append(f"{i}\t{s+t[at:]}")
        open(f"inj.{split}.tsv","w").write("\n".join(out)+"\n"); open(f"inj.{split}.key","w").write("".join("\t".join(map(str,k))+"\n" for k in key)); print(split,len(key),"injected",len({k[2] for k in key}),"distinct")
def score(d):
    for n in ("plos", "news"):
        words = sum(len(l.split()) - 1 for l in open(n + ".held.tsv"))
        alerts = [l.rstrip("\n").split("\t") for l in open(f"{n}.held.{d}.new")]
        regional = sum(a[6].startswith("Regional") for a in alerts)
        print(n, words, "words;", len(alerts), "alerts;", regional, "regional;", collections.Counter(a[1] for a in alerts).most_common())
    found = {}
    for l in open(f"inj.held.{d}.new"):
        a = l.rstrip("\n").split("\t"); found.setdefault(a[0], []).append(a)
    total = hit = first = five = 0
    for l in open("inj.held.key"):
        i, p, b, g = l.rstrip("\n").split("\t"); p = int(p); total += 1
        f = [a for a in found.get(i, []) if int(a[2]) < p + len(b) and p < int(a[3])]
        if f: hit += 1; new = f[0][5].split("|"); first += new[0] == g; five += g in new
    print("typos", total, "found", hit, "first", first, "in five", five)
{"fetch": fetch, "fresh": fresh, "build": build, "score": lambda: score(sys.argv[2])}[sys.argv[1]]()
