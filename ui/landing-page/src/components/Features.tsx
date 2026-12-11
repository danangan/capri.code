import {
  ArrowUpRight,
  Blocks,
  Bug,
  GitPullRequest,
  ListFilter,
  PackageOpen,
  Wrench,
  type LucideIcon,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { GITHUB_URL } from '../links'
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
  [
    ListFilter,
    'Triage backlog',
    'Triage your backlog, split and refine issues, and get them ready to pick up.',
  ],
  [
    Blocks,
    'Build features',
    'Feeling ambitious? Set up a task to build a feature end to end.',
  ],
]

export function Features() {
  return (
    <>
      <section className="border-border/70 border-t">
        <div className="mx-auto max-w-7xl px-5 py-20 sm:px-8">
          <h2 className="font-heading text-2xl font-semibold tracking-tight sm:text-3xl">
            What you can hand off to Capri
          </h2>
          <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {CHORES.map(([Icon, title, body]) => (
              <Card key={title} icon={Icon} title={title}>
                {body}
              </Card>
            ))}
          </div>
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
              Get Capri
              <ArrowUpRight />
            </a>
          </Button>
        </div>
      </section>
    </>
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
    <div className="border-border bg-card/60 hover:border-highlight/40 rounded-xl border p-5 transition-colors">
      <div className="bg-highlight/10 text-highlight flex size-9 items-center justify-center rounded-lg">
        <Icon className="size-5" />
      </div>
      <h3 className="font-heading mt-4 text-base font-semibold">{title}</h3>
      <p className="text-muted-foreground mt-2 text-sm leading-6">{children}</p>
    </div>
  )
}
