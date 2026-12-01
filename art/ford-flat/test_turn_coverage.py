import unittest

import numpy as np

from turn_coverage import classify, encode


class TurnCoverageTests(unittest.TestCase):
    def test_indices_keep_their_original_rgb_addresses(self):
        # The shader still decodes the same 24-bit little-endian tile number.
        bank = np.zeros((24, 1024, 8), dtype=np.uint8)
        pages = np.array([[[[0, 17, 256, 383, 128]]]], dtype=np.uint32)
        words = encode({'name': 'Cart'}, pages, bank, 4).reshape(-1, 4)
        addresses = words[:pages.size, :3].astype(np.int32) @ np.array([1, 256, 65536])
        np.testing.assert_array_equal(addresses, pages.ravel())
        np.testing.assert_array_equal(words[pages.size:], 0)

    def setUp(self):
        # Tiles are empty, opaque paint, a north rail, and a south rail.
        self.bank = np.zeros((8, 1024, 8), dtype='u1')
        for i in range(1, 4):
            tile = self.bank[:, 8*i:8*(i+1)]
            tile[:, :, 3] = 255
            tile[:, :, 4:6] = 128
            tile[:, :, 6] = (i-1)*2
            tile[:, :, 7] = 255
        self.pages = np.zeros((1, 128, 9, 9), dtype=np.int32)

    def test_solid_wall_and_transparent_boundary(self):
        self.pages[:, :, 2:7, 2:7] = 1
        self.pages[:, 1] = 0
        mask = classify({'name':'Wall'}, self.pages, self.bank)
        self.assertEqual(mask[0, 0, 4, 4], 1)
        self.assertEqual(mask[0, 0, 1, 4], 1 | 8)
        self.assertEqual(mask[0, 0, 0, 4], 8)
        self.assertEqual(mask[0, 1, 4, 4], 8)

    def test_split_rails_and_alpha_pinholes(self):
        self.pages[:] = 2
        self.pages[:, :, 4, 4] = 3
        mask = classify({'name':'RepairBridge'}, self.pages, self.bank)
        self.assertEqual(mask[0, 0, 2, 2], 2 | 8 | 32)
        self.assertEqual(mask[0, 0, 4, 4], 2 | 4 | 8 | 16 | 32)
        self.bank[1, 17, 3] = 254
        mask = classify({'name':'RepairBridge'}, self.pages, self.bank)
        self.assertTrue(mask[0, 0, 2, 2] & 16)

    def test_the_garden_may_reveal_either_painting(self):
        phases = np.repeat(self.pages, 2, axis=0)
        phases[1] = 1
        mask = classify({'name':'FerryHouse'}, phases, self.bank)
        self.assertTrue(np.all(mask == (1 | 8)))

    def test_warp_margin_includes_long_ground_registrations(self):
        self.pages[:, :, 4, 4] = 1
        self.bank[:, 8:16, 4:6] = 0  # far point at (-128,-128)
        mask = classify({'name':'Post'}, self.pages, self.bank)
        self.assertTrue(mask[0, 0, 2, 4] & 1)
        self.assertFalse(mask[0, 0, 1, 4] & 1)


if __name__ == '__main__':
    unittest.main()
