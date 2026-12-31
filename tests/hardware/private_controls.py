"""Fictional inputs in disposable Git repositories, no device or signing access."""
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
from private_paths import work
import unittest
from unittest.mock import patch

import destination
import preflight as h
import private_paths as paths
import suite
import mobile
import report_paths


class Local(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=work())
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        root = patch.object(h, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        self.git("init", "-q")
        (self.root / ".gitignore").write_text("/test-inputs/\n/test-reports/\n")
        self.git("add", ".gitignore")
        self.commit()
        self.folder = paths.directory()
        self.plan = self.folder / "Handheld.xctestrun"
        host = "__TESTROOT__/Debug-iphoneos/Handheld-Runner.app"
        self.target = dict(TestHostBundleIdentifier=destination.RUNNER, TestBundlePath=destination.BUNDLE,
                           BlueprintName="Handheld", ProductModuleName="Handheld", IsUITestBundle=True,
                           IsXCTRunnerHostedTestBundle=True, UseUITargetAppProvidedByTests=True,
                           TestHostPath=host, DependentProductPaths=[host, host + "/PlugIns/Handheld.xctest"])

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, timeout=8)

    def commit(self):
        self.git("-c", "user.name=Fixture", "-c", "user.email=f@example.invalid",
                 "-c", "commit.gpgSign=false", "-c", "core.hooksPath=/dev/null", "commit", "-qm", "fixture")

    def write(self):
        self.plan.write_bytes(plistlib.dumps(dict(TestConfigurations=[dict(TestTargets=[self.target])])))
        self.plan.chmod(0o600)

    def prepare(self):
        return destination.prepare(self.plan, self.folder)

    def test_default_fallback_and_explicit(self):
        local = self.folder / "h01.json"
        with patch.object(Path, "home", return_value=self.root.parent):
            self.assertEqual(suite.options([]).config, self.root.parent/".dog-tracking/h01.json")
            local.write_text("{}")
            local.chmod(0o600)
            self.assertEqual(suite.options([]).config, local)
            other = self.root.parent / "explicit.json"
            self.assertEqual(suite.options(["--config", str(other)]).config, other)
            local.chmod(0o644)
            with self.assertRaises(h.Missing):
                paths.config()

    def test_ignored_original_and_no_reuse_of_prepared_copy(self):
        self.write()
        before = self.plan.read_bytes()
        result = self.prepare()
        self.assertTrue(plistlib.loads(result.read_bytes())["TestConfigurations"][0]["TestTargets"][0]["UseDestinationArtifacts"])
        self.assertEqual(self.plan.read_bytes(), before)
        result.chmod(0o600)
        with self.assertRaises(h.Missing):
            destination.prepare(result, self.folder)

    def test_local_mapping_never_triggers_install(self):
        device = dict(identifier="wired", hardwareProperties=dict(udid="a"*24),
                      connectionProperties=dict(transportType="wired"))
        (self.folder/"h01.json").write_text("{}")
        with patch.dict(os.environ, {"DOG_TRACKING_INSTALLED_XCTESTRUN": ""}), \
                patch.object(h, "core_device", return_value=dict(devices=[device])), \
                patch.object(mobile.report_paths, "evidence", return_value=self.root/"unused"), \
                patch.object(paths, "work", return_value=self.folder), \
                patch.object(mobile.subprocess, "Popen") as launch:
            del os.environ["DOG_TRACKING_INSTALLED_XCTESTRUN"]
            with self.assertRaisesRegex(h.Missing, "original installed"):
                mobile.physical_test({"iphone_identifier": "wired"}, "testLivePeer")
            launch.assert_not_called()

    def test_evidence_in_run_and_work_cleanup(self):
        self.write()
        run = report_paths.reserve(self.root)
        run.activate("H02")
        device = dict(identifier="wired", hardwareProperties=dict(udid="a"*24),
                      connectionProperties=dict(transportType="wired"))
        real = subprocess.Popen
        with patch.dict(os.environ, {}, clear=False), patch.object(h, "core_device", side_effect=[
                dict(devices=[device]), dict(passcodeRequired=False),
                dict(apps=[dict(bundleIdentifier=destination.RUNNER)])]), \
                patch.object(mobile.subprocess, "Popen", wraps=subprocess.Popen) as popen:
            os.environ.pop("DOG_TRACKING_INSTALLED_XCTESTRUN", None)
            # Inspect command creation only. No tool or device launch.
            def intercept(args, **kwargs):
                if args[0] == "xcodebuild":
                    bundle = Path(args[args.index("-resultBundlePath")+1])
                    self.assertTrue(bundle.is_relative_to(run.folder/"H02/evidence"))
                    self.assertTrue(Path(args[args.index("-xctestrun")+1]).is_relative_to(self.folder/"work"))
                    self.assertIn("test-without-building", args)
                    raise h.Missing("intercepted")
                return real(args, **kwargs)
            popen.side_effect = intercept
            with self.assertRaisesRegex(h.Missing, "intercepted"):
                mobile.physical_test({"iphone_identifier":"wired"}, "testLivePeer")
        self.assertEqual(list((self.folder/"work").iterdir()), [])
        self.assertEqual(run.case_folder("H02"),run.folder/"H02")

    def test_report_boundary(self):
        reports = self.root/"test-reports"
        outside = self.root/"outside"
        outside.mkdir()
        reports.symlink_to(outside)
        with self.assertRaises(OSError):
            report_paths.reserve(self.root)
        self.assertFalse(list(outside.iterdir()))
        reports.unlink()
        run = report_paths.reserve(self.root)
        (run.folder/"H02").symlink_to(outside)
        run.activate("H02")
        with self.assertRaises(OSError):
            report_paths.evidence()
        self.assertFalse(list(outside.iterdir()))
        (reports/"fake").write_text("fixture")
        self.git("add", "-f", "test-reports/fake")
        with self.assertRaises(OSError):
            report_paths.reserve(self.root)

    def test_tracked_or_staged(self):
        self.write()
        self.git("add", "-f", "test-inputs/hardware/Handheld.xctestrun")
        with self.assertRaises(h.Missing):
            self.prepare()
        self.commit()
        self.git("rm", "--cached", "test-inputs/hardware/Handheld.xctestrun")
        with self.assertRaises(h.Missing):
            self.prepare()

    def test_exclusion_removed(self):
        self.write()
        (self.root/".gitignore").write_text("")
        with self.assertRaises(h.Missing):
            self.prepare()

    def test_ownership_permissions_and_links(self):
        self.write()
        with patch.object(os, "getuid", return_value=os.getuid()+1), self.assertRaises(h.Missing):
            self.prepare()
        self.plan.chmod(0o644)
        with self.assertRaises(h.Missing):
            self.prepare()
        self.plan.chmod(0o600)
        alias = self.folder/"alias.xctestrun"
        alias.symlink_to(self.plan)
        with self.assertRaises(h.Missing):
            destination.prepare(alias, self.folder)
        self.folder.chmod(0o755)
        with self.assertRaises(h.Missing):
            self.prepare()

    def test_other_path_and_wrong_original(self):
        self.write()
        other = self.root/"other.xctestrun"
        other.write_bytes(self.plan.read_bytes())
        other.chmod(0o600)
        with self.assertRaises(h.Missing):
            destination.prepare(other, self.folder)
        for key in ("TestHostPath", "ProductModuleName", "TestHostBundleIdentifier", "TestBundlePath"):
            with patch.dict(self.target, {key: "wrong"}):
                self.write()
                with self.assertRaises(h.Missing):
                    self.prepare()


if __name__ == "__main__":
    unittest.main()
