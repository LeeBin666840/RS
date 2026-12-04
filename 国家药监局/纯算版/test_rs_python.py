"""Arithmetic and codec checks independent of any cached website Cookie."""

import unittest
from unittest.mock import patch

from rs_python.codegen import RNG, shuffle
from rs_python.crypto import (
    compress,
    decompress,
    encrypt_cbc,
    decrypt_cbc,
    fields,
    length,
    pack_fields,
    read_length,
)
from rs_python.solver import make_cookie
from rs_python.vm import Engine, U, i32, truth


class PythonSolverTests(unittest.TestCase):
    def test_huffman_roundtrips_varied_binary_payloads(self):
        for payload in [bytes(187), bytes(range(256)), b"\0\0Cookie\xff\0" * 31]:
            with self.subTest(size=len(payload)):
                self.assertEqual(decompress(compress(payload)), payload)

    def test_varint_boundaries(self):
        for value in [0, 127, 128, 16383, 16384, 2097151, 2097152]:
            encoded = length(value)
            self.assertEqual(read_length(encoded, 0), (value, len(encoded)))

    def test_tlv_preserves_large_and_empty_fields(self):
        data = [(3, bytes(range(200))), (6, b""), (10, b"sample")]
        self.assertEqual(fields(pack_fields(data)), data)

    def test_aes_cbc_matches_nist_first_block(self):
        key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
        iv = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
        plain = bytes.fromhex("6bc1bee22e409f96e93d7e117393172a")
        encrypted = encrypt_cbc(plain, key, iv)
        self.assertEqual(encrypted[:16].hex(), "7649abac8119b246cee98e9b12e9197d")
        self.assertEqual(decrypt_cbc(encrypted, key, iv), plain)

    def test_signed_bit_operations_and_js_truth(self):
        engine = Engine()
        self.assertEqual(i32(0xFFFFFFFF), -1)
        self.assertEqual(engine.binary(">>>", -1, 24), 255)
        self.assertEqual(engine.binary("<<", 0x7FFFFFFF, 1), -2)
        self.assertTrue(truth([]))
        self.assertFalse(truth(U))

    def test_lcg_shuffle_is_seeded_and_preserves_values(self):
        a = shuffle(range(100), RNG(103336))
        self.assertEqual(a, shuffle(range(100), RNG(103336)))
        self.assertNotEqual(a, shuffle(range(100), RNG(103337)))
        self.assertEqual(sorted(a), list(range(100)))

    def test_unknown_build_stops_before_any_configuration_execution(self):
        with patch(
            "rs_python.solver.Configuration",
            side_effect=AssertionError("unexpected execution"),
        ):
            with self.assertRaisesRegex(ValueError, "版本已改变"):
                make_cookie("changed script", "", "https://www.nmpa.gov.cn/")


class NmpaResourcesTests(unittest.TestCase):
    def test_nmpa_numeric_table_and_abs_are_bound_independently(self):
        from rs_python.configuration import Global

        numbers = [1, 2, 3]
        resource = Global(numbers)
        self.assertIs(resource.jsget(75), numbers)
        self.assertEqual(resource.jsget(58)(-9), 9)

    def test_unknown_resource_is_not_guessed(self):
        from rs_python.configuration import Global

        with self.assertRaises(KeyError):
            Global([]).jsget(66)


if __name__ == "__main__":
    unittest.main()
