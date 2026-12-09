"""CP1: intake. Covers IT-01, IT-03 (file-level), IT-08, DR-T22, DR-T23."""
import codecs
import json
import unittest

from qa_sync.intake import MAX_BYTES, InputError, read_snapshot
from qa_sync.validate import validate_snapshot
from tests.helpers import TempDirCase, fixture_path


class IntakeTests(TempDirCase):
    def test_IT_01_bundled_fixtures_load_with_six_tickets(self):
        for name in ("tickets-before.json", "tickets-after.json"):
            raw = read_snapshot(fixture_path(name))
            self.assertEqual(validate_snapshot(raw.data).total, 6, name)
            self.assertEqual(len(raw.sha256), 64)
            self.assertEqual(raw.name, name)

    def test_IT_03_missing_empty_invalid_json_and_directory(self):
        d = self.make_dir()
        cases = {
            "missing": d / "nope.json",
            "empty": self.write_input(d, "empty.json", ""),
            "blank": self.write_input(d, "blank.json", "  \n "),
            "invalid": self.write_input(d, "bad.json", "{not json"),
            "bad_utf8": self.write_input(d, "u.json", b"\xff\xfe\x00bad"),
            "directory": d,
        }
        for label, path in cases.items():
            with self.assertRaises(InputError, msg=label):
                read_snapshot(path)

    def test_DR_T22_bom_file_loads(self):
        d = self.make_dir()
        path = self.write_input(d, "bom.json", codecs.BOM_UTF8 + json.dumps([]).encode("utf-8"))
        self.assertEqual(read_snapshot(path).data, [])

    def test_DR_T23_input_over_5mb_is_rejected(self):
        d = self.make_dir()
        path = self.write_input(d, "big.json", b"[" + b" " * (MAX_BYTES + 10) + b"]")
        with self.assertRaises(InputError) as ctx:
            read_snapshot(path)
        self.assertIn("larger than 5 MB", str(ctx.exception))

    def test_IT_08_messages_name_the_file_not_raw_content(self):
        d = self.make_dir()
        path = self.write_input(d, "bad.json", '{"secret": "SENTINEL-CONTENT",')
        with self.assertRaises(InputError) as ctx:
            read_snapshot(path)
        self.assertIn("bad.json", str(ctx.exception))
        self.assertNotIn("SENTINEL-CONTENT", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
