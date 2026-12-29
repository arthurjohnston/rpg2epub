"""python3 -m unittest discover tests"""
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rpg2epub import kinds
from rpg2epub.epub import table_html, tidy_nav
from rpg2epub.games import Facts, Game, pick
from rpg2epub.games.shadowrun import Shadowrun
from rpg2epub.extract import close_words
from rpg2epub.layout import bold_date, build_table, counts_up, dated_styles, prose_columns, split_words, title_plate
from rpg2epub.textfix import Fixer, append_line, clean_char, decode_ligatures, finish_runs, join_initial, runs_text


def R(t, b=False, i=False):
    return [(t, b, i)]


class Text(unittest.TestCase):
    def setUp(self):
        self.good = Fixer(["a well-known street samurai", "the shadowrunner and another shadowrunner"])
        self.bad = Fixer(["T e ﬁ rst"] * 20)

    def test_ligatures(self):
        fix = self.bad.ligatures
        self.assertEqual(fix("T e ﬁ rst oﬀ ered"), "The first offered")
        self.assertEqual(fix("cut oﬀ the head"), "cut off the head")
        self.assertEqual(fix("more of en than not, af er dark, lef behind"), "more often than not, after dark, left behind")
        self.assertEqual(fix("the offi cial confl ict"), "the official conflict")
        self.assertEqual(fix("if you run off into it"), "if you run off into it")

    def test_healthy_books_are_left_alone(self):
        self.assertEqual(self.good.ligatures("Model T is of en route"), "Model T is of en route")

    def test_timelines(self):
        line = lambda t: types.SimpleNamespace(text=t, style=("Light", 10))
        dates = [line("2018—Chicago-based ESP"), line("2025—The Southside"), line("1958 —First oil"), line("them out.")]
        self.assertEqual(dated_styles(dates), {("Light", 10)})
        self.assertEqual(dated_styles(dates[1:]), set())
        self.assertEqual(bold_date(R("2018—Chicago")), [("2018", True, False), ("—Chicago", False, False)])

    def test_contents_numbers_count_up(self):
        self.assertTrue(counts_up([(200, y, n) for y, n in enumerate([4, 5, 6, 6, 8, 11, 17])]))
        self.assertFalse(counts_up([(200, y, n) for y, n in enumerate([4, 2, 9, 1, 6, 3, 5])]))

    def test_title_plates(self):
        box = lambda w, h: types.SimpleNamespace(width=w, height=h)
        word = lambda size, body=False: types.SimpleNamespace(size=size, body=body)
        plate = lambda b, *words: title_plate(b, words, 10, lambda f: f.body)
        self.assertTrue(plate(box(483, 199), word(36)))             # a chapter title strip
        self.assertFalse(plate(box(603, 366), word(24)))            # framed art with a title
        self.assertFalse(plate(box(500, 200), word(36), word(10, True)))
        self.assertFalse(plate(box(500, 200), word(15)))            # a small label on a drawing

    def test_hyphens(self):
        join = lambda a, b: runs_text(append_line(R(a), R(b), self.good))
        self.assertEqual(join("the commu-", "nities"), "the communities")
        self.assertEqual(join("a well-", "known face"), "a well-known face")
        self.assertEqual(join("two shadow-", "runner teams"), "two shadowrunner teams")
        self.assertEqual(join("rating 3", "is best"), "rating 3 is best")
        self.assertEqual(join("the Trans-", "Polar route"), "the Trans-Polar route")

    def test_unreadable(self):
        self.assertEqual("".join(clean_char(c) for c in "a\ufffd\x08b\ue123\uf0b7¥"), "ab•¥")

    def test_style_survives(self):
        out = finish_runs(append_line(R("Gear: ", True), R("rope"), self.good), self.good)
        self.assertEqual(out, [("Gear: ", True, False), ("rope", False, False)])


class Structure(unittest.TestCase):
    def test_talk_marker(self):
        self.assertEqual(Shadowrun.strip_comment(None, R(">>>>>[Go, Butchers!]<<<<<")), R("Go, Butchers!"))
        self.assertEqual(Shadowrun.strip_comment(None, R("> Hello")), R("Hello"))

    def test_table_columns(self):
        rows = [[(0, 30, R("Name")), (60, 100, R("Damage")), (120, 150, R("Cost"))],
                [(0, 40, R("Club")), (70, 80, R("3S")), (125, 140, R("30¥"))],
                [(0, 40, R("Fist")), (125, 140, R("0¥"))]]
        got = [[runs_text(c) for c in r] for r in build_table(rows, Fixer())]
        self.assertEqual(got, [["Name", "Damage", "Cost"], ["Club", "3S", "30¥"], ["Fist", "", "0¥"]])
        self.assertIn("<th>Damage</th>", table_html(build_table(rows, Fixer())))

    def test_nav_depth(self):
        self.assertEqual([n[0] for n in tidy_nav([(1, "", ""), (3, "", ""), (2, "", ""), (4, "", ""), (1, "", "")])], [1, 2, 2, 3, 1])


