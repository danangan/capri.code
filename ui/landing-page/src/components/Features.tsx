import {
  ArrowUpRight,
  Box,
  Bug,
  CalendarClock,
  Factory,
  GitPullRequest,
  PackageOpen,
  Plug,
  Wrench,
  type LucideIcon,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { GITHUB_URL, MCP_ARTICLE_URL, SANDBOX_DOC_URL } from '../links'
import { GitHubIcon } from './GitHubIcon'

const CHORES: [LucideIcon, string, string][] = [
  [Bug, 'Routine bug fixing', 'It reproduces the failure, fixes it, and runs your checks.'],
  [
    PackageOpen,
    'Version patching',
    'It bumps dependencies, updates APIs, and cleans up whatever breaks.',
  ],
  [
    GitPullRequest,
    'Pull request reviews',
    'It reads the change, pokes at it, and tells you what it found.',
  ],
  [Wrench, 'Small chores', 'Cleanups, test updates, all the stuff that keeps piling up.'],
]

export function Features() {
  return (
    <>
      <section className="border-border/70 border-t">
        <div className="mx-auto max-w-7xl px-5 py-20 sm:px-8">
          <SectionHeading
            kicker="What you can hand off"
            title="The boring stuff, done in the background"
          />
          <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {CHORES.map(([Icon, title, body]) => (
              <Card key={title} icon={Icon} title={title}>
                {body}
              </Card>
            ))}
          </div>
          <p className="text-muted-foreground mt-8 flex items-start gap-2 text-sm leading-6">
            <CalendarClock className="text-sandbox mt-0.5 size-4 shrink-0" />
            <span>
              Run a task once, or put it on a cron schedule and forget about it. capri never
              touches your default branch: changes land on an{' '}
              <code className="text-foreground font-mono text-[0.85em]">agent/…</code> branch with
              a pull request waiting for you.
            </span>
          </p>
        </div>
      </section>

      <section className="border-border/70 border-t">
        <div className="mx-auto grid max-w-7xl gap-4 px-5 py-20 sm:px-8 lg:grid-cols-3">
          <Card icon={Factory} title="Your own software factory">
            Feeling ambitious? capri can read your backlog, pick a task, work on it, and ship it.
          </Card>
          <Card icon={Plug} title="MCP is dead! (Okay, just hungry.)">
            Every MCP tool definition eats tokens on every call, so{' '}
            <TextLink href={MCP_ARTICLE_URL}>capri skips MCP</TextLink>. Give it an API's base URL
            and token, and the agent just curls it. It never sees the token, and the token never
            leaves that base URL.
          </Card>
          <Card icon={Box} title="Its own little sandbox">
            Every task and chat gets its own VM to play in. It only sees its own folder, not your
            home folder, and it's gone when the session ends.{' '}
            <TextLink href={SANDBOX_DOC_URL}>How the sandbox works</TextLink>
          </Card>
        </div>
      </section>

      <section className="border-border/70 border-t">
        <div className="mx-auto flex max-w-7xl flex-col items-start gap-6 px-5 py-20 sm:px-8 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 className="font-heading text-2xl font-semibold tracking-tight sm:text-3xl">
              Got chores? <span className="text-primary">Hand them over.</span>
            </h2>
            <p className="text-muted-foreground mt-2 text-sm">
              Free and MIT licensed. Bring your own model.
            </p>
          </div>
          <Button size="lg" asChild className="neon-glow">
            <a href={GITHUB_URL} target="_blank" rel="noreferrer">
              <GitHubIcon />
              Get capri
              <ArrowUpRight />
            </a>
          </Button>
        </div>
      </section>
    </>
  )
}

function SectionHeading({ kicker, title }: { kicker: string; title: string }) {
  return (
    <div>
      <p className="text-primary font-mono text-xs tracking-wider uppercase">{kicker}</p>
      <h2 className="font-heading mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">
        {title}
      </h2>
    </div>
  )
}

function Card({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon
  title: string
  children: React.ReactNode
}) {
  return (
    <div className="border-border bg-card/60 rounded-xl border p-5">
      <Icon className="text-primary size-5" />
      <h3 className="font-heading mt-4 text-base font-semibold">{title}</h3>
      <p className="text-muted-foreground mt-2 text-sm leading-6">{children}</p>
    </div>
  )
}

function TextLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="text-foreground decoration-primary/60 hover:decoration-primary underline underline-offset-4"
    >
      {children}
    </a>
  )
}
