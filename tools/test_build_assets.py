"""Behaviour of the README image build.  Run:  python -m unittest discover -s tools"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build_assets
import check_assets


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.built = build_assets.assets()

    def test_every_image_passes_the_readme_checks(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, svg in self.built.items():
                path = Path(folder) / f"{name}.svg"
                path.write_text(svg, encoding="utf-8")
                self.assertEqual(check_assets.svg_problems(path), [], name)

    def test_the_figures_shown_are_the_ones_in_the_content(self):
        for _, big, unit, *_ in build_assets.FIGURES:
            self.assertIn(f">{big}<", self.built["figures"].replace("&lt;", "<"))
            self.assertIn(f">{unit}<", self.built["figures"])

    def test_the_readme_describes_the_lsnb_card_as_it_is_drawn(self):
        description = build_assets.CARD_TITLES["lsnb"]
        for big, _ in build_assets.LSNB_STATS:
            self.assertIn(big.replace("/", " of "), description)
        self.assertIn(f'alt="{description}"', check_assets.README.read_text(encoding="utf-8"))

    def test_only_the_fonts_an_image_uses_are_embedded(self):
        self.assertIn("font-family:IS", self.built["hero"])
        self.assertNotIn("font-family:IS", self.built["btn-cv"])

    def test_main_writes_one_file_per_image(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(build_assets, "OUT", Path(folder)):
            with mock.patch.object(build_assets, "ROOT", Path(folder)), mock.patch("builtins.print"):
                build_assets.main()
            written = sorted(p.stem for p in Path(folder).glob("*.svg"))
        self.assertEqual(written, sorted(self.built))


class OverflowTest(unittest.TestCase):
    def test_a_text_wider_than_its_box_stops_the_build(self):
        with self.assertRaisesRegex(ValueError, "over its 50px box"):
            build_assets.text(0, 0, "Mounir DABIRE", 40, max_width=50)

    def test_a_paragraph_longer_than_allowed_stops_the_build(self):
        with self.assertRaisesRegex(ValueError, "needs .* lines, 1 allowed"):
            build_assets.paragraph(0, 0, "un texte bien trop long pour une seule ligne", 18, 120, 26, 1)

    def test_chips_wider_than_their_row_stop_the_build(self):
        with self.assertRaisesRegex(ValueError, "allowed"):
            build_assets.chip_row(0, 0, ("FastAPI", "CockroachDB", "Bedrock"), 100)

    def test_a_character_missing_from_the_font_stops_the_build(self):
        with self.assertRaisesRegex(ValueError, "no glyph"):
            build_assets.text(0, 0, "ok 中", 16)

    def test_wrapping_keeps_every_line_inside_the_width(self):
        lines = build_assets.wrap("une phrase qui doit passer sur plusieurs lignes", 18, "sg5", 150)
        self.assertGreater(len(lines), 1)
        for line in lines:
            self.assertLessEqual(build_assets.faces()["sg5"].width(line, 18), 150)


class ReadmeCheckTest(unittest.TestCase):
    def test_an_external_reference_inside_an_svg_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.svg"
            path.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><title>t</title>'
                            '<image href="https://example.com/a.png"/></svg>', encoding="utf-8")
            problems = check_assets.svg_problems(path)
        self.assertTrue(any("external reference" in p for p in problems), problems)

    def test_an_svg_without_title_or_viewbox_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bare.svg"
            path.write_text('<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>', encoding="utf-8")
            problems = check_assets.svg_problems(path)
        self.assertEqual(len(problems), 2, problems)

    def test_broken_xml_a_script_or_a_heavy_file_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            broken = Path(folder) / "broken.svg"
            broken.write_text("<svg", encoding="utf-8")
            scripted = Path(folder) / "scripted.svg"
            scripted.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><title>t</title>'
                                "<script>alert(1)</script></svg>", encoding="utf-8")
            with mock.patch.object(check_assets, "MAX_SVG_BYTES", 10):
                heavy = check_assets.svg_problems(scripted)
            self.assertIn("not well-formed", " ".join(check_assets.svg_problems(broken)))
        self.assertTrue(any("scripts never run" in p for p in heavy), heavy)
        self.assertTrue(any("over 10" in p for p in heavy), heavy)

    def test_a_readme_image_without_alt_or_missing_file_is_reported(self):
        readme = '<img src="assets/nope.svg" alt="" /> <img src="https://x.test/a.png" alt="ok" />'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "README.md"
            path.write_text(readme, encoding="utf-8")
            with mock.patch.object(check_assets, "README", path), mock.patch.object(check_assets, "ROOT", Path(folder)):
                problems = check_assets.readme_problems()
                svgs = check_assets.referenced_svgs()
        self.assertEqual(len(problems), 2, problems)
        self.assertEqual([p.name for p in svgs], ["nope.svg"])

    def test_the_title_must_come_first_and_say_something(self):
        heads = {"desc first": "<desc>hello</desc><title>t</title>", "blank title": "<title> </title>"}
        with tempfile.TemporaryDirectory() as folder:
            for case, head in heads.items():
                path = Path(folder) / "case.svg"
                path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">{head}</svg>', encoding="utf-8")
                self.assertIn("non-empty <title>", " ".join(check_assets.svg_problems(path)), case)

    def test_a_file_exactly_at_the_size_limit_is_accepted(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ok.svg"
            path.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><title>t</title></svg>', encoding="utf-8")
            with mock.patch.object(check_assets, "MAX_SVG_BYTES", path.stat().st_size):
                self.assertEqual(check_assets.svg_problems(path), [])

    def test_a_missing_readme_fails_the_check(self):
        with mock.patch.object(check_assets, "README", Path("does-not-exist.md")), mock.patch("builtins.print"):
            self.assertEqual(check_assets.main(), 1)

    def test_the_real_readme_passes(self):
        self.assertEqual(check_assets.main(), 0)


if __name__ == "__main__":
    unittest.main()