class Kinds(unittest.TestCase):
    def test_kind(self):
        self.assertEqual(kinds.kind_of(dict(pages=256, words=343, prose=1.0, single=1.0)), "novel")
        self.assertEqual(kinds.kind_of(dict(pages=12, words=196, prose=0.4, single=0.2)), "handout")
        self.assertEqual(kinds.kind_of(dict(pages=4, words=608, prose=0.0, single=0.0)), "handout")
        self.assertEqual(kinds.kind_of(dict(pages=186, words=951, prose=0.96, single=0.08)), "book")
        self.assertEqual(kinds.kind_of(dict(pages=44, words=477, prose=0.98, single=0.65)), "book")

    def test_chapter_numbers(self):
        for text, n in (("3", 3), ("THREE", 3), ("Chapter 12", 12), ("XIV", 14), ("Twenty-One", 21), ("* 7 *", 7)):
            self.assertEqual(kinds.chapter_number(text), n, text)
        for text in ("Three men", "one", "Hammer", "WIZ", "2050"):
            self.assertIsNone(kinds.chapter_number(text), text)

    def test_chapters_count_upward(self):
        text = ["1", "a", "9", "b", "2", "c", "88", "3", "d", "4", "e", "4", "f"]
        heads = kinds.novel_headings([(t, 1) for t in text])
        self.assertEqual([h[0] for _, h in sorted(heads.items())], ["Chapter 1", "Chapter 2", "Chapter 3", "Chapter 4"])

    def test_story_collection(self):
        text = [("x", 1), ("IT'S ALL DONE", 1), ("WITH MIRRORS", 1), ("by Michael A. Stackpole", 1), ("Dawn.", 1)]
        self.assertEqual(kinds.novel_headings(text), {1: ("It's All Done With Mirrors", 3, "by Michael A. Stackpole")})

    def test_running_titles(self):
        lines = [(f"{n}   Tom Dowd", n) for n in (4, 6, 8)] + [("STRIPER   9", 9), ("He ran 9", 9), ("Room 237", 9), ("He met Tom Dowd", 9)]
        self.assertEqual(kinds.running_titles(lines), {0, 1, 2, 3})


class Games(unittest.TestCase):
    def facts(self, name, fonts=(), text=""):
        return Facts(name, "", dict.fromkeys(fonts, 10), text)

    def test_editions(self):
        for name, fonts, want in (
                ("cuttingblack", ("SabonLTStd-Roman", "Amplitude-Regular"), "6th edition"),
                ("nofuture", ("FrizQuadrataStd-Regular", "UniversLTStd"), "5th edition"),
                ("26230 - Shadowrun 2050", ("FrizQuadrataStd-Regular", "Klavika-Condensed"), "4th edition"),
                ("x", ("FrizQuadrata", "AvantGarde-Book"), "3rd edition"),
                ("7206 - Neo-Anarchist's Guide", ("Times-Roman",), "1st/2nd edition"),
                ("7601 - Into the Shadows", ("Courier",), None)):
            self.assertEqual(Shadowrun(self.facts(name, fonts)).edition, want, name)

    def test_other_games_are_not_shadowrun(self):
        self.assertEqual(pick(self.facts("x", text="the dragon casts a spell " * 500)).name, "generic")
        self.assertEqual(pick(self.facts("x", text="pay 500 nuyen to Renraku in the Sixth World " * 5)).name, "shadowrun")

    def test_dnd(self):
        game = pick(self.facts("x", text="roll    a    saving    throw    or    use    a    cantrip,    proficiency    bonus " * 9))
        self.assertEqual((game.name, game.edition), ("dnd", "5th edition"))

    def test_value_with_modifier_is_one_cell(self):
        f = types.SimpleNamespace(bold=False, words=[(0, 5, "21"), (6, 9, "(+5)"), (20, 25, "9"), (26, 30, "(−1)")])
        self.assertEqual([c[2][0][0] for c in split_words([f])], ["21 (+5)", "9 (−1)"])

    def test_stacked_hyphens(self):
        self.assertEqual(finish_runs(R("3rd-\u00ad\u2010\u2010level -- ok"), Fixer(["a"])), R("3rd-level -- ok"))

    def test_plain_game_has_no_comments(self):
        self.assertFalse(Game(self.facts("x")).is_comment("> 5 successes"))


