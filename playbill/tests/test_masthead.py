import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.test import SimpleTestCase
from reportlab.pdfgen.canvas import FILL_NON_ZERO

from playbill.masthead import FILE, WORDMARK, Wordmark, load


class WordmarkTests(SimpleTestCase):
    def test_the_file_is_as_the_script_made_it(self):
        # After remaking the file with scripts/make_playbill_masthead.py, put its new SHA-256 here.
        self.assertEqual(hashlib.sha256(FILE.read_bytes()).hexdigest(), "6ef91c266980af40242da9891019afdc766a5803db6239627c05b2e8dfc2954b")

    def test_the_brand_file_holds_playbill_in_a_box_that_fits_the_masthead(self):
        self.assertEqual(WORDMARK.word, "PLAYBILL")
        self.assertEqual(WORDMARK.height, 36.6)
        self.assertLess(WORDMARK.width, 360 - 2 * 24)
        self.assertAlmostEqual(WORDMARK.stroke, 2 * 0.0167 * 36.6, places=2)
        self.assertEqual(WORDMARK.miter_limit, 4)

    def test_the_letters_with_their_stroke_fill_the_box_edge_to_edge(self):
        edge = WORDMARK.stroke / 2
        xs = [x for _, numbers in WORDMARK.commands for x in numbers[0::2]]
        ys = [y for _, numbers in WORDMARK.commands for y in numbers[1::2]]
        for found, expected in [(min(xs), edge), (max(xs), WORDMARK.width - edge), (min(ys), edge), (max(ys), WORDMARK.height - edge)]:
            self.assertAlmostEqual(found, expected, delta=0.01)

    def test_path_data_it_cannot_draw_is_refused(self):
        with TemporaryDirectory() as folder:
            for other in ["C1 1 2 2 3 3", "H5", "l1 1", "L1"]:
                copy = Path(folder) / "masthead.svg"
                copy.write_text(FILE.read_text().replace(' d="M', f' d="M0 0{other}M', 1))
                with self.subTest(other=other), self.assertRaises(ValueError):
                    load(copy)

    def test_draws_one_closed_shape_with_each_quadratic_curve_as_the_same_cubic(self):
        canvas = mock.MagicMock()
        path = canvas.beginPath.return_value
        mark = Wordmark("X", 10, 4, 0.5, 4, (("M", (0, 0)), ("L", (3, 0)), ("Q", (6, 0, 6, 3)), ("Z", ())))
        mark.draw(canvas, 20, 30, "ink")
        self.assertEqual(path.method_calls, [
            mock.call.moveTo(0, 0), mock.call.lineTo(3, 0), mock.call.curveTo(5, 0, 6, 1, 6, 3), mock.call.close(),
        ])
        canvas.translate.assert_called_once_with(20, 34)
        canvas.scale.assert_called_once_with(1, -1)
        canvas.setFillColor.assert_called_once_with("ink")
        canvas.setStrokeColor.assert_called_once_with("ink")
        canvas.setLineWidth.assert_called_once_with(0.5)
        canvas.drawPath.assert_called_once_with(path, stroke=1, fill=1, fillMode=FILL_NON_ZERO)
