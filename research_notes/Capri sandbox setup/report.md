# Capri sandbox setup

How to remove the external `limactl` dependency, speed up VM spin-up and takedown, and harden the sandbox. Evidence and measurements are in the three notes next to this file.

## Today

- Each task run and chat gets a Lima VM (`vz`/Virtualization.framework, virtiofs mount, 4 vCPU, 4 GiB RAM, 100 GiB sparse disk), cloned from a shared Debian 13 base VM and started lazily on the first command (`backend-go/pkg/sandbox/lima.go`).
- Only the session workspace is mounted, at a fixed guest path; the agent runs as root inside the VM.
- `limactl` must be installed by the user (Homebrew), and the app finds it through PATH.

## Findings

1. **The dependency is bigger than one binary.** `limactl` also needs its guest agents and templates (13 MB of `share/lima`), and `base.yaml` references Lima's Debian template. Bundling ~50-100 MB into the app is the cheap fix; embedding Lima as a library is not real (it still spawns a hostagent process).
2. **Disk, not boot, is the cost.** Each sandbox allocates ~3.3 GB, the base is 2.9 GB, and stopped VMs total 383 GB on this machine. `limactl clone` copies the base disk rather than using copy-on-write.
3. **Small avoidable overheads:** `limactl list --json` takes 0.43 s and runs several times per create/stop/discard; graceful stop can wait up to 120 s.
4. **Security is strong at the boundary, weak inside it.** The VM isolates well, the host API is unreachable from the guest (loopback + token), and secrets are redacted from output. But the agent is root with open network access, and the GitHub token lives in the guest, so exfiltration and persistence are both possible.
5. **Templates are pinned by hash, the Debian image is not.**

## Recommended order

| Step | Change | Why |
| --- | --- | --- |
| 1 | Bundle Lima (binary + `share/lima`) in the app | Removes the user-facing dependency with a small change |
| 2 | Cache the VM list; force-stop when the run is already interrupted | Removes 0.43 s per call and up to 120 s per stop |
| 3 | Add a network policy (allowlist or off by default) | Biggest security win; stops exfiltration |
| 4 | Small warm pool of started VMs | Seconds saved per context, bounded by RAM |
| 5 | Move the GitHub token out of the guest (host-side broker) | Removes the main secret from a root guest |
| 6 | Drive `vz` directly with copy-on-write disks | Fixes the 3.3 GB-per-VM clone and makes delete instant; the only route to real speed |

## Caveats

- Boot time was not measured, to avoid disturbing the running dev app; the disk figures and the `limactl list` time were measured on this machine (Lima 2.3.0).
- Recommendations 1-5 are code-level changes; 6 is a rewrite of the provider.
- No product code was changed; this is read-only research.
