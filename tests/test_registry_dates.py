import unittest
import collector.molit_collector as m

PARSER = next(getattr(m, n) for n in dir(m) if hasattr(getattr(m, n), "_iso_yyyymmdd"))


class RegistryDateTest(unittest.TestCase):
    def test_molit_short_dotted_format(self):
        # rgstDate / cdealDay come back as 'YY.MM.DD'; dropping them emptied every registry date
        self.assertEqual(PARSER._iso_yyyymmdd("26.05.30"), "2026-05-30")

    def test_other_formats(self):
        self.assertEqual(PARSER._iso_yyyymmdd("20260530"), "2026-05-30")
        self.assertEqual(PARSER._iso_yyyymmdd("2026.05.30"), "2026-05-30")

    def test_blank_and_invalid(self):
        for v in ("", " ", None, "26.13.01", "abc"):
            self.assertIsNone(PARSER._iso_yyyymmdd(v))


if __name__ == "__main__":
    unittest.main()
