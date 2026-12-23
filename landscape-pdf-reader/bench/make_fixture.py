#!/usr/bin/env python3
"""Write Methods.pdf, the 84-page example paper of the plan. The bytes never change.

python3 bench/make_fixture.py Methods.pdf [--links]
"""
import argparse
import json
import math
import unicodedata
from pathlib import Path

PAGES = 84
A4 = (595, 842)
MARGIN = 72
SIZE, LEADING = 11, 16
TEXT_PAGE, FIGURE_PAGE, REFERENCES_PAGE, CITED_PAGE = 12, 28, 80, 82
BROKEN_PAGE, ACCENT_PAGE, LANDSCAPE_PAGE, ROTATED_PAGE = 14, 16, 66, 70
SENTENCE = "The samples were collected at three sites during the same season."
BROKEN_PHRASE = ("seasonal concentration", "gradient estimate")
ACCENTS = ("The team met in São Paulo, Zürich and Málaga.",
           "A naïve reading of the résumé would miss the café by the Fjærå road.",
           "Coração, ação e reação: três palavras em português.")
CITED = 17  # number of the bibliography entry cited on page 12

# Title, page, children
OUTLINE = [
    ("1 Introduction", 2, []),
    ("2 Methods", 8, [
        ("2.1 Study area", 8, []),
        ("2.2 Sampling", TEXT_PAGE, []),
        ("2.3 Laboratory analysis", 16, [
            ("2.3.1 Calibration", 17, []),
            ("2.3.2 Quality control", 19, []),
        ]),
    ]),
    ("3 Results", 22, [
        ("3.1 Concentration over time", 26, []),
        ("3.2 Comparison of sites", 40, []),
    ]),
    ("Appendix", 62, [
        ("A Site descriptions", 62, []),
        ("B Wide tables", LANDSCAPE_PAGE, []),
    ]),
    ("References", REFERENCES_PAGE, []),
]

FILLER = [
    "Water was filtered within two hours and stored in the dark.",
    "Each bottle carried a code that hid its origin from the analyst.",
    "The river carries less sediment in the dry months.",
    "Blank measurements stayed below the detection limit.",
    "We repeated every tenth measurement on a second instrument.",
    "Rainfall was recorded at the nearest weather station.",
    "The upper site lies in a forest with little farming.",
    "Values are given as means with their standard errors.",
    "Two bottles broke during transport and were left out.",
    "The lower site receives runoff from nearby fields.",
    "Field notes describe the colour and the smell of the water.",
    "The model treats each site as a separate group.",
    "Temperature changed by less than two degrees during a visit.",
    "A single operator prepared all of the standards.",
    "The instrument was cleaned with dilute acid between runs.",
    "These numbers agree with earlier surveys of the basin.",
    "Outliers were kept unless the notes explained them.",
]

# Advance widths of Helvetica for the characters 32 to 126, in thousandths.
WIDTHS = [int(n) for n in """
278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278
556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556
1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778
667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556
333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556
556 556 333 500 278 556 500 722 500 500 500 334 260 334 584""".split()]


def width(text, size):
    # An accented letter is as wide as its base letter. That is close enough here.
    plain = unicodedata.normalize("NFD", text).encode("ascii", "ignore")
    return sum(WIDTHS[c - 32] for c in plain) * size / 1000


def wrap(words, limit):
    lines, line = [], ""
    for word in words:
        longer = f"{line} {word}".strip()
        if line and width(longer, SIZE) > limit:
            lines.append(line)
            line = word
        else:
            line = longer
    return [*lines, line]


class Page:
    """Drawing commands. All coordinates are points from the top left of the shown page."""

    def __init__(self, number, size=A4, rotate=0):
        self.number, self.size, self.rotate = number, size, rotate
        self.ops, self.links = [], []
        self.y = 150
        if rotate == 90:
            self.ops.append(f"0 1 -1 0 {size[1]} 0 cm")
        self.text(MARGIN, 60, "Methods", 9)
        label = str(number)
        self.text(size[0] - MARGIN - width(label, 60), 88, label, 60, "F2")
        self.text(MARGIN, size[1] - 40, f"Page {number} of {PAGES}", 9)

    def text(self, x, y, text, size=SIZE, font="F1", color="0 0 0"):
        for char in "\\()":
            text = text.replace(char, "\\" + char)
        self.ops.append(f"BT {color} rg /{font} {size} Tf {x:.2f} {self.size[1] - y:.2f} Td "
                        f"({text}) Tj ET")

    def path(self, points, color, line=1.0, close=False):
        steps = " ".join(f"{x:.2f} {self.size[1] - y:.2f} {'l' if i else 'm'}"
                         for i, (x, y) in enumerate(points))
        self.ops.append(f"{color} RG {line} w {steps} {'s' if close else 'S'}")

    def lines(self, lines, size=SIZE, font="F1"):
        for line in lines:
            self.text(MARGIN, self.y, line, size, font)
            self.y += LEADING

    def heading(self, text):
        self.text(MARGIN, self.y, text, 16, "F2")
        self.y += 28

    def filler(self, bottom=None):
        """Fill the page with paragraphs that depend only on the page number."""
        bottom = bottom or self.size[1] - 80
        start = 0
        while True:
            picked = [FILLER[(self.number * 5 + start + i * 3) % len(FILLER)] for i in range(5)]
            lines = wrap(" ".join(picked).split(), self.size[0] - 2 * MARGIN)
            if self.y + len(lines) * LEADING > bottom:
                return
            self.lines(lines)
            self.y += 10
            start += 7

    def linked_line(self, before, label, after, page, top):
        """Write one line of text in which only the label is a link."""
        x = MARGIN + width(before, SIZE)
        wide = width(label, SIZE)
        self.text(MARGIN, self.y, before)
        self.text(x, self.y, label, color="0 0 0.8")
        self.text(x + wide, self.y, after)
        self.links.append({"text": label, "page": self.number,
                           "x": round(x, 2), "y": round(self.y - 0.8 * SIZE, 2),
                           "width": round(wide, 2), "height": SIZE,
                           "target_page": page, "target_y": top})
        self.y += LEADING


