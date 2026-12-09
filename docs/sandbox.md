# Sandbox

Each task run and each chat gets its own [Lima](https://lima-vm.io) VM, cloned from a Debian 13 base image with Python, Go, Node.js, Rust, and common build tools.

- The VM mounts only the session's folder under `~/.capri/sandbox`. Your home folder is not mounted.
- The agent runs commands as root inside the VM.
- The VM is stopped and deleted when the run ends. A chat keeps its folder between replies, but not its VM, so packages installed outside the folder are lost.
- The base image is built once, on first use, and rebuilt when its template changes.
- GitHub credentials are added to each git command, not written to disk, and force-pushes or pushes to the default branch are refused.

## Turning it off

The sandbox can be turned off in Settings, but then commands run directly on your Mac as your user, with access to everything you can read and change. Only do that for repositories and models you trust.

## Cleanup

`uv run cleanup-sandboxes` in `backend/` lists VMs and folders left behind by crashes; add `--delete` to remove them. See [backend/README.md](../backend/README.md).

Implementation details: [architecture.md](architecture.md#sandbox-design-and-implementation).
