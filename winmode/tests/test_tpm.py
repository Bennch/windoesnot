import subprocess
import unittest
from types import SimpleNamespace
from unittest import mock

from winmode import i18n, setup, tpm, virsh


class SoftwareTpmPreflight(unittest.TestCase):
    def test_both_helpers_run_with_timeout(self):
        runner = mock.Mock(return_value=SimpleNamespace(returncode=0, stderr=""))
        tpm.check(runner)
        self.assertEqual([call.args[0] for call in runner.call_args_list],
                         [["swtpm", "--version"], ["swtpm_setup", "--version"]])
        self.assertTrue(all(call.kwargs == {"capture_output": True, "text": True, "timeout": 3}
                            for call in runner.call_args_list))

    def test_missing_binary_names_package(self):
        for tool in ("swtpm", "swtpm_setup"):
            def runner(args, **kwargs):
                if args[0] == tool:
                    raise FileNotFoundError(tool)
                return SimpleNamespace(returncode=0, stderr="")
            with self.subTest(tool=tool), self.assertRaises(tpm.TpmError) as raised:
                tpm.check(runner)
            self.assertIn(f"({tool})", str(raised.exception))
            self.assertIn("swtpm package", str(raised.exception))

    def test_failure_uses_first_stderr_line_and_translates(self):
        runner = mock.Mock(return_value=SimpleNamespace(returncode=1, stderr="libssl.so.3: version not found\nmore details"))
        with self.assertRaises(tpm.TpmError) as raised:
            tpm.check(runner)
        message = str(raised.exception)
        self.assertIn("libssl.so.3: version not found", message)
        self.assertNotIn("more details", message)
        self.assertIn("Der Software-TPM startet nicht", i18n.localize(message, "de"))
        self.assertIn("libssl.so.3: version not found", i18n.localize(message, "de"))
        self.assertIn("Der Software-TPM ist nicht installiert", i18n.localize(
            "The software TPM is not installed (swtpm). Install the swtpm package, then try again.", "de"))

    def test_timeout_and_empty_stderr(self):
        with self.assertRaisesRegex(tpm.TpmError, "timed out"):
            tpm.check(lambda *args, **kwargs: (_ for _ in ()).throw(subprocess.TimeoutExpired(args[0], 3)))
        with self.assertRaisesRegex(tpm.TpmError, "exited with status 2"):
            tpm.check(lambda *args, **kwargs: SimpleNamespace(returncode=2, stderr=""))

    def test_vm_start_checks_before_virsh(self):
        with mock.patch.object(virsh.tpm, "check", side_effect=tpm.TpmError("TPM unavailable")), \
             mock.patch.object(virsh, "run") as run:
            with self.assertRaises(tpm.TpmError):
                virsh.start("test")
        run.assert_not_called()

    def test_setup_worker_reports_tpm_failure_without_retries(self):
        worker = setup.Setup.__new__(setup.Setup)
        worker.svc = SimpleNamespace(state={"setup": {"stage": "install"}})
        worker.save = mock.Mock()
        worker.stages = mock.Mock(side_effect=tpm.TpmError("TPM unavailable"))
        worker.fail_with = mock.Mock()
        worker.recover = mock.Mock()
        worker.attempts()
        worker.recover.assert_not_called()
        problem = worker.fail_with.call_args.args[0]
        self.assertEqual(problem.text, "TPM unavailable")
        self.assertFalse(problem.retry)


if __name__ == "__main__":
    unittest.main()