def draw_figure(page):
    left, top, right, bottom = MARGIN, 150, page.size[0] - MARGIN, 470
    page.path([(left, top), (right, top), (right, bottom), (left, bottom)], "0 0 0", 2, True)
    x0, y0, x1, y1 = left + 50, bottom - 50, right - 20, top + 20
    for step in range(1, 6):
        y = y0 + (y1 - y0) * step / 5
        page.path([(x0, y), (x1, y)], "0.8 0.8 0.8", 0.5)
        page.text(x0 - 22, y + 3, str(step * 10), 9)
    page.path([(x0, y1), (x0, y0), (x1, y0)], "0 0 0", 1.5)
    for month in range(13):
        x = x0 + (x1 - x0) * month / 12
        page.path([(x, y0), (x, y0 + 5)], "0 0 0")
        page.text(x - 3, y0 + 17, str(month), 9)
    page.text((x0 + x1) / 2 - 40, bottom - 14, "Time in months", 10)
    page.text(left + 8, top + 14, "Concentration", 10)
    colors = ("0.84 0.15 0.16", "0.12 0.47 0.71", "0.17 0.63 0.17")
    for site, color in enumerate(colors):
        points = [(x0 + (x1 - x0) * month / 12,
                   y0 + (y1 - y0) * (0.25 + 0.2 * site + 0.18 * math.sin(month / 2 + site)))
                  for month in range(13)]
        page.path(points, color, 3)
        for x, y in points:
            page.path([(x - 4, y - 4), (x + 4, y - 4), (x + 4, y + 4), (x - 4, y + 4)],
                      color, 1.5, True)
        page.text((x0 + x1) / 2, y1 + 14 + 14 * site, f"Site {'ABC'[site]}", 10, "F2", color)
    page.y = bottom + 24
    page.lines(["Figure 4. Change in concentration over time at the three sites."], font="F2")
    page.y += 10


def draw_table(page):
    page.lines(["Table B. Monthly values in milligrams per litre."], font="F2")
    page.y += 6
    for row in range(16):
        for column in range(13):
            value = (f"M{column}" if column else "Site") if row == 0 else (
                f"{(row * 37 + column * 11 + page.number) % 90 + 10}" if column else f"S{row}")
            page.text(MARGIN + column * 52, page.y, value, SIZE, "F1" if row else "F2")
        page.y += LEADING + 4


def headings(items):
    for title, page, children in items:
        yield title, page
        yield from headings(children)


def entry_y(index):
    return 200 + index * 40


def build_page(number):
    size = (A4[1], A4[0]) if number in (LANDSCAPE_PAGE, ROTATED_PAGE) else A4
    page = Page(number, size, 90 if number == ROTATED_PAGE else 0)
    if number == 1:
        page.text(MARGIN, 220, "Methods", 40, "F2")
        page.y = 260
        page.lines(["Concentration in river water at three sites", "An example paper for tests"])
        page.y += 30
        page.heading("Abstract")
    for title, start in headings(OUTLINE):
        if start == number:
            page.heading(title)
    if number == TEXT_PAGE:
        page.lines([SENTENCE])
        page.linked_line("", "Figure 4", " shows the change in concentration over time.",
                         FIGURE_PAGE, 140)
        page.linked_line("The bottles followed the protocol of an earlier survey ", f"[{CITED}]",
                         ".", CITED_PAGE, entry_y(CITED - 14) - 20)
        page.y += 10
    elif number == BROKEN_PAGE:
        page.lines([f"The analysis then used the {BROKEN_PHRASE[0]}",
                    f"{BROKEN_PHRASE[1]} for every visit to the river."])
        page.y += 10
    elif number == ACCENT_PAGE:
        page.lines(ACCENTS)
        page.y += 10
    elif number == FIGURE_PAGE:
        draw_figure(page)
    elif number in (LANDSCAPE_PAGE, ROTATED_PAGE):
        draw_table(page)
        return page
    if number >= REFERENCES_PAGE:
        # Entries 1 to 6 on page 80, 7 to 13 on page 81, 14 to 20 on page 82 and so on.
        first = max(1, (number - REFERENCES_PAGE) * 7)
        for index, entry in enumerate(range(first, (number - REFERENCES_PAGE + 1) * 7)):
            page.text(MARGIN, entry_y(index), f"[{entry}] Author {entry} and others. "
                      f"River survey number {entry}. Journal of Examples, {1980 + entry}.")
    else:
        page.filler()
    return page


