import unittest
from app.core.security import hash_password, verify_password, new_opaque_token, digest_token

class SecurityTests(unittest.TestCase):
    def test_argon2_password_hash_and_verify(self):
        encoded = hash_password('A-long-test-password-2026!')
        self.assertNotEqual(encoded, 'A-long-test-password-2026!')
        self.assertTrue(verify_password(encoded, 'A-long-test-password-2026!'))
        self.assertFalse(verify_password(encoded, 'wrong-password'))
    def test_short_password_rejected(self):
        with self.assertRaises(ValueError):
            hash_password('short')
    def test_opaque_tokens_are_random_and_only_digest_is_stored(self):
        first, second = new_opaque_token(), new_opaque_token()
        self.assertNotEqual(first, second)
        self.assertEqual(len(digest_token(first)), 64)
        self.assertNotEqual(first, digest_token(first))

if __name__ == '__main__':
    unittest.main()
