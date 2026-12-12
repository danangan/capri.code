# VM spin-up and takedown speed

## Today

- `Create`: `limactl clone` (full disk copy of the base VM) then `limactl start` (`backend-go/pkg/sandbox/lima.go:94-124`). The agent is told that "The VM starts on the first command and that takes a while" (`lima.go:71-76`).
- Every `Create`, `Stop` and `Discard` first runs `limactl list --json` through `vmStatus` (`lima.go:211-233`).
- `Stop`: graceful `limactl stop`, 120 s timeout (`lima.go:198-208`). `Discard`: `limactl delete --force`, 120 s (`lima.go:237-241`).
- Each VM: 4 vCPU, 4 GiB RAM, 100 GiB sparse disk. vmType is Lima's default (`vz` on macOS 13+), mount is virtiofs, and there is no `vmType`/`cpus`/`memory` override in the Lima config.
- Base provisioning runs on every boot but exits immediately thanks to `/etc/capri-sandbox` (`base.yaml:27-29`).
- A chat gets a new VM for each reply; a task run keeps its VM for retry (`docs/architecture.md#lifecycle`).

## Measured on this machine

| Item | Value |
| --- | --- |
| `limactl list --json` | 0.43 s (called several times per create/stop/discard) |
| Allocated disk per sandbox VM | ~3.3 GB |
| Base VM | 2.9 GB |
| Total `~/.lima` | 383 GB across ~110 stopped sandboxes |
| Lima version | 2.3.0 |

Boot time itself was not measured, to avoid disturbing the running dev app. It is Debian + systemd + sshd + virtiofs, so it is seconds to tens of seconds, not sub-second like snapshot microVMs.

## Options

| Option | Spin-up | Takedown | Cost |
| --- | --- | --- | --- |
| Warm pool of started VMs | Seconds (already running) | Reuse replaces delete | RAM: 4 GiB per warm VM; needs a checkout/reset step |
| Copy-on-write disk (APFS `clonefile` or qcow2 backing file) | Removes the 3 GB clone | Delete is instant | Not exposed by `limactl clone`; needs vz-direct or a Lima patch |
| Reuse VMs across chat replies instead of discarding each time | Large | Large | Weaker isolation between replies; reset the workspace |
| Cache `limactl list` (0.43 s per call) | Small | Small | Small |
| `limactl stop --force` (or pause) instead of graceful stop | - | Faster | Loses in-flight guest state; the run is already interrupted |
| Smaller VMs (2 vCPU, 2 GiB, 20 GiB disk) | Slightly faster | Less to delete | Less parallelism per VM |
| Snapshot/restore | Best | Best | `vz` exposes no public snapshot API; Firecracker-style restore isn't available in Lima |
| vz-direct with virtiofs + vsock | Best controllable | Best (CoW) | The rewrite from `bundling.md` |

## Recommendation

Short term: cache the VM list, stop gracefully only when a run can still be saved, and add a small warm pool for the common case (one or two concurrent tasks). Medium term: the disk copy and the stopped-VM accumulation (383 GB) are the real costs, and both need copy-on-write disks, which means driving `vz` directly rather than through `limactl clone`.
