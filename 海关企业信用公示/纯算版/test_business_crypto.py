"""业务密码验证：标准已知向量、自编 AST 脚本和人工加密响应，均不联网。"""

import base64
import json
import unittest
from dataclasses import replace
from pathlib import Path

from business_crypto import (
    STANDARD_CK,
    STANDARD_FK,
    STANDARD_SBOX,
    BusinessCryptoError,
    CipherProfile,
    crypt_block,
    decrypt_response,
    extract_profile,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SAMPLE = json.loads((FIXTURES / "query_response.json").read_text(encoding="utf-8"))


class BusinessCryptoTests(unittest.TestCase):
    def setUp(self):
        self.profile = CipherProfile.from_dict(SAMPLE["profile"])

    def test_standard_sm4_known_vector(self):
        key = bytes.fromhex("0123456789abcdeffedcba9876543210")
        profile = CipherProfile(tuple(STANDARD_SBOX), STANDARD_FK, STANDARD_CK, key)
        cipher = bytes.fromhex("681edf34d206965e86b3e94f536e4246")
        self.assertEqual(crypt_block(key, profile), cipher)
        self.assertEqual(crypt_block(cipher, profile, True), key)

    def test_synthetic_encrypted_error_response(self):
        self.assertEqual(
            decrypt_response(SAMPLE["ciphertext"], self.profile), SAMPLE["expected"]
        )

    def test_synthetic_script_profile_matches_fixture(self):
        source = (FIXTURES / "synthetic_menu_profile.js").read_text(encoding="utf-8")
        parsed = extract_profile(source)
        self.assertEqual(parsed, self.profile)
        self.assertEqual(parsed.data_byte_order, (0, 1, 3, 2))
        self.assertTrue(parsed.arithmetic_rotate)
        self.assertEqual(parsed.key, b"TEST_ONLY_KEY_16")

    def test_nonstandard_shift_and_byte_order_are_required(self):
        for profile in (
            replace(self.profile, arithmetic_rotate=False),
            replace(self.profile, data_byte_order=(0, 1, 2, 3)),
        ):
            with self.subTest(profile=profile), self.assertRaises(BusinessCryptoError):
                decrypt_response(SAMPLE["ciphertext"], profile)

    def test_profile_json_roundtrip(self):
        restored = CipherProfile.from_dict(
            json.loads(json.dumps(self.profile.to_dict()))
        )
        self.assertEqual(restored, self.profile)

    def test_truncation_and_invalid_base64_rejected(self):
        for text in ("%%%", base64.b64encode(b"short").decode()):
            with self.subTest(text=text), self.assertRaises(BusinessCryptoError):
                decrypt_response(text, self.profile)

    def test_corrupted_last_block_rejects_padding(self):
        raw = bytearray(base64.b64decode(json.loads(SAMPLE["ciphertext"])))
        raw[-1] ^= 1
        with self.assertRaisesRegex(BusinessCryptoError, "填充"):
            decrypt_response(base64.b64encode(raw).decode(), self.profile)

    def test_ok_must_be_boolean_even_for_plain_json(self):
        for body in ('{"ok":"true"}', '{"errorCode":"502"}'):
            with self.subTest(body=body), self.assertRaises(BusinessCryptoError):
                decrypt_response(body, self.profile)

    def test_changed_script_rejected(self):
        with self.assertRaises(BusinessCryptoError):
            extract_profile("function loadAESDecryptStr(s) { return s; }")


if __name__ == "__main__":
    unittest.main()
