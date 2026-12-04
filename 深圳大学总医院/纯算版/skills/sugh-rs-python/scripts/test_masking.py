"""人工合成样本与数值池、资源映射的回归测试；不发网络请求。"""

import json
import unittest
from pathlib import Path

from rs_python.configuration import Global, parse_cp2_number
from rs_python.masking import pack_masked_fields, unpack_masked_fields, xor_mask


class HospitalMaskingTests(unittest.TestCase):
    def test_lcg_mask_matches_native_little_endian_bytes(self):
        self.assertEqual(
            xor_mask(bytes(16), 524077267).hex(),
            "b051323013a9b11370c1992853e96d2e",
        )

    def test_unpacks_synthetic_payload_and_known_field_positions(self):
        sample = json.loads(
            (Path(__file__).parent / "fixtures/masked_payload.json").read_text(
                encoding="utf-8"
            )
        )
        data = bytes.fromhex(sample["masked_hex"])
        parts = unpack_masked_fields(data, sample["seed"])
        self.assertEqual(
            [[tag, len(value)] for tag, value in parts], sample["expected_lengths"]
        )
        values = dict(parts)
        self.assertEqual(values[3][:4], bytes([1, 0, 33, 128]))
        self.assertEqual(values[3][4:8].hex(), sample["ua_crc_hex"])
        self.assertEqual(values[3][9:17], b"MacIntel")
        self.assertEqual(values[3][31:35].hex(), sample["path_crc_hex"])
        self.assertEqual(values[7][4:6], bytes.fromhex("0e0f"))
        self.assertEqual(values[6][:6].hex(), "010001000101")
        self.assertEqual(values[4][-1], 3)
        self.assertEqual(values[16][5], 1)
        self.assertEqual(pack_masked_fields(parts, sample["seed"]), data)

    def test_empty_and_partial_mask_word_roundtrip(self):
        for data in (b"", b"1", b"12", b"123", b"12345"):
            self.assertEqual(xor_mask(xor_mask(data, 12345), 12345), data)

    def test_numeric_pool_supports_scientific_notation(self):
        self.assertEqual(parse_cp2_number("1e-09"), 1e-9)
        self.assertEqual(parse_cp2_number("-1E3"), -1000)
        self.assertEqual(parse_cp2_number("60000"), 60000)

    def test_resources_match_hospital_build_and_unknowns_stop(self):
        numbers = [1, 2, 3]
        resources = Global(numbers)
        self.assertIs(resources.jsget(78), numbers)
        with self.assertRaises(KeyError):
            resources.jsget(58)


if __name__ == "__main__":
    unittest.main()
