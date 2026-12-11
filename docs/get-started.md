# Get started

Let's get Capri up and running. It takes about ten minutes, most of it waiting for the first sandbox to build.

## 1. Install it

You'll need a Mac, with Apple silicon or Intel.

1. Install [Lima](https://lima-vm.io), which runs the sandbox VMs: `brew install lima`.
2. Grab the latest `.dmg` for your Mac from the [GitHub releases](https://github.com/danangan/capri.code/releases): `arm64` for Apple silicon, `x64` for Intel. Then install it like any other app.
3. Open capri.

Prefer building it yourself? See [development.md](development.md).

## 2. Set it up

Open **Settings → General** in the sidebar and fill in a few cards.

### LLM server (required)

Capri works with any OpenAI-compatible server: a hosted provider, or something local like [Ollama](https://ollama.com) or [LM Studio](https://lmstudio.ai).

- **API URL**: your server's base URL, such as `http://localhost:11434/v1`.
- **API key**: if your server wants one.

Hit save. Until this works, chats and tasks will point you back here.

### Agent

Pick the model new chats and tasks start with. You can still switch models per chat or task.

Capri asks your LLM server how much each model can take (its context window) and fits long chats to it. vLLM, Ollama, LM Studio, llama.cpp and OpenRouter tell it; most hosted APIs don't, and then Capri assumes 200,000 tokens. If your model takes less, set the right number under **Context windows**, or long chats can fail once they outgrow it.

### GitHub

Paste a GitHub [personal access token](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens) so the agent can clone your repos, push branches and open pull requests. A classic token needs the `repo` scope. A fine-grained one needs write access to **Contents**, **Pull requests** and **Issues** on the repos you want.

### Quitting

Close the window or choose **Quit** with a task or a chat reply still running, and capri asks first: quitting would interrupt it. Choose **Quit** to go ahead anyway — the interrupted task picks itself back up the next time you open capri. Choose **Cancel** to stay put. Ticked **Don't show me again** and it won't ask next time; bring the warning back under **Settings → General → Quitting**.

### Sandbox

It's on by default, and it should stay on. Each chat and task gets its own VM, so nothing the agent runs touches your files. The very first one builds the base image, so give it a few minutes. A finished task's VM sticks around for a day, so a retry doesn't start from scratch. More in [sandbox.md](sandbox.md).

### Secrets (optional)

Some commands need a key. Save it once under **Settings → Secrets**: give it a name like `OPENAI_API_KEY`, say what it's for, and paste the value. Capri keeps it encrypted and never shows it again, so you don't have to paste it into a task every time.

The agent's commands then find each one in the environment, so a task or chat can use it without you pasting it in: the agent sees a variable's name in its instructions and reads `$OPENAI_API_KEY` where it needs it. The values never reach the model, and what a command prints has them redacted. This needs the sandbox: with it off, commands run on your own computer without the secrets.

### API integrations (optional)

Want the agent to talk to Jira, Linear or your own API? Go to **Settings → API integrations**, add a name, a description (so the agent knows when to use it), a base URL and a secret. The agent calls it with curl, and never sees the secret.

### Skills (optional)

Skills are little instruction files for certain kinds of work. If you have some, open **Skills** in the sidebar, add the folder that holds them, and Capri will pick one up when it fits. Skills can tell the agent to run commands, so only add ones from people you trust, and read them first.

## 3. Chat with it

Chats are for back-and-forth work: asking questions about a codebase, planning a change, or making one together.

1. Click **New chat** in the sidebar.
2. Optionally pick **Repositories** and a model.
3. Type your message and send it.

A few things to know:

- The agent works in the chat's own sandbox. Files in its folder stick around between replies, but anything installed outside it doesn't.
- You can set a task up by describing it: "check the dependencies every Monday at 9 and bump the patch versions". The agent creates the task for you, or edits one you name, with the same fields and checks as the task form. A field it gets wrong comes back to it to fix, and it can't change a task's status, pin or disabled state. Once it's done, the task runs like any other.
- Hit **Stop** to cut a reply short.
- Use the **⋯** menu on a chat to rename, pin or delete it. The same menu shows up next to it in the sidebar, and you can drag pinned items to reorder them.

## 4. Hand it a task

Tasks are for work you want done in the background, once or on a schedule.

1. Click **New task** in the sidebar.
2. Pick **Repositories** (optional) and a **Type**:
   - **One-time** runs right away.
   - **Scheduled** runs every few minutes or hours, daily, or weekly on the days you pick, in your computer's time zone. Every few minutes or hours counts from :00 or 00:00, not from when you save it. Schedules only run while Capri is open, and nap while your Mac sleeps. Anything that came due while it was closed runs once when you open it.
3. Write the **Instruction**, like "Bump the minor versions of our npm dependencies and fix whatever breaks". Be as specific as you'd be with a teammate.
4. Optionally add a **Title** to make the task easier to spot, and open **Advanced** to set a **Timeout** (in minutes) or a **System prompt** to give the agent a role or an output format.
5. Create it.

When the task changes code, it pushes a `capri/<short-name>` branch and opens a draft pull request if you asked for one. It never pushes to your default branch.

### Keeping an eye on it

Open a task to see its runs. Each run shows its model, when it started, how long it took and what it used, with an **Activity** tab for what the agent is up to and a **Result** tab for what it reported. **See logs** opens every step of the run on its own page.

A run also has a page of its own, which **Open run** opens: the same details, its result or error, the first few things it logged, and a **Back to task** button. The page has its own address, so reloading it shows that run again instead of the task, and a link can point straight at it.

From the task page you can:

- **Cancel** a run in progress. The agent stops after its current step.
- **Retry** a failed or cancelled run, or **Run again** after a successful one.
- **Disable** a scheduled task to pause it, and **Enable** it to pick back up.
- **Edit** the task, or delete it from the **⋯** menu.
- Pin a task from the sidebar's **⋯** menu, or with **Pin** on the task page, so it stays at the top.

**Tasks** in the sidebar lists everything, with search and status filters. You can also control how many tasks run at once under **Settings → General** (**Tasks at once**, up to 5).

## Watching what it costs

**Usage** in the sidebar is your token bill: the total your tasks and chats have used, and a bar for each day, for the last 7, 14 or 30 days. A quiet day is a zero bar, not a hole, so you can tell a weekend from a day you never opened capri. For where the numbers come from, see [UI](../ui/README.md#usage).

## Tips

- Start small. A one-time task on a single repo is the quickest way to see how Capri thinks.
- Stuck on a weird failure? The run's **Logs** tab usually says why.
- Something left behind after a crash? See [cleaning up](sandbox.md#cleaning-up).
