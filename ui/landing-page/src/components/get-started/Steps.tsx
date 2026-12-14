import { ArrowUpRight, BrainCircuit, Laptop, Terminal } from 'lucide-react'
import type { ComponentType, ReactNode } from 'react'
import { GITHUB_URL } from '../../links'
import { GitHubIcon } from '../GitHubIcon'

export function Steps() {
  return (
    <div className="mx-auto max-w-4xl px-5 pb-20 sm:px-8">
      <Step id="prerequisites" number={1} title="Prerequisites">
        <p className="text-muted-foreground text-sm leading-6">
          Two things first: somewhere for the sandbox to run, and a Mac it supports.
        </p>

        <div className="grid gap-4 sm:grid-cols-2">
          <Card icon={Terminal} title="Lima">
            Every task and chat gets its own Lima VM. Install it with Homebrew, or grab the
            installer from <External href="https://lima-vm.io">lima-vm.io</External>.
            <code className="bg-muted mt-3 block rounded px-2.5 py-1.5 font-mono text-xs">
              brew install lima
            </code>
          </Card>
          <Card icon={Laptop} title="Supported OS">
            macOS on Apple silicon (arm64) or Intel (x64). The button above picks the DMG that
            matches your chip. We test on Apple silicon; the Intel build is newer.
          </Card>
        </div>
      </Step>

      <Step id="integrations" number={2} title="Setting up integration">
        <p className="text-muted-foreground text-sm leading-6">
          Open <Ui>Settings</Ui> in the sidebar. Two cards there and you're ready to work.
        </p>

        <div className="grid gap-4 sm:grid-cols-2">
          <Card icon={BrainCircuit} title="LLM API providers">
            Any OpenAI-compatible server works: a hosted API, or something on your Mac like{' '}
            <External href="https://ollama.com">Ollama</External> or{' '}
            <External href="https://lmstudio.ai">LM Studio</External>. Add as many as you like.
            <ul className="mt-3 grid gap-1.5">
              <li>
                <Ui>Provider</Ui>: <Ui>OpenCode Go</Ui>, <Ui>Anthropic</Ui> or{' '}
                <Ui>OpenAI-compatible endpoint</Ui> for everything else. Picking one fills in its
                label and URL for you.
              </li>
              <li>
                <Ui>Label</Ui>: its models are listed under it when you pick a model. Handy if you
                have two subscriptions from the same provider.
              </li>
              <li>
                <Ui>API URL</Ui>: the server's base URL, such as{' '}
                <code className="font-mono text-xs">http://localhost:11434/v1</code>.
              </li>
              <li>
                <Ui>API key</Ui>: only if your server wants one.
              </li>
            </ul>
            Then pick the model new chats and tasks start with under <Ui>Agent</Ui>. Until this
            works, chats and tasks point you back to Settings.
          </Card>
          <Card icon={GitHubIcon} title="GitHub">
            Paste a{' '}
            <External href="https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens">
              personal access token
            </External>{' '}
            so the agent can clone repos, push branches and open pull requests. A classic token
            needs the <code className="font-mono text-xs">repo</code> scope. A fine-grained one
            needs write access to <Ui>Contents</Ui>, <Ui>Pull requests</Ui> and <Ui>Issues</Ui>.
            It's used for the API and for git over HTTPS, and stored encrypted.
            The agent adds it to the git commands it runs and to nothing else, so the rest
            of a command it writes, like a pipe with <code className="font-mono text-xs">head</code> or a
            redirect to a file, works the way you would type it.
          </Card>
        </div>

        <Note>
          Capri asks your LLM providers how much each model can take, and fits long chats to that.
          vLLM, Ollama, LM Studio, llama.cpp and OpenRouter tell it; most hosted APIs don't, and
          then Capri assumes 200,000 tokens. If your model takes less, set the right number under{' '}
          <Ui>Context windows</Ui>.
        </Note>

        <Note>
          The sandbox is on by default, and it should stay on: every chat and task gets its own VM,
          so nothing the agent runs touches your files. The first one builds the base image, so give
          it a few minutes. A finished task's VM sticks around for a day, so a retry doesn't start
          from scratch. More in{' '}
          <External href={`${GITHUB_URL}/blob/main/docs/sandbox.md`}>the sandbox guide</External>.
        </Note>

        <div className="border-border bg-card/40 mt-2 rounded-xl border p-5">
          <h3 className="font-heading text-sm font-semibold">Optional</h3>
          <ul className="text-muted-foreground mt-3 grid gap-2 text-sm leading-6">
            <li>
              <Ui>Secrets</Ui>: save a key once under Settings → Secrets, and the agent's commands
              find it in the environment. It sees the name, never the value, and what a command
              prints has it redacted. This needs the sandbox: with it off, commands run on your own
              Mac without the secrets.
            </li>
            <li>
              <Ui>API integrations</Ui>: point the agent at Jira, Linear or your own API with a
              name, description, base URL and secret. It calls them with curl and never sees the
              secret.
            </li>
            <li>
              <Ui>Skills</Ui>: add a folder under Skills and Capri picks up the instruction files
              that fit the work. Skills can tell the agent to run commands, so only add ones you
              trust, and read them first.
            </li>
          </ul>
        </div>

        <Note>
          Closing the window or choosing <Ui>Quit</Ui> with a task or a chat reply still running
          asks first: quitting would interrupt it. <Ui>Quit</Ui> goes ahead anyway, and the
          interrupted task picks itself back up the next time you open Capri. <Ui>Cancel</Ui> stays
          put. Tick <Ui>Don't show me again</Ui> to skip the warning, and turn{' '}
          <Ui>Warn me before quitting</Ui> back on under <Ui>Settings → General → Quitting</Ui>.
        </Note>
      </Step>

      <Step id="task" number={3} title="Create your first agentic task">
        <p className="text-muted-foreground text-sm leading-6">
          Tasks are work you hand off and walk away from: once, or on a schedule.
        </p>

        <Instruction
          items={[
            <>
              Click <Ui>New task</Ui> in the sidebar.
            </>,
            <>
              Pick <Ui>Repositories</Ui> (optional) and a <Ui>Type</Ui>: <Ui>One-time</Ui> runs
              right away. <Ui>Scheduled</Ui> runs every few minutes or hours, daily, or weekly on
              the days you pick, in your computer's time zone. Every few minutes or hours counts
              from :00 or 00:00, not from when you save it.
            </>,
            <>
              Write the <Ui>Instruction</Ui>, as specific as you'd be with a teammate: "Bump the
              minor versions of our npm dependencies and fix whatever breaks."
            </>,
            <>
              Optionally add a <Ui>Title</Ui>, and open <Ui>Advanced</Ui> for a timeout (in
              minutes) or a system prompt that gives the agent a role or an output format.
            </>,
            <>
              Create it.
            </>,
          ]}
        />

        <Note>
          Changes land on a <code className="font-mono text-xs">capri/&lt;short-name&gt;</code>{' '}
          branch, with a draft pull request if you asked for one. It never pushes to your default
          branch. That pull request ends with <Ui>Authored by: Capri</Ui> and a link to the task
          and run that made it, so you can tell at a glance where it came from and open the run
          behind it. Turn <Ui>Task/Chat info in Pull Request</Ui> off in {' '}
          <Ui>Settings</Ui> → <Ui>GitHub</Ui> to leave just <Ui>Authored by: Capri</Ui>.
          Schedules only run while Capri is open and nap while your Mac sleeps;
          anything that came due while it was closed runs once when you open it.
        </Note>

        <div>
          <h3 className="font-heading text-sm font-semibold">Keeping an eye on it</h3>
          <p className="text-muted-foreground mt-2 text-sm leading-6">
            Open a task to see its runs. Each run shows its model, when it started, how long it
            took and what it used, with an <Ui>Activity</Ui> tab for what the agent is up to and a{' '}
            <Ui>Result</Ui> tab for what it reported. <Ui>See logs</Ui> opens every step on its own
            page, and <Ui>Open run</Ui> gives the run a page of its own, which reloading returns to.
            A <code className="font-mono text-xs">capri://task/&lt;id&gt;</code>,{' '}
            <code className="font-mono text-xs">capri://run/&lt;id&gt;</code> or{' '}
            <code className="font-mono text-xs">capri://chat/&lt;id&gt;</code> link opens its page
            from anywhere, such as a note to yourself or a comment on an issue. A link that got cut
            off on the way gets a note saying Capri can&apos;t open it, not a blank window. From the
            task page you can:
          </p>
          <ul className="text-muted-foreground mt-3 grid gap-2 text-sm leading-6">
            <li>
              <Ui>Cancel</Ui> a run in progress. The agent stops after its current step.
            </li>
            <li>
              <Ui>Retry</Ui> a failed or cancelled run, or <Ui>Run again</Ui> after a successful
              one.
            </li>
            <li>
              <Ui>Disable</Ui> a scheduled task to pause it, and <Ui>Enable</Ui> it to pick back up.
            </li>
            <li>
              <Ui>Edit</Ui> the task, or delete it from the <Ui>⋯</Ui> menu.
            </li>
            <li>
              Pin it from the sidebar's <Ui>⋯</Ui> menu, or with <Ui>Pin</Ui> on the task page, so
              it stays at the top.
            </li>
            <li>
              Read a long instruction in full: the page shows its first few lines, and{' '}
              <Ui>Show full instruction</Ui> expands it, with <Ui>Hide full instruction</Ui> to put
              it back.
            </li>
          </ul>
          <p className="text-muted-foreground mt-3 text-sm leading-6">
            <Ui>Tasks</Ui> in the sidebar lists everything, with search and status filters. You can
            also control how many tasks run at once under <Ui>Settings → General</Ui> (
            <Ui>Tasks at once</Ui>, up to 10).
          </p>
        </div>
      </Step>

      <Step id="chat" number={4} title="Chat">
        <p className="text-muted-foreground text-sm leading-6">
          Chats are the back-and-forth: ask about a codebase, plan a change, or make one together.
        </p>

        <Instruction
          items={[
            <>
              Click <Ui>New chat</Ui> in the sidebar.
            </>,
            <>
              Optionally pick <Ui>Repositories</Ui> and a model.
            </>,
            <>
              Type your message and send it.
            </>,
          ]}
        />

        <div>
          <h3 className="font-heading text-sm font-semibold">A few things to know</h3>
          <ul className="text-muted-foreground mt-3 grid gap-2 text-sm leading-6">
            <li>
              The chat's sandbox keeps its files between replies, but anything installed outside
              that folder doesn't survive. Without a repository the agent has no GitHub tools. Long
              chats are summarized to fit the model's context window.
            </li>
            <li>
              You can set a task up by describing it: "check the dependencies every Monday at 9 and
              bump the patch versions." The agent creates the task for you, or edits one you name,
              with the same fields and checks as the task form. A field it gets wrong comes back to
              it to fix, and it can't change a task's status, pin or disabled state.
            </li>
            <li>
              Ask it about a task it set up and it looks it up: its runs, what one cost in tokens
              and why it failed. It can read a run's logs too. All of that is read-only, so a task
              only starts, stops or changes when you say so.
            </li>
            <li>
              <Ui>Stop</Ui> cuts a reply short.
            </li>
            <li>
              The <Ui>⋯</Ui> menu renames, pins or deletes a chat. The same menu shows up next to it
              in the sidebar, and you can drag pinned items to reorder them.
            </li>
          </ul>
        </div>
      </Step>

      <div className="border-border/70 grid gap-10 border-t py-12 sm:grid-cols-2">
        <section>
          <h2 className="font-heading text-xl font-semibold tracking-tight">
            Watching what it costs
          </h2>
          <p className="text-muted-foreground mt-4 text-sm leading-6">
            <Ui>Usage</Ui> in the sidebar is your token bill: the total your tasks and chats have
            used, and a bar for each day, for the last 7, 14 or 30 days. A quiet day is a zero bar,
            not a hole, so you can tell a weekend from a day you never opened Capri. For where the
            numbers come from, see{' '}
            <External href={`${GITHUB_URL}/blob/main/ui/README.md#usage`}>the UI docs</External>.
          </p>
        </section>
        <section>
          <h2 className="font-heading text-xl font-semibold tracking-tight">Tips</h2>
          <ul className="text-muted-foreground mt-4 grid gap-2 text-sm leading-6">
            <li>
              Start small. A one-time task on a single repo is the quickest way to see how Capri
              thinks.
            </li>
            <li>
              Stuck on a weird failure? The run's logs usually say why.
            </li>
            <li>
              Something left behind after a crash? See{' '}
              <External href={`${GITHUB_URL}/blob/main/docs/sandbox.md#cleaning-up`}>
                cleaning up
              </External>
              .
            </li>
          </ul>
        </section>
      </div>

      <div className="border-border/70 flex flex-wrap items-center gap-x-6 gap-y-2 border-t pt-8">
        <span className="text-muted-foreground text-sm">Where next?</span>
        <External href={`${GITHUB_URL}/blob/main/docs/sandbox.md`}>
          What the sandbox keeps out
        </External>
        <External href={`${GITHUB_URL}/blob/main/docs/development.md`}>Build it yourself</External>
        <a
          href={GITHUB_URL}
          target="_blank"
          rel="noreferrer"
          className="text-foreground hover:text-primary inline-flex items-center gap-1 text-sm underline underline-offset-4"
        >
          Source on GitHub
          <ArrowUpRight className="size-3.5" />
        </a>
      </div>
    </div>
  )
}

