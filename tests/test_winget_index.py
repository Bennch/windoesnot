"""Offline checks for the official source index parser and manifest filters."""

import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path


SPEC = importlib.util.spec_from_file_location("winget_index", Path(__file__).resolve().parents[1] / "tools/winget-index.py")
winget = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(winget)


class IndexTests(unittest.TestCase):
    def test_latest_named_package_tags_and_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            db = Path(temp) / "index.db"
            con = sqlite3.connect(db)
            con.executescript("""
                CREATE TABLE ids (rowid INTEGER PRIMARY KEY, id TEXT);
                CREATE TABLE names (rowid INTEGER PRIMARY KEY, name TEXT);
                CREATE TABLE versions (rowid INTEGER PRIMARY KEY, version TEXT);
                CREATE TABLE monikers (rowid INTEGER PRIMARY KEY, moniker TEXT);
                CREATE TABLE pathparts (rowid INTEGER PRIMARY KEY, parent INTEGER, pathpart TEXT);
                CREATE TABLE manifest (rowid INTEGER PRIMARY KEY, id INTEGER, name INTEGER, version INTEGER, moniker INTEGER, pathpart INTEGER);
                CREATE TABLE tags (rowid INTEGER PRIMARY KEY, tag TEXT);
                CREATE TABLE tags_map (manifest INTEGER, tag INTEGER);
                CREATE TABLE norm_publishers (rowid INTEGER PRIMARY KEY, norm_publisher TEXT);
                CREATE TABLE norm_publishers_map (manifest INTEGER, norm_publisher INTEGER);
                INSERT INTO ids VALUES (1,'Example.App'),(2,'Example.Empty');
                INSERT INTO names VALUES (1,'Old'),(2,'App'),(3,'  ');
                INSERT INTO versions VALUES (1,'1.9'),(2,'1.10');
                INSERT INTO monikers VALUES (1,'app');
                INSERT INTO pathparts VALUES (1,NULL,'manifests'),(2,1,'e'),(3,2,'App');
                INSERT INTO manifest VALUES (1,1,1,1,1,3),(2,1,2,2,1,3),(3,2,3,2,1,3);
                INSERT INTO tags VALUES (1,'utility');
                INSERT INTO tags_map VALUES (2,1);
                INSERT INTO norm_publishers VALUES (1,'example');
                INSERT INTO norm_publishers_map VALUES (2,1);
            """)
            con.close()
            rows = winget.source_rows(db)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["id"], rows[0]["name"], rows[0]["version"]),
                         ("Example.App", "App", "1.10"))
        self.assertEqual(rows[0]["tags"], ["app", "utility"])
        self.assertEqual(rows[0]["_path"], "manifests/e/App")

    def test_architecture_and_icon_filter(self):
        self.assertTrue(winget.has_x64({"Installers": [{"Architecture": "x64"}]}))
        self.assertTrue(winget.has_x64({"Installers": [{"Architecture": "neutral"}]}))
        self.assertFalse(winget.has_x64({"Installers": [{"Architecture": "x86"}]}))
        self.assertIsNone(winget.has_x64({}))
        self.assertEqual(winget.icon_urls({"Icons": [
            {"IconUrl": "https://cdn.winget.microsoft.com/icons/abc.png"},
            {"IconUrl": "https://third-party.example/icon.png"}]}),
            ["https://cdn.winget.microsoft.com/icons/abc.png"])
        self.assertEqual(list(winget.favicon_urls({"PackageUrl": "https://github.com/x/y"})), [])
        self.assertEqual(len(list(winget.favicon_urls({"PackageUrl": "https://example.com/product"}))), 2)


if __name__ == "__main__":
    unittest.main()
