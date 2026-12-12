# Removing the limactl dependency

## Today

`limactl` must be on the PATH, or the sandbox refuses to work:

- `NewLimaSandboxProvider` checks `exec.LookPath("limactl")` (`backend-go/pkg/sandbox/lima.go:64-69`).
- `DiscardSandbox`, `StopSandbox` silently do nothing without it (`provider.go:22-40`).
- The cleanup worker and `cleanup-sandboxes` fail without it (`cleanup.go:214-242`).
- Docs tell the user to install Lima (`docs/development.md:5`, `README.md:37`); the packaged app just adds Homebrew's paths to PATH (`ui/src-tauri/src/sidecar/utils.rs:176-190`, `sidecar/worker.rs:256-266`).

It is more than one binary: `base.yaml:5` uses `template:_images/debian-13`, and `limactl` runs a separate `hostagent` process and needs the guest agent. Homebrew's Lima 2.3.0 install is 108 MB, of which 13 MB is `share/lima` (guest agents and templates).

## Options

| Option | Removes the dependency? | Effort | Notes |
| --- | --- | --- | --- |
| Bundle Lima in the app (`externalBin` + `resources` for `share/lima`, prepend to PATH) | For the user, yes; still a child process | Small | ~50-100 MB app size, Apache-2.0, pin the version, needs a release/update path. Tauri already bundles the backend this way (`ui/src-tauri/tauri.conf.json:38`). |
| Import Lima as a Go library | No | Large | Lima's design still spawns `limactl hostagent` per VM; its packages are semi-internal. |
| Drive Virtualization.framework directly (`vz`, e.g. Code-Hex/vz) | Yes | Very large | Own VM lifecycle, disks, virtiofs, vsock, guest agent and networking. Highest risk, but also the only route to copy-on-write disks and a much faster boot. |
| libkrun via cgo | Yes | Large | MicroVM library with virtiofs/vsock; macOS/HVF support and guest image work are the risk. |
| Apple `container`/Containerization (macOS 26+) | No (another external tool) or yes via its framework | Large | Needs a recent macOS, and it is still a Linux VM per container. |
| Drop the VM (`sandbox-exec`) | Yes | Small | Deprecated and weaker; no Linux toolchain. Not a good trade for this app. |

## Recommendation

Bundle Lima first: it removes the user-facing dependency with a small, reversible change and no redesign. Only go direct-to-`vz` if the startup/disk problems in `startup-speed.md` become the priority, since that rewrite is also what would fix them.
