# The sandbox

Every task run and every chat gets its own [Lima](https://lima-vm.io) VM. It's a fresh clone of a Debian 13 image that comes with Python, Go, Node.js (with npm and pnpm), Rust and the usual build tools.

Here's the deal:

- The VM only sees that session's folder under `~/.capri/sandbox` (`~/.capri-dev/sandbox` when running from source). Inside the VM it shows up at `/Users/capri/.capri/sandbox/<id>`, so your macOS username stays hidden. Your home folder stays out of reach.
- Inside the VM the agent is root, so it can install whatever it needs.
- When a task run ends, its VM is stopped and kept, so retrying the task starts where it left off instead of installing everything again. Unused VMs are tidied up after a day. A chat is different: it keeps its folder between replies but gets a new VM each time, so anything installed outside the folder disappears. Delete a chat and its folder goes with it.
- A chat's agent can create, edit and read tasks, their runs and their logs, and that needs no VM: it only reads and writes the database, so nothing reaches the chat's sandbox.
- The base image gets built the first time you need it, and again only when its template changes. The first run takes a while; later ones are quick.
- Your GitHub token is passed to each `run_github_command` and `run_gh_command` call, never saved to disk. That tool refuses force-pushes and pushes to the default branch, including when the command sets a variable or a shell keyword in front of it, such as `CI=1 git push --force origin main` or `if true; then git push --force origin main; fi`, or writes it on a later line. Commands run with `run_command` get no token.
- Commits are authored as Capri, not as you, and the agent can't set another identity or pass `--author` through `run_github_command`. Pull requests it opens end with `Authored by: Capri` and a `capri://tasks/{id}` and `capri://runs/{id}` link for a task run, or a `capri://chats/{id}` one for a chat, labelled with the first 5 characters of each id. The links are there unless `Task/Chat info in Pull Request` is off in Settings → GitHub, which leaves `Authored by: Capri` on its own. That last part is the prompt's doing, not the tool's, so it isn't enforced like the commit identity. Git commands run with either command tool: `run_github_command` adds credentials and the Capri identity, while `run_command` runs them as written. Chaining, pipes, redirects, globs and variables work there as in a shell: credentials are added to the git commands only, and the rest of the command is left as it was written.
- The secrets you save under **Settings → Secrets** are in the environment of each command, without their values going to the model or into the command line. Turn the sandbox off and they're no longer set.

## Turning it off

You can switch the sandbox off in Settings. Just know that commands then run right on your Mac, as you, with access to everything you have. Only do this with repos and models you trust.

## Cleaning up

The cleanup worker looks after this for you: it runs with the app and every hour deletes the VMs and folders nothing has touched for 24 hours, skipping chats and runs you still have.

If something crashes, a VM or folder might get left behind. Run `go run ./cmd/capri cleanup-sandboxes` in `backend-go/` to see what's lying around, and add `--delete` to sweep it up. Details in [backend-go/README.md](../backend-go/README.md#sandbox-cleanup).

Curious how it all works under the hood? See [architecture.md](architecture.md#sandbox-design-and-implementation).
