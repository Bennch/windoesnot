import io, json, os, sqlite3, sys, tempfile, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from winmode import winget_index


def fake_msix(rows):
    """A minimal source.msix with the tables the refresh reads."""
    with tempfile.TemporaryDirectory() as d:
        db = os.path.join(d, "index.db")
        con = sqlite3.connect(db)
        con.executescript("""
            CREATE TABLE ids(rowid INTEGER PRIMARY KEY, id TEXT); CREATE TABLE names(rowid INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE versions(rowid INTEGER PRIMARY KEY, version TEXT); CREATE TABLE monikers(rowid INTEGER PRIMARY KEY, moniker TEXT);
            CREATE TABLE tags(rowid INTEGER PRIMARY KEY, tag TEXT); CREATE TABLE tags_map(manifest INTEGER, tag INTEGER);
            CREATE TABLE pathparts(rowid INTEGER PRIMARY KEY, parent INTEGER, pathpart TEXT);
            CREATE TABLE manifest(rowid INTEGER PRIMARY KEY, id INTEGER, name INTEGER, version INTEGER, moniker INTEGER, pathpart INTEGER);
            INSERT INTO pathparts VALUES (1, NULL, 'manifests'), (2, 1, 'a');""")
        for n, (ident, name, version, tag) in enumerate(rows, 1):
            con.execute("INSERT INTO ids VALUES (?,?)", (n, ident))
            con.execute("INSERT INTO names VALUES (?,?)", (n, name))
            con.execute("INSERT INTO versions VALUES (?,?)", (n, version))
            con.execute("INSERT INTO tags VALUES (?,?)", (n, tag))
            con.execute("INSERT INTO tags_map VALUES (?,?)", (n, n))
            con.execute("INSERT INTO pathparts VALUES (?,?,?)", (100 + n, 2, f"{ident}-{version}"))
            con.execute("INSERT INTO manifest VALUES (?,?,?,?,NULL,?)", (n, n, n, n, 100 + n))
        con.commit(); con.close()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.write(db, "Public/index.db")
        return buf.getvalue()


class WingetIndexTest(unittest.TestCase):
    def test_refresh_writes_shipped_format_and_keeps_publishers(self):
        rows = [(f"Pub{i}.App{i}", f"App {i}", "1.0", "tool") for i in range(5)] + [("Pub0.App0", "App 0", "1.10", "tool")]
        with tempfile.TemporaryDirectory() as d:
            shipped = os.path.join(d, "shipped.json")
            with open(shipped, "w") as f:
                json.dump([{"id": "Pub1.App1", "publisher": "Pub One Ltd"}], f)
            dest = os.path.join(d, "out", "winget-index.json")
            old = winget_index.MIN_PACKAGES
            winget_index.MIN_PACKAGES = 1
            try:
                self.assertEqual(winget_index.refresh(dest, fake_msix(rows), shipped), 5)
            finally:
                winget_index.MIN_PACKAGES = old
            out = {r["id"]: r for r in json.load(open(dest))}
            self.assertEqual(out["Pub0.App0"]["version"], "1.10")  # newest version wins
            self.assertEqual(out["Pub0.App0"]["manifest"], "manifests/a/Pub0.App0-1.10")
            self.assertEqual(out["Pub1.App1"]["publisher"], "Pub One Ltd")
            self.assertEqual(out["Pub2.App2"]["publisher"], "Pub2")
            self.assertEqual(set(out["Pub3.App3"]), {"id", "name", "publisher", "version", "tags", "manifest"})

    def test_tiny_source_is_refused_and_old_index_kept(self):
        with tempfile.TemporaryDirectory() as d:
            dest = os.path.join(d, "winget-index.json")
            open(dest, "w").write("[]\n")
            with self.assertRaises(ValueError):
                winget_index.refresh(dest, fake_msix([("A.B", "B", "1", "x")]), os.path.join(d, "none.json"))
            self.assertEqual(open(dest).read(), "[]\n")


if __name__ == "__main__":
    unittest.main()
