#!/usr/bin/env python3
"""Verify an explicitly supplied native package before any privileged install."""
import argparse
import hashlib
import re
import subprocess
from pathlib import Path


def verify(package, version, sha256, architecture=None):
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9.-]+)?', version):
        raise ValueError('Supply the qualified Cykick version explicitly')
    if not re.fullmatch(r'[0-9a-f]{64}', sha256):
        raise ValueError('Supply the qualified package SHA-256 explicitly')
    package = Path(package)
    digest = hashlib.sha256()
    with package.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    actual = digest.hexdigest()
    if actual != sha256:
        raise ValueError('Cykick package checksum mismatch')
    architecture = architecture or subprocess.check_output(['dpkg', '--print-architecture'], text=True).strip()
    if architecture not in ('amd64', 'arm64'):
        raise ValueError('Unsupported Cykick architecture')
    for field, expected in [('Package', 'cykick'), ('Version', version), ('Architecture', architecture)]:
        actual = subprocess.check_output(['dpkg-deb', '--field', str(package), field], text=True).strip()
        if actual != expected:
            raise ValueError('Cykick package ' + field.lower() + ' mismatch')
    return {'version': version, 'architecture': architecture, 'sha256': sha256}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', required=True)
    parser.add_argument('--version', required=True)
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    try:
        result = verify(args.package, args.version, args.sha256)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, str(error) + '\n')
    print('Verified Cykick {version} ({architecture})'.format(**result))
