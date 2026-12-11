#!/usr/bin/env python3
from pathlib import Path
import runpy
import struct
import tempfile
import unittest

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/denali-ufs-domain-check.py'))


class UfsDomains(unittest.TestCase):
    def test_live_layout_and_extra_consumers(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def prop(name, data):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)

            def cells(name, *values):
                prop(name, struct.pack('>' + 'I' * len(values), *values))

            cells(api['GCC'] + '/phandle', 63)
            cells(api['GCC'] + '/#power-domain-cells', 1)
            cells('psci/system/phandle', 45)
            cells('psci/system/#power-domain-cells', 0)
            for domain, nodes in api['EXPECTED'].items():
                for node in nodes:
                    cells(node + '/power-domains', 45, 63, domain)
                    prop(node + '/status', b'disabled\x00')
            inspect = api['inspect']
            self.assertEqual(inspect(root)['errors'], [])
            ice = 'soc@0/crypto@1d88000'
            cells(ice + '/power-domains', 63, 13)
            self.assertRegex(inspect(root)['errors'][0], 'expected disabled')
            prop(ice + '/status', b'disabled\x00')
            self.assertEqual(inspect(root)['errors'], [])
            cells('soc@0/unknown/power-domains', 63, 13)
            self.assertEqual(len(inspect(root)['errors']), 2)
            cells('soc@0/unknown/power-domains', 63)
            with self.assertRaisesRegex(ValueError, 'truncated'):
                inspect(root)


if __name__ == '__main__':
    unittest.main()
