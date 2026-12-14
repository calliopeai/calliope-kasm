#!/usr/bin/env python3
"""Own one native Cykick process per Kasm user's persistent profile."""
import fcntl
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import time


def profile_environment(environment):
    if os.geteuid() == 0:
        raise ValueError('Cykick must run as the Kasm session user, not root')
    env = dict(environment)
    home = Path(env['HOME']).resolve(strict=True)
    if home.stat().st_uid != os.geteuid():
        raise ValueError('Kasm home must belong to the session user')
    config = Path(env.get('XDG_CONFIG_HOME') or home / '.config').resolve()
    if not config.is_relative_to(home):
        raise ValueError('Cykick configuration must remain in this user profile')
    private = config / 'cykick'
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    if private.is_symlink() or private.stat().st_uid != os.geteuid() or stat.S_IMODE(private.stat().st_mode) & 0o077:
        raise ValueError('Cykick profile must be private to the session user')
    env['XDG_CONFIG_HOME'] = str(config)
    env.pop('ELECTRON_RUN_AS_NODE', None)
    return env, private


def supervise(command, env, lock_path, shutdown_timeout=15):
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    child = None
    previous = {}
    stopping = None
    try:
        if os.fstat(descriptor).st_uid != os.geteuid():
            raise ValueError('Cykick session lock belongs to another user')
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        child = subprocess.Popen(command, env=env, start_new_session=True)
        def stop(signum, _frame):
            nonlocal stopping
            stopping = stopping or time.monotonic()
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signum)
                except ProcessLookupError:
                    pass
        for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            previous[signum] = signal.signal(signum, stop)
        while child.poll() is None:
            try:
                child.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                if stopping is not None and time.monotonic() - stopping > shutdown_timeout:
                    os.killpg(child.pid, signal.SIGKILL)
        return child.returncode if child.returncode >= 0 else 128 - child.returncode
    finally:
        if child is not None and child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
        for signum, handler in previous.items():
            signal.signal(signum, handler)
        os.close(descriptor)


def main():
    env, profile = profile_environment(os.environ)
    if sys.argv[1:2] == ['--cli']:
        runtime = Path('/opt/Cykick/resources/native-runtime')
        env.pop('PYTHONHOME', None)
        env['PYTHONPATH'] = os.pathsep.join(str(p) for p in (runtime / 'dependencies', runtime / 'engine', runtime / 'product', runtime / 'product/runtime'))
        env['HERMES_HOME'] = str(profile / 'native-profile')
        env['CYKICK_PRODUCT_ROOT'] = str(runtime / 'product')
        env['PATH'] = str(runtime / 'bin') + os.pathsep + env.get('PATH', '')
        os.execve(runtime / 'bin/cy', ['cy', *sys.argv[2:]], env)
    if not env.get('DBUS_SESSION_BUS_ADDRESS'):
        raise ValueError('A session D-Bus is required for encrypted credential storage')
    subprocess.run(['gnome-keyring-daemon', '--start', '--components=secrets'], env=env, stdout=subprocess.DEVNULL, check=True)
    return supervise(['/opt/Cykick/cykick', '--password-store=gnome-libsecret', '--user-data-dir=' + str(profile)], env, profile / '.kasm-session.lock')


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit('Cykick could not start: ' + str(error))
