"""Synthetic positive and negative regression tests for the independent FCP7 checker."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from validate_fcp7_xml import validate


VALID = """<?xml version="1.0"?>
<xmeml version="5"><sequence id="seq"><name>synthetic</name><duration>100</duration>
<rate><timebase>25</timebase><ntsc>FALSE</ntsc></rate><media><video>
<track><clipitem id="a"><duration>100</duration><start>0</start><end>100</end>
<in>0</in><out>100</out><file id="fa"><pathurl>file:///C:/Temp/fake_a.mp4</pathurl></file>
</clipitem></track>
<track><clipitem id="b"><duration>88</duration><start>12</start><end>100</end>
<in>0</in><out>88</out><file id="fb"><pathurl>file:///C:/Temp/fake_b.mp4</pathurl></file>
</clipitem></track>
</video><audio><track><clipitem id="aud"><duration>100</duration><start>0</start><end>100</end>
<in>0</in><out>100</out><file id="fa"><pathurl>file:///C:/Temp/fake_a.mp4</pathurl></file>
</clipitem></track></audio></media></sequence></xmeml>"""


class Fcp7ValidatorTests(unittest.TestCase):
    def check_xml(self, xml: str) -> dict[str, int]:
        with tempfile.TemporaryDirectory(prefix="studio-ai-xml-test-") as folder:
            path = Path(folder) / "fixture.xml"
            path.write_text(xml, encoding="utf-8")
            return validate(path)

    def test_valid_video_and_audio_tracks_pass(self) -> None:
        result = self.check_xml(VALID)
        self.assertEqual(result["video_tracks"], 2)
        self.assertEqual(result["audio_tracks"], 1)
        self.assertEqual(result["video_clipitems"], 2)
        self.assertEqual(result["audio_clipitems"], 1)
        self.assertEqual(result["unique_media_files"], 2)

    def test_single_video_track_is_rejected(self) -> None:
        start = VALID.index('<track><clipitem id="b"')
        end = VALID.index("</track>", start) + len("</track>")
        with self.assertRaisesRegex(ValueError, "at least two video tracks"):
            self.check_xml(VALID[:start] + VALID[end:])

    def test_duplicate_clip_ids_across_media_types_are_rejected(self) -> None:
        xml = VALID.replace('id="aud"><duration>', 'id="a"><duration>')
        with self.assertRaisesRegex(ValueError, "globally unique"):
            self.check_xml(xml)

    def test_clip_past_sequence_end_is_rejected(self) -> None:
        xml = VALID.replace("<end>100</end>", "<end>101</end>", 1)
        with self.assertRaisesRegex(ValueError, "invalid record range"):
            self.check_xml(xml)

    def test_non_file_uri_is_rejected(self) -> None:
        xml = VALID.replace("file:///C:/Temp/fake_a.mp4", "relative/fake_a.mp4", 1)
        with self.assertRaisesRegex(ValueError, "absolute local file URI"):
            self.check_xml(xml)

    def test_missing_file_reference_is_rejected(self) -> None:
        xml = VALID.replace('<file id="fb"><pathurl>file:///C:/Temp/fake_b.mp4</pathurl></file>', "")
        with self.assertRaisesRegex(ValueError, "missing media file reference"):
            self.check_xml(xml)

    def test_record_and_source_durations_must_match(self) -> None:
        xml = VALID.replace("<out>88</out>", "<out>87</out>", 1)
        with self.assertRaisesRegex(ValueError, "durations differ"):
            self.check_xml(xml)

    def test_same_file_id_cannot_point_to_different_paths(self) -> None:
        xml = VALID.replace('id="fb"><pathurl>file:///C:/Temp/fake_b.mp4',
                            'id="fa"><pathurl>file:///C:/Temp/fake_b.mp4')
        with self.assertRaisesRegex(ValueError, "conflicting file URI"):
            self.check_xml(xml)

    def test_same_uri_cannot_have_multiple_file_ids(self) -> None:
        xml = VALID.replace("file:///C:/Temp/fake_b.mp4", "file:///C:/Temp/fake_a.mp4")
        with self.assertRaisesRegex(ValueError, "conflicting file IDs"):
            self.check_xml(xml)


if __name__ == "__main__":
    unittest.main(verbosity=2)