class Zines(unittest.TestCase):
    def table(self, lines, step=10, rules=()):
        """lines: (y, cells); a cell may be None. Columns are 100 apart."""
        rows = [[(100 * k, 100 * k + 60, [(c, False, False)]) for k, c in enumerate(cells) if c] for _, cells in lines]
        done = build_table(rows, Fixer([]), [y for y, _ in lines], rules)
        return [[runs_text(c) for c in r] for r in done]

    def test_gap_after_th_and_ff(self):
        fix = Fixer(["Th e end", "Th ey ran", "Th is one"])
        self.assertEqual(fix.ligatures("Th ey off er to take off the lid"), "They offer to take off the lid")
        self.assertEqual(fix.ligatures("Aft er fi ft een soft ware fl ash off -road staff ’s left over there"),
                         "After fifteen software flash off-road staff’s left over there")

    def test_columns_of_prose_are_not_a_table(self):
        def rows(*texts):
            return [[types.SimpleNamespace(text=t) for t in r] for r in texts]
        self.assertTrue(prose_columns(rows(("the end of a long line of prose", "which runs beside another one"),
                                           ("and carries on in the next line", "It never lines up with the first"))))
        self.assertFalse(prose_columns(rows(("Ares Predator", "9M", "350¥"), ("Colt Manhunter", "9M", "425¥"))))

    def test_wrapped_cells(self):
        got = self.table([(0, ("25", "swampy with occa-", "the cube like silhu-")), (11, (None, "sional hills", "ette of the port")),
                          (22, ("26", "a sea of", "egg shaped")), (33, (None, "many hills", "pods"))])
        self.assertEqual(got, [["25", "swampy with occasional hills", "the cube like silhuette of the port"],
                               ["26", "a sea of many hills", "egg shaped pods"]])

    def test_first_cell_wraps_too(self):
        got = self.table([(0, ("In Port", "Non-naval", "Support")), (10, (None, "problems.", "or foment")), (20, (None, None, "revolution.")),
                          (40, ("Fleet", "Find a", "Major")), (50, ("Action", "squadron.", "battle."))])
        self.assertEqual(got, [["In Port", "Non-naval problems.", "Support or foment revolution."],
                               ["Fleet Action", "Find a squadron.", "Major battle."]])

    def test_ruled_lines_separate_rows(self):
        got = self.table([(0, ("Street", "Good")), (10, ("Samurai", None)), (22, ("Mage", "Bad")), (34, ("Decker", "Fine"))], rules=(20, 32))
        self.assertEqual(got, [["Street Samurai", "Good"], ["Mage", "Bad"], ["Decker", "Fine"]])

    def test_empty_first_cell_can_mean_as_above(self):
        lines = [(0, ("Pistol", "Light", "5")), (10, (None, "Heavy", "6")), (20, (None, "Hold-out", "4")), (30, ("Rifle", "Sport", "7"))]
        self.assertEqual(len(self.table(lines)), 4)

    def line(self, text, thin):
        """Letters 5 wide; spaces 3 wide, or nothing where thin."""
        out, x = [], 0
        for k, c in enumerate(text):
            w = 5 if c != " " else 0 if k in thin else 3
            out.append((c, x, 0, x + w, 10, "F", 10, False, False))
            x += w
        return out

    def test_spaces_without_width(self):
        def close(text, *thin):
            return "".join(c[0] for c in close_words(self.line(text, thin), {"F"}))
        self.assertEqual(close("a gr eyish hill here", 4), "a greyish hill here")
        self.assertEqual(close("one of the hills", 6), "one of the hills")
        self.assertEqual(close("and T e hills", 5), "and T e hills")
        self.assertEqual(close("xa xb xc", 2, 5), "xa xb xc")

    def test_control_codes_become_letters(self):
        found = decode_ligatures({("A", "\U000F0015"): {"o\U000F0015", "stu\U000F0015", "di\U000F0015erent"}, ("B", "\U000F0019"): {"\U000F0019e", "\U000F0019ey"}})
        self.assertEqual(found, {("A", "\U000F0015"): "ff", ("B", "\U000F0019"): "Th"})

    def test_a_symbol_before_whole_words_is_not_a_letter(self):
        self.assertEqual(decode_ligatures({("A", "\U000F0007"): {"\U000F0007ring", "\U000F0007sword", "\U000F0007lower"}}), {})

    def test_large_first_letters(self):
        self.assertEqual(join_initial("A Uthor’s corner"), "Author’s corner")
        self.assertEqual(join_initial("H ORRORS"), "HORRORS")
        self.assertEqual(join_initial("A Long Way"), "A Long Way")


if __name__ == "__main__":
    unittest.main()
