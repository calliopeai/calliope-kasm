# Cykick native workspace qualification

Local implementation for Cykick issue 54. This is not a published Kasm image.
The registry and Desktop Suite do not advertise Cykick yet. Real Kasm acceptance,
per-user keyring prompts, Bedrock and both architecture variants must pass before
adding a catalog entry or release-dispatch path.

## Prepare a local image

Use a native Cykick DEB that has already passed its desktop qualification. Stage
that exact file as `.cykick-build/cykick.deb` (ignored by Git), record its SHA-256,
and pass the version and checksum explicitly:

```sh
mkdir -p .cykick-build
cp /path/to/qualified/cykick-linux-arm64-0.2.0.deb .cykick-build/cykick.deb
make build-arm64 PRODUCT=cykick CYKICK_VERSION=0.2.0 CYKICK_SHA256=<verified-sha256>
```

The version above is an invocation example, not an endorsed release. There is no
unqualified download or `latest` Cykick fallback. The image checks the bytes,
Debian package name, version and target architecture before running package
installation. Use an amd64 DEB with `build-amd64` and an arm64 DEB with
`build-arm64`. The Calliope base image remains governed by the existing Kasm base
build; record its resolved digest with the qualification evidence.

`make push PRODUCT=cykick` and `make build-multi PRODUCT=cykick` refuse publication.
No workflow matrix, workspace registry entry or Suite package is added by this
first implementation. This prevents an untested architecture being advertised.

## Runtime and credentials

Kasm starts `/dockerstartup/custom_startup.sh` after desktop readiness. It enters
a session D-Bus if needed, starts the Secret Service, and supervises the installed
native Cykick process as the Kasm user. The desktop launcher uses the same path.
`cy` in a terminal dispatches to the bundled native CLI and the same user profile.

- The app and bundled engine need no Docker socket, host Python or host Node.
- The profile is `${XDG_CONFIG_HOME:-$HOME/.config}/cykick`, private to the session
  user. Root execution, foreign configuration roots and public/symlinked profile
  directories are refused.
- A per-profile advisory lock prevents duplicate managed app launches. Shutdown
  reaches the owned process group; an unresponsive group is killed after 15 seconds.
- The Electron sandbox is retained. The Kasm host must support it; this image does
  not add `--no-sandbox` or fall back to plaintext credential storage.
- GNOME Keyring owns encrypted provider credentials. Unlock/create its collection
  through the desktop prompt. No password or provider key is baked into the image,
  read from the VNC password, or supplied as a default keyring password.

Configure Kasm persistence per identity, including the user's Cykick configuration,
keyring and work. Never share one writable home/profile volume between users.
Separate containers may use the same UID, so Unix mode bits alone do not isolate
an incorrectly shared volume. Keep brain enrollment explicit and use read-only
mounts or the supported remote authority; do not bake or copy live brain databases.
For Bedrock, use workload credentials or an explicit per-user AWS mount; do not
mount an operator's shared credentials into every session.

## Acceptance still required

1. Build and launch the exact image in an actual Kasm deployment, recording base,
   DEB and resulting image digests. Run the native sandbox check inside it.
2. Verify the encrypted-keyring first-use, unlock, restart and denial paths. Test
   provider setup, an actual Bedrock task, a local CLI action and brain enrollment.
3. Run two distinct persistent user sessions. Prove profile, work, credentials and
   brain access isolation, then stop/restart each without losing its state.
4. Verify shutdown and restart under the Kasm supervisor, resource use and image
   rollback. Qualify amd64 and arm64 separately before a multiarch manifest.
5. Only then wire the existing build/release workflow, registry and eventual Suite
   inclusion to those verified artifacts. Publication remains held separately.

Tests without an image build:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -v
```

The tests cover package verification, private profile selection, duplicate launch
and bounded signal forwarding. They do not stand in for Kasm session acceptance.

References: [Kasm custom-image contract](https://docs.kasm.com/docs/develop/how-to/workspaces-sessions/container-workspace/customization/building-images),
[Kasm startup supervisor](https://github.com/kasmtech/workspaces-core-images/blob/develop/src/common/startup_scripts/vnc_startup.sh).
