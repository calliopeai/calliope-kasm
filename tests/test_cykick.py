import fcntl
import hashlib
import importlib.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'src' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

verify = load('verify_cykick')
session = load('cykick_session')

class PackageChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.package = Path(self.temp.name) / 'cykick.deb'
        self.package.write_bytes(b'fixture')
        self.digest = hashlib.sha256(b'fixture').hexdigest()

    def metadata(self, command, **_kwargs):
        return {'Package':'cykick', 'Version':'0.2.0', 'Architecture':'arm64'}[command[-1]] + '\n'

    def test_exact_package(self):
        with patch.object(verify.subprocess, 'check_output', side_effect=self.metadata):
            self.assertEqual(verify.verify(self.package, '0.2.0', self.digest, 'arm64')['architecture'], 'arm64')

    def test_checksum_fails_before_package_tools(self):
        with patch.object(verify.subprocess, 'check_output') as call:
            with self.assertRaisesRegex(ValueError, 'checksum'):
                verify.verify(self.package, '0.2.0', '0'*64, 'arm64')
            call.assert_not_called()

    def test_metadata_cannot_switch_product_version_or_architecture(self):
        for field in ['Package', 'Version', 'Architecture']:
            def metadata(command, **kwargs):
                return 'wrong\n' if command[-1] == field else self.metadata(command, **kwargs)
            with self.subTest(field=field), patch.object(verify.subprocess, 'check_output', side_effect=metadata):
                with self.assertRaisesRegex(ValueError, 'mismatch'):
                    verify.verify(self.package, '0.2.0', self.digest, 'arm64')

    def test_missing_unpinned_and_unsupported_inputs_fail(self):
        for version, digest, arch in [('', self.digest, 'arm64'), ('latest', self.digest, 'arm64'), ('0.2.0','', 'arm64'), ('0.2.0',self.digest,'riscv64')]:
            with self.subTest(version=version, arch=arch), self.assertRaises(ValueError):
                verify.verify(self.package, version, digest, arch)

class SessionChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)

    def test_private_profiles_are_separate_and_node_mode_is_removed(self):
        first = self.home / 'first'; second = self.home / 'second'; first.mkdir(); second.mkdir()
        a, pa = session.profile_environment({'HOME':str(first),'ELECTRON_RUN_AS_NODE':'1'})
        b, pb = session.profile_environment({'HOME':str(second)})
        self.assertNotEqual(pa, pb)
        self.assertEqual(pa.stat().st_mode & 0o777, 0o700)
        self.assertNotIn('ELECTRON_RUN_AS_NODE', a)

    def test_foreign_or_public_profile_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'remain'):
            session.profile_environment({'HOME':str(self.home), 'XDG_CONFIG_HOME':str(self.home.parent)})
        config = self.home / '.config'; config.mkdir(); private = config / 'cykick'; private.mkdir(mode=0o755)
        with self.assertRaisesRegex(ValueError, 'private'):
            session.profile_environment({'HOME':str(self.home)})
        private.rmdir(); private.symlink_to(self.home)
        with self.assertRaisesRegex(ValueError, 'private'):
            session.profile_environment({'HOME':str(self.home)})

    def test_root_is_refused(self):
        with patch.object(session.os, 'geteuid', return_value=0), self.assertRaisesRegex(ValueError, 'not root'):
            session.profile_environment({'HOME':str(self.home)})

    def test_cli_uses_same_private_native_profile_and_bundled_runtime(self):
        with patch.dict(os.environ, {'HOME':str(self.home), 'PYTHONHOME':'foreign'}, clear=True), patch.object(sys, 'argv', ['session', '--cli', 'brain', '--help']), patch.object(session.os, 'execve', side_effect=SystemExit(0)) as execute:
            with self.assertRaises(SystemExit): session.main()
        executable, arguments, env = execute.call_args.args
        self.assertEqual(str(executable), '/opt/Cykick/resources/native-runtime/bin/cy')
        self.assertEqual(arguments, ['cy', 'brain', '--help'])
        self.assertEqual(env['HERMES_HOME'], str(self.home.resolve()/'.config/cykick/native-profile'))
        self.assertNotIn('PYTHONHOME', env)

    def test_duplicate_launcher_does_not_spawn(self):
        lock = self.home / 'lock'
        with lock.open('w') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with patch.object(session.subprocess, 'Popen') as start:
                self.assertEqual(session.supervise(['unused'], {}, lock), 0)
                start.assert_not_called()

    def run_signaled(self, ignore=False):
        ready, stopped = self.home/'ready', self.home/'stopped'
        child = 'import signal,time,pathlib; signal.signal(signal.SIGTERM,' + ('signal.SIG_IGN' if ignore else 'lambda *_:(pathlib.Path('+repr(str(stopped))+').touch(),exit(0))') + '); pathlib.Path('+repr(str(ready))+').touch(); time.sleep(60)'
        runner = 'import sys;sys.path.insert(0,'+repr(str(ROOT/'src'))+');from cykick_session import supervise;raise SystemExit(supervise('+repr([sys.executable,'-B','-c',child])+',dict(__import__("os").environ),'+repr(str(self.home/'lock'))+',shutdown_timeout=.3))'
        process = subprocess.Popen([sys.executable,'-B','-c',runner], env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
        try:
            deadline=time.monotonic()+5
            while not ready.exists() and process.poll() is None and time.monotonic()<deadline: time.sleep(.02)
            self.assertTrue(ready.exists()); process.send_signal(signal.SIGTERM)
            self.assertEqual(process.wait(timeout=5), 137 if ignore else 0)
            self.assertEqual(stopped.exists(), not ignore)
        finally:
            if process.poll() is None: process.kill();process.wait()

    def test_shutdown_reaches_owned_child(self): self.run_signaled()
    def test_unresponsive_child_is_stopped_within_deadline(self): self.run_signaled(ignore=True)

if __name__ == '__main__': unittest.main()
