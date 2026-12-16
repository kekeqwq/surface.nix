"""Synthetic MDT/installer gates. Does not use or publish any private inputs."""
import hashlib
import io
import runpy
import struct
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

scripts = Path(__file__).resolve().parents[1] / 'scripts'
installer = runpy.run_path(str(scripts / 'surface-install-usb.py'))
iris = runpy.run_path(str(scripts / 'denali-iris-firmware.py'))
verify, inspect_image = iris['verify'], iris['inspect_image']


def image():
    # Just enough structure for the host-side parser. No executable code or signature.
    data = bytearray(512)
    data[:7] = b'\x7fELF\x01\x01\x01'
    struct.pack_into('<I', data, 28, 52)
    struct.pack_into('<HHH', data, 40, 52, 32, 3)
    struct.pack_into('<8I', data, 52, 0, 0, 0, 0, 148, 0, 0, 0)
    struct.pack_into('<8I', data, 84, 0, 148, 0, 0, 16, 0, 2 << 24, 0)
    struct.pack_into('<8I', data, 116, 1, 256, 0, 0, 256, 4096, 1 << 27, 0)
    return bytes(data)


class IrisImage(unittest.TestCase):
    def test_hash_nonrelocatable_and_relocatable(self):
        data = bytearray(image())
        self.assertEqual(inspect_image(data), hashlib.sha256(data).hexdigest())
        struct.pack_into('<I', data, 116 + 24, 0)
        with self.assertRaisesRegex(ValueError, 'reservation'):
            inspect_image(data)
        struct.pack_into('<I', data, 116 + 12, iris['VIDEO_BASE'])
        self.assertEqual(inspect_image(data), hashlib.sha256(data).hexdigest())

    def test_malformed_or_split(self):
        for offset, value in [(0, 0), (4, 2), (28, 480), (40, 8), (42, 56), (44, 2),
                              (52, 1), (52 + 16, 64), (84 + 24, 0), (116, 0), (116 + 4, 480),
                              (116 + 16, 0), (116 + 20, 16), (116 + 20, iris['VIDEO_SIZE'] + 1)]:
            data = bytearray(image())
            struct.pack_into('<I', data, offset, value)
            with self.subTest(offset=offset, value=value), self.assertRaises(ValueError):
                inspect_image(data)
        with self.assertRaises(ValueError):
            inspect_image(image()[:48])

    def test_pre_switch_and_runtime_hash_or_symlink(self):
        with tempfile.TemporaryDirectory() as work:
            parent = Path(work).resolve()
            root = parent / 'private'
            runtime = parent / 'lookup'
            path = root / iris['IRIS']
            path.parent.mkdir(parents=True)
            runtime.symlink_to(root, target_is_directory=True)
            digest = hashlib.sha256(image()).hexdigest()
            with self.assertRaises(FileNotFoundError):
                verify(root, digest)
            path.write_bytes(image())
            verify(root, digest)
            verify(runtime, digest)
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                verify(root, '0' * 64)
            path.write_bytes(image()[:-1] + b'1')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                verify(runtime, digest)
            (parent / 'elsewhere').write_bytes(image())
            path.unlink()
            path.symlink_to(parent / 'elsewhere')
            with self.assertRaisesRegex(ValueError, 'private regular'):
                verify(root, digest)


class Installer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.msi = self.directory / 'synthetic.msi'
        self.msi.write_bytes(b'placeholder')
        self.output = self.directory / 'staged'
        self.files = {source: b'\x7fELFfixture' for source in installer['REQUIRED'].values()}
        self.files[iris['SOURCE']] = image()
        self.files['SurfaceUpdate/qcdx/qcvss8380_pa.mbn'] = image()
        self.files['SurfaceUpdate/private/ignored.bin'] = b'unrelated'
        self.errors = io.StringIO()
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(redirect_stderr(self.errors))
        self.enterContext(patch('shutil.which', return_value='/mock/msiextract'))
        self.extract = self.enterContext(patch('subprocess.run', side_effect=self.unpack))

    def unpack(self, args, **kwargs):
        self.assertTrue(kwargs['check'])
        self.assertEqual(args[:2], ['/mock/msiextract', '-C'])
        self.assertEqual(args[3], str(self.msi))
        for name, data in self.files.items():
            path = Path(args[2]) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

    def stage(self, with_iris=True):
        installer['stage'](self.msi, self.output, with_iris=with_iris)

    def test_existing_default_stays_three(self):
        installer['stage'](self.msi, self.output)
        files = self.output / 'firmware'
        self.assertEqual({str(p.relative_to(files)) for p in files.rglob('*') if p.is_file()},
                         set(installer['REQUIRED']))
        self.assertNotIn('Iris', self.errors.getvalue())

    def test_unknown_msi_warns_allowlist_only(self):
        self.stage()
        self.assertIn('this MSI hash', self.errors.getvalue())
        self.assertIn('Iris has not passed', self.errors.getvalue())
        manifest = (self.output / 'manifest.txt').read_text().splitlines()
        self.assertEqual(len(manifest), 7)
        self.assertIn('msi.sha256 ' + hashlib.sha256(self.msi.read_bytes()).hexdigest(), manifest)
        digest = hashlib.sha256(image()).hexdigest()
        self.assertIn(f'file {digest} 512 ' + iris['IRIS'], manifest)
        self.assertEqual(self.output.stat().st_mode & 0o777, 0o700)
        root = self.output / 'firmware'
        self.assertEqual({str(p.relative_to(root)) for p in root.rglob('*') if p.is_file()},
                         set(installer['REQUIRED']) | {iris['IRIS']})
        verify(root, digest)
        with self.assertRaisesRegex(SystemExit, 'overwrite'):
            self.stage()

    def test_missing_never_uses_pa_or_old_output(self):
        del self.files[iris['SOURCE']]
        with self.assertRaisesRegex(SystemExit, 'qcvss8380.mbn'):
            self.stage()
        self.assertFalse(self.output.exists())

    def test_no_format_or_known_manifest_bypass(self):
        self.files[iris['SOURCE']] = b'\x7fELFtoo short'
        with self.assertRaisesRegex(SystemExit, 'Iris firmware'):
            self.stage()
        fake = installer['sha256'](self.msi)
        with patch.dict(installer['VERIFIED'], {fake: {}}), self.assertRaisesRegex(SystemExit, 'known MSI'):
            self.stage()
        self.files[iris['SOURCE']] = image()
        with patch.dict(installer['stage'].__globals__, TESTED_MSI=fake), \
                self.assertRaisesRegex(SystemExit, 'Unexpected qcvss8380.mbn size'):
            self.stage()
        self.assertFalse(self.output.exists())

    def test_store_or_repository_never_receives_payload(self):
        for dest in (Path('/nix/store/forbidden'), scripts / 'forbidden'):
            with self.assertRaisesRegex(SystemExit, 'outside'):
                installer['stage'](self.msi, dest, with_iris=True)
        self.extract.assert_not_called()


if __name__ == '__main__':
    unittest.main()