def literal(text):
    return "<" + (b"\xfe\xff" + text.encode("utf-16-be")).hex() + ">"


def build():
    pages = [build_page(number) for number in range(1, PAGES + 1)]
    objects = [None] * 5  # catalog, page tree, two fonts, information

    def add(content):
        objects.append(content)
        return len(objects)

    def page_ref(number):
        return f"{6 + (number - 1) * 2} 0 R"

    objects += [None] * (2 * PAGES)
    heights = {page.number: page.size[1] for page in pages}

    def destination(number, y):
        return f"[{page_ref(number)}/XYZ 0 {heights[number] - y} null]"

    for page in pages:
        notes = [add(f"<</Type/Annot/Subtype/Link/Border[0 0 0]/Rect["
                     f"{link['x']:.2f} {page.size[1] - link['y'] - link['height']:.2f} "
                     f"{link['x'] + link['width']:.2f} {page.size[1] - link['y']:.2f}]"
                     f"/Dest{destination(link['target_page'], link['target_y'])}>>")
                 for link in page.links]
        slot = 5 + (page.number - 1) * 2
        wide, high = page.size[::-1] if page.rotate else page.size
        rotate = f"/Rotate {page.rotate}" if page.rotate else ""
        links = "/Annots[" + " ".join(f"{n} 0 R" for n in notes) + "]" if notes else ""
        objects[slot] = (f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {wide} {high}]{rotate}"
                         f"/Resources<</Font<</F1 3 0 R/F2 4 0 R>>>>{links}"
                         f"/Contents {slot + 2} 0 R>>")
        stream = "\n".join(page.ops)
        objects[slot + 1] = f"<</Length {len(stream)}>>stream\n{stream}\nendstream"

    def outline(items, parent):
        """Add the items and return the first and last object numbers and the total count."""
        numbers = [add(None) for _ in items]
        total = len(items)
        for i, (title, page, children) in enumerate(items):
            entry = f"<</Title{literal(title)}/Parent {parent} 0 R/Dest{destination(page, 0)}"
            if i:
                entry += f"/Prev {numbers[i - 1]} 0 R"
            if i + 1 < len(items):
                entry += f"/Next {numbers[i + 1]} 0 R"
            if children:
                first, last, count = outline(children, numbers[i])
                entry += f"/First {first} 0 R/Last {last} 0 R/Count {count}"
                total += count
            objects[numbers[i] - 1] = entry + ">>"
        return numbers[0], numbers[-1], total

    root = add(None)
    first, last, count = outline(OUTLINE, root)
    objects[root - 1] = f"<</Type/Outlines/First {first} 0 R/Last {last} 0 R/Count {count}>>"
    kids = " ".join(page_ref(page.number) for page in pages)
    objects[0] = (f"<</Type/Catalog/Pages 2 0 R/Outlines {root} 0 R/Lang(en)"
                  "/PageLabels<</Nums[0<</S/D>>]>>>>")
    objects[1] = f"<</Type/Pages/Count {PAGES}/Kids[{kids}]>>"
    for slot, name in ((2, "Helvetica"), (3, "Helvetica-Bold")):
        objects[slot] = (f"<</Type/Font/Subtype/Type1/BaseFont/{name}"
                         "/Encoding/WinAnsiEncoding>>")
    objects[4] = "<</Title(Methods)/Author(Reader bench)>>"

    # Latin-1 matches WinAnsiEncoding for every character used here.
    body, offsets = "%PDF-1.4\n%\xe2\xe3\xcf\xd3\n", []
    for number, content in enumerate(objects, 1):
        offsets.append(len(body))
        body += f"{number} 0 obj\n{content}\nendobj\n"
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    document = (f"{body}xref\n0 {size}\n0000000000 65535 f \n{table}"
                f"trailer\n<</Size {size}/Root 1 0 R/Info 5 0 R>>\nstartxref\n{len(body)}\n%%EOF\n")
    return document.encode("latin-1"), [link for page in pages for link in page.links]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out")
    parser.add_argument("--links", action="store_true",
                        help="print the links as JSON, in points from the top left of the page")
    args = parser.parse_args()
    document, links = build()
    Path(args.out).write_bytes(document)
    if args.links:
        print(json.dumps(links, indent=1))


if __name__ == "__main__":
    main()
