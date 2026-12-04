"""Shared by the chat scripts: headers (they carry API keys) go into a private curl config file, never onto a command line."""
import tempfile


def curl_cfg(hdrs):
    """Writes the headers as `header = "Name: value"` lines (mode 0600, mkstemp) and returns the file name for `curl -K`."""
    f = tempfile.NamedTemporaryFile(mode='w', suffix='.curl', delete=False)
    for h in hdrs:
        f.write('header = "' + h.replace('\\', '\\\\').replace('"', '\\"') + '"\n')
    f.close()
    return f.name
