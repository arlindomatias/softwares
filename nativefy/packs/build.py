"""Builds the Biomedical Core pack. See docs/BIOMEDICAL_PACK.md.

  cargo run --release -p nativefy-engine --example words > known.tsv
  python3 packs/build.py known.tsv LRAGR desc2027.xml packs/biomedical-core OUT_DIR

The folder holds words added and dropped by review. OUT_DIR gets the pack and quarantine.tsv, the risky words left out.
"""

import re
import sys
import xml.etree.ElementTree as ET

LETTERS = "abcdefghijklmnopqrstuvwxyz"
WORD = re.compile(r"[A-Za-z][a-z]+")
MIN_LENGTH = 5
# American and British forms of one word.
REGIONS = [("ae", "e"), ("oe", "e"), ("our", "or"), ("is", "iz"), ("ys", "yz"),
           ("ll", "l"), ("tre", "ter"), ("ph", "f"), ("ogue", "og")]


def near(word):
    """Every string one typo away."""
    cuts = [(word[:i], word[i:]) for i in range(len(word) + 1)]
    out = {a + b[1:] for a, b in cuts if b}
    out |= {a + b[1] + b[0] + b[2:] for a, b in cuts if len(b) > 1}
    out |= {a + c + b[1:] for a, b in cuts if b for c in LETTERS}
    out |= {a + c + b for a, b in cuts for c in LETTERS}
    out.discard(word)
    return out


def neutral(word):
    for british, american in REGIONS:
        word = word.replace(british, american)
    return word


def lexicon(path):
    """Words of whole entries, the parts of longer ones, and spelling variants."""
    whole, parts, variants = set(), set(), set()
    for line in open(path, encoding="utf8"):
        _, form, _, _, base, citation = line.split("|")[:6]
        words = re.split("[ -]", form)
        for word in words:
            if WORD.fullmatch(word):
                if base != citation and neutral(base) != neutral(citation):
                    variants.add(word)
                else:
                    (whole if len(words) == 1 else parts).add(word)
    return whole, parts, variants


def same(one, other):
    """A plural, or the other regional form."""
    return one == other + "s" or other == one + "s" or neutral(one) == neutral(other)


def mesh(path):
    words = set()
    for _, element in ET.iterparse(path):
        if element.tag == "Term":
            # Inverted terms, such as "Anemia, Aplastic", capitalize each word.
            for word in re.split(r"[^A-Za-z]+", element.findtext("String")):
                words.add(word.lower())
        if element.tag == "DescriptorRecord":
            element.clear()
    return words


def main(known_path, lexicon_path, mesh_path, review, out):
    exact = {line.split("\t")[0] for line in open(known_path, encoding="utf8")}
    known = {word.lower() for word in exact}
    whole, parts, variants = lexicon(lexicon_path)
    second = mesh(mesh_path)
    reviewed = set(open(f"{review}/reviewed.txt", encoding="utf8").read().split())
    dropped = set(open(f"{review}/dropped.txt", encoding="utf8").read().split())
    pack, quarantine = {word for word in reviewed if not exact & {word, word.lower()}}, []
    for word in sorted(whole | parts | variants):
        lower = word.lower()
        if len(word) < MIN_LENGTH or exact & {word, lower} or word in pack or word in dropped:
            continue
        # A name counts only where no lowercase entry exists.
        if word != lower and lower in whole:
            continue
        around = near(lower)
        if lower in second:
            pack.add(word)
        elif around & known:
            quarantine.append((word, "known", min(around & known)))
        elif doubted := [term for term in around & second if not same(lower, term)]:
            quarantine.append((word, "term", min(doubted)))
        elif word in variants and word not in whole:
            quarantine.append((word, "variant", ""))
        else:
            pack.add(word)
    with open(f"{out}/biomedical-core.txt", "w", encoding="utf8", newline="\n") as file:
        file.writelines(word + "\n" for word in sorted(pack))
    with open(f"{out}/quarantine.tsv", "w", encoding="utf8", newline="\n") as file:
        file.writelines("\t".join(row) + "\n" for row in quarantine)
    print(len(pack), "words;", len(quarantine), "in quarantine")


main(*sys.argv[1:])
