import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import make_fixture

SCRIPT = str(Path(__file__).with_name("make_fixture.py"))


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.pdf = str(Path(folder.name) / "Methods.pdf")
        done = subprocess.run([sys.executable, SCRIPT, cls.pdf, "--links"], capture_output=True,
                              text=True, check=True)
        cls.links = json.loads(done.stdout)
        cls.data = Path(cls.pdf).read_bytes()

    def text(self, page, *options):
        return subprocess.run(["pdftotext", *options, "-f", str(page), "-l", str(page), self.pdf,
                               "-"], capture_output=True, text=True, check=True).stdout

    def test_every_run_writes_the_same_bytes(self):
        self.assertEqual(make_fixture.build()[0], self.data)

    def test_xref_points_at_the_objects(self):
        start = int(self.data.rsplit(b"startxref\n", 1)[1].split()[0])
        self.assertTrue(self.data[start:].startswith(b"xref\n0 "))
        offsets = re.findall(rb"(\d{10}) 00000 n ", self.data[start:])
        self.assertGreater(len(offsets), 168)
        for number, offset in enumerate(offsets, 1):
            self.assertTrue(self.data[int(offset):].startswith(b"%d 0 obj\n" % number))

    def test_stream_lengths(self):
        for length, stream in re.findall(rb"/Length (\d+)>>stream\n(.*?)\nendstream", self.data,
                                         re.DOTALL):
            self.assertEqual(int(length), len(stream))

    @unittest.skipUnless(shutil.which("pdfinfo"), "needs pdfinfo")
    def test_pages(self):
        done = subprocess.run(["pdfinfo", "-f", "1", "-l", "84", self.pdf], capture_output=True,
                              text=True, check=True, env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"})
        self.assertEqual(done.stderr, "")
        self.assertRegex(done.stdout, r"Pages: +84\n")
        sizes = re.findall(r"Page +(\d+) size: +(\d+) x (\d+)", done.stdout)
        self.assertEqual([page for page, wide, high in sizes if int(wide) > int(high)], ["66"])
        self.assertEqual(re.findall(r"Page +(\d+) rot: +90", done.stdout), ["70"])

    @unittest.skipUnless(shutil.which("pdftotext"), "needs pdftotext")
    def test_text(self):
        for page in (1, 12, 28, 66, 70, 84):
            self.assertIn(str(page), self.text(page).split())
        self.assertIn(make_fixture.SENTENCE, self.text(12))
        self.assertIn("Figure 4. Change", self.text(28))
        self.assertIn("\n".join(make_fixture.BROKEN_PHRASE), self.text(14))
        for line in make_fixture.ACCENTS:
            self.assertIn(line, self.text(16))
        self.assertIn("[17] Author 17", self.text(82))

    @unittest.skipUnless(shutil.which("pdftotext"), "needs pdftotext")
    def test_links_cover_their_text(self):
        self.assertEqual([(l["text"], l["page"], l["target_page"]) for l in self.links],
                         [("Figure 4", 12, 28), ("[17]", 12, 82)])
        words = re.findall(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">'
                           r"(Figure|\[17\]\.)<", self.text(12, "-bbox"))
        self.assertEqual(len(words), 2)
        for link, (left, top, _, bottom, _) in zip(self.links, words):
            self.assertAlmostEqual(link["x"], float(left), delta=1)
            middle = link["y"] + link["height"] / 2
            self.assertTrue(float(top) < middle < float(bottom))

    @unittest.skipUnless(shutil.which("mutool"), "needs mutool")
    def test_outline(self):
        done = subprocess.run(["mutool", "show", self.pdf, "outline"], capture_output=True,
                              text=True, check=True)
        self.assertEqual(done.stderr, "")
        found = re.findall(r'\t+"(.+)"\t#page=(\d+)', done.stdout)
        self.assertEqual(found, [(title, str(page)) for title, page
                                 in make_fixture.headings(make_fixture.OUTLINE)])


if __name__ == "__main__":
    unittest.main()
