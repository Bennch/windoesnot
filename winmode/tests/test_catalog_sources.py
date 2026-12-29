"""Office catalog source and guest image install contracts."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from winmode import backend, catalog


class OfficeSources(unittest.TestCase):
    def test_failed_winget_install_hides_guest_output(self):
        from winmode import system
        service = system.Service.__new__(system.Service)
        service.domain = "test-domain"
        service.export = mock.Mock()
        service.installing = lambda deferred: deferred
        deferred = mock.Mock()
        with (mock.patch.object(system.qga, "powershell", return_value=(1, "#< CLIXML secret", "msstore certificate error")),
              mock.patch.object(system.dbusutil, "in_thread", side_effect=lambda work, done: done(work())),
              mock.patch.object(system, "log") as log):
            service.m_catalog_action(None, "sharex", "install", "de", "winget", deferred)
        result = json.loads(deferred.done.call_args.args[0])
        self.assertEqual(result["error"], "Installation failed. Check your internet connection and try again.")
        self.assertNotIn("CLIXML", json.dumps(result))
        self.assertIn("CLIXML", str(log.call_args))

    def test_cli_localizes_failed_winget_install(self):
        def answer(which, method, *args, **kwargs):
            if method == "Wake":
                return '{"ok":true}'
            return '{"ok":false,"error":"Installation failed. Check your internet connection and try again."}'
        with (mock.patch.object(backend.catalog, "winget_known", return_value=True),
              mock.patch.object(backend, "_call", side_effect=answer),
              mock.patch.object(backend.i18n, "lang", return_value="de")):
            result = backend.run(["install-winget", "7zip.7zip"], [], lambda: True, lambda: {})
        self.assertEqual(result["error"],
                         "Die Installation ist fehlgeschlagen. Prüfe die Internetverbindung und versuche es noch einmal.")

    def test_catalog_sources_and_images(self):
        rows = catalog.load(catalog.SOURCE)
        for row in rows:
            if row['source'] != 'odt':
                continue
            self.assertIn(row['version'], ('365', '2024', '2021', '2019', '2016'))
            self.assertTrue(row['sources'])
            self.assertTrue(set(row['sources']) <= {'odt', 'img'})
            self.assertEqual('img' in row['sources'], bool(row.get('img')))
            if 'img' in row['sources']:
                self.assertEqual(row['img'], row['product'])
        with tempfile.TemporaryDirectory() as tmp:
            invalid = [dict(rows[0], sources=['odt', 'other'])]
            path = Path(tmp) / 'catalog.json'
            path.write_text(json.dumps(invalid))
            with self.assertRaisesRegex(ValueError, 'Office sources'):
                catalog.load(path)

    def test_image_script_mounts_configures_and_cleans_up(self):
        product = 'HomeStudent2021Retail'
        xml = catalog.office_xml(product, 'de-de', source_path='__SOURCE_PATH__')
        self.assertIn('SourcePath="__SOURCE_PATH__"', xml)
        self.assertIn('Language ID="de-de"', xml)
        script = catalog.office_image_script(product, 'de-DE')
        self.assertIn('/de-de/HomeStudent2021Retail.img', script)
        for step in ('Start-BitsTransfer', 'Invoke-WebRequest', 'Mount-DiskImage',
                     'Get-Volume', "'setup.exe'", "'/configure'", 'Dismount-DiskImage',
                     'Remove-Item $image'):
            self.assertIn(step, script)
        self.assertLess(script.index('Mount-DiskImage'), script.index('Start-Process'))
        self.assertLess(script.index('Start-Process'), script.index('Dismount-DiskImage'))
        self.assertIn('finally {', script)
        self.assertEqual(catalog.image_language('zz-ZZ'), 'en-us')
        with self.assertRaises(ValueError):
            catalog.office_image_script('bad-id', 'de-DE')

    def test_cli_source_choice_reaches_system_service(self):
        calls = []
        def answer(*args, **kwargs):
            calls.append(args)
            return '{"ok":true}'
        with mock.patch.object(backend, '_call', side_effect=answer):
            result = backend.run(['install-catalog', 'word-2024', '--source', 'img'], [],
                                 lambda: True, lambda: {})
        self.assertTrue(result['ok'])
        self.assertEqual(calls[1][:4], ('host', 'CatalogAction',
                                      ('word-2024', 'install', mock.ANY, 'img'), '(ssss)'))
        with self.assertRaisesRegex(backend.BackendError, 'invalid_catalog_source'):
            backend.run(['install-catalog', 'word-2024', '--source', 'bad'], [],
                        lambda: True, lambda: {})
        with self.assertRaisesRegex(backend.BackendError, 'invalid_catalog_source'):
            backend.run(['install-catalog', 'acrobat-reader', '--source', 'img'], [],
                        lambda: True, lambda: {})

    def test_manufacturer_downloads_are_validated_and_cleaned_up(self):
        rows = catalog.load(catalog.SOURCE)
        for item_id in ('metatrader-4', 'metatrader-5'):
            row = next(row for row in rows if row['id'] == item_id)
            self.assertEqual(row['source'], 'download')
            script = catalog.download_script(item_id)
            self.assertIn(row['url'], script)
            for step in ('Start-BitsTransfer', 'Invoke-WebRequest', 'Get-AuthenticodeSignature',
                         "-ArgumentList '/auto'", 'finally { Remove-Item $file'):
                self.assertIn(step, script)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'catalog.json'
            mt5 = next(row for row in rows if row['id'] == 'metatrader-5')
            path.write_text(json.dumps([dict(mt5, url='http://untrusted.example/test.exe')]))
            with self.assertRaisesRegex(ValueError, 'download source'):
                catalog.load(path)


if __name__ == '__main__':
    unittest.main()