function Step({
  id,
  number,
  title,
  children,
}: {
  id: string
  number: number
  title: string
  children: ReactNode
}) {
  return (
    <section id={id} className="border-border/70 scroll-mt-20 border-t py-12 first:border-t-0 first:pt-0">
      <div className="flex items-baseline gap-4">
        <span className="text-muted-foreground font-mono text-xs">0{number}</span>
        <h2 className="font-heading text-xl font-semibold tracking-tight sm:text-2xl">{title}</h2>
      </div>
      <div className="mt-6 grid gap-5">{children}</div>
    </section>
  )
}

function Card({
  icon: Icon,
  title,
  children,
}: {
  icon: ComponentType<{ className?: string }>
  title: string
  children: ReactNode
}) {
  return (
    <div className="border-border bg-card/60 hover:border-highlight/40 rounded-xl border p-5 transition-colors">
      <div className="flex items-center gap-3">
        <span className="bg-highlight/10 text-highlight flex size-9 items-center justify-center rounded-lg">
          <Icon className="size-5" />
        </span>
        <h3 className="font-heading text-base font-semibold">{title}</h3>
      </div>
      <div className="text-muted-foreground mt-4 text-sm leading-6">{children}</div>
    </div>
  )
}

function Instruction({ items }: { items: ReactNode[] }) {
  return (
    <ol className="grid gap-2 text-sm leading-6">
      {items.map((item, index) => (
        <li key={index} className="flex gap-3">
          <span className="text-muted-foreground/70 mt-0.5 font-mono text-xs">{index + 1}</span>
          <span>{item}</span>
        </li>
      ))}
    </ol>
  )
}

function Note({ children }: { children: ReactNode }) {
  return (
    <p className="border-border text-muted-foreground border-l-2 pl-3 text-sm leading-6">
      {children}
    </p>
  )
}

function Ui({ children }: { children: ReactNode }) {
  return <span className="text-foreground font-medium">{children}</span>
}

function External({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="text-foreground hover:text-primary underline underline-offset-4"
    >
      {children}
    </a>
  )
}
