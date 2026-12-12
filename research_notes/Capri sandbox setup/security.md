# Sandbox security

## What is in place

- Hardware-virtualized VM (`vz`, Virtualization.framework), so the guest is isolated from macOS by the hypervisor, not by a process sandbox.
- Only the session's workspace is mounted, writable, at a fixed guest path; the host home folder is not mounted (`backend-go/pkg/sandbox/base.yaml:4-6`, `lima.go:113-116`). Guest path hides the host username (`lima.go:20-21`).
- Secrets are passed per command over stdin, unset before the command runs, and redacted from the captured output (`lima.go:126-196`).
- The host API listens on `127.0.0.1` by default and requires a bearer token plus an allowed Host header (`backend-go/pkg/config/config.go:89`, `backend-go/pkg/api/token.go:29-40`, `api/api.go:147-160`), so the guest cannot reach it through Lima's host gateway.
- Base image tool downloads are pinned by SHA-256 (`base.yaml:57-60`, `73-92`).

## Weak points

1. **Root by design.** Commands run as root (`lima.go:132-134`, `base.yaml:52-53`). A malicious dependency or prompt injection can install anything, persist in the VM, and read every secret the current command gets.
2. **Open network.** The guest has outbound internet through Lima's user-mode networking. Anything in the workspace or any secret in the command's environment can be exfiltrated. There is no egress policy.
3. **Secrets are in the guest.** `run_github_command`/`run_gh_command` inject the GitHub token into a guest shell. Redaction protects what the model sees, not what the command can do.
4. **Long-lived copies.** A stopped VM and its workspace are kept 24 hours (`docs/sandbox.md:20-22`), so copies of repos and whatever the agent downloaded sit on disk. On this machine that is 383 GB across ~110 stopped VMs.
5. **The workspace is a live host mount.** virtiofs bugs would expose the host, but only that folder is shared.
6. **Base image provenance.** The Debian 13 image is resolved by Lima's template, not pinned by digest in this repo.

## Options

| Change | Effect | Cost |
| --- | --- | --- |
| Unprivileged user + narrow sudo allowlist | Limits persistence and blast radius | Medium; agent installs break where sudo is needed |
| Egress allowlist (proxy) or network off by default | Stops exfiltration; forces intentional network use | Medium; package installs need the allowlist |
| Token broker on the host (sandbox asks for a signed operation, never sees the token) | Removes the biggest secret from the guest | Large; moves git/gh into a host-side service |
| Read-only repo mount + writable overlay, committed out on approval | Agent can't alter the host copy | Medium; changes the workflow |
| Copy workspace in/out instead of virtiofs | No live host FS share | Small-medium; sync cost per command |
| cgroup limits in the guest | Protects the host from fork bombs/OOM | Small |
| `--force` stop and shorter retention | Less disk with sensitive data | Small; loses retry state |
| Pin the Debian image digest | Supply-chain integrity | Small |

## Recommendation

The VM boundary is the strong part; the weak part is that root plus open network makes the guest a trusted place for secrets. The highest-value change is a network policy (allowlist or off-by-default), then getting the GitHub token out of the guest. Running as non-root is worth it only if the install workflow can live with a sudo allowlist.
