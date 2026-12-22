"""Check that libvirt's software TPM helpers can load before starting a VM."""

import subprocess


class TpmError(RuntimeError):
    """A software TPM dependency needs attention on the host."""


def check(runner=None):
    """Run both helpers with a short limit; runner is injectable for tests."""
    runner = runner or subprocess.run
    for tool in ("swtpm", "swtpm_setup"):
        try:
            result = runner([tool, "--version"], capture_output=True, text=True, timeout=3)
        except FileNotFoundError as e:
            raise TpmError(f"The software TPM is not installed ({tool}). Install the swtpm package, then try again.") from e
        except subprocess.TimeoutExpired as e:
            raise TpmError(f"The software TPM cannot start ({tool}): timed out. Windows mode needs it. Update the system in Settings > Updates, then try again.") from e
        except OSError as e:
            reason = str(e).splitlines()[0]
            raise TpmError(f"The software TPM cannot start ({tool}): {reason}. Windows mode needs it. Update the system in Settings > Updates, then try again.") from e
        if result.returncode:
            reason = next((line.strip() for line in (result.stderr or "").splitlines() if line.strip()),
                          f"exited with status {result.returncode}")
            raise TpmError(f"The software TPM cannot start ({tool}): {reason}. Windows mode needs it. Update the system in Settings > Updates, then try again.")
