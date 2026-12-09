import { ArrowUpRight, BookOpen, Cpu, KeyRound, Laptop } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { GITHUB_URL, README_URL } from '../links'
import { AppPreview } from './AppPreview'
import { GitHubIcon } from './GitHubIcon'

const FACTS = [
  { icon: Laptop, label: 'macOS · Apple silicon' },
  { icon: Cpu, label: 'Any OpenAI-compatible model' },
  { icon: KeyRound, label: 'GitHub App or API token' },
]

export function Hero() {
  return (
    <section
      id="top"
      className="relative flex min-h-[calc(100dvh-4rem)] items-center overflow-hidden"
    >
      <div className="landing-grid pointer-events-none absolute inset-0 -z-20" />
      <div className="hero-halo pointer-events-none absolute inset-0 -z-10" />

      <div className="mx-auto grid w-full max-w-7xl items-center gap-16 px-5 py-16 sm:px-8 sm:py-20 xl:grid-cols-[1.1fr_0.9fr] xl:gap-10">
        <div className="animate-rise">
          <a href={GITHUB_URL} target="_blank" rel="noreferrer" className="inline-flex">
            <Badge
              variant="outline"
              className="border-primary/30 bg-primary/5 text-foreground hover:bg-primary/10 gap-2 rounded-full px-3 py-1 transition-colors"
            >
              <span className="bg-primary animate-pulse-dot size-1.5 rounded-full" />
              New · GitHub App or API token
              <ArrowUpRight className="size-3" />
            </Badge>
          </a>

          <h1 className="mt-6 font-heading text-[2.2rem] leading-[1.03] font-semibold tracking-[-0.035em] text-balance sm:text-5xl lg:text-[3rem] xl:text-[3.7rem]">
            Hand it a task.
            <br />
            <span className="text-primary">Ship the result.</span>
          </h1>

          <p className="text-muted-foreground mt-6 max-w-xl text-base leading-7 sm:text-lg sm:leading-8">
            capri plans, codes, and tests changes to your GitHub repositories in a sandbox on
            your computer — then opens a pull request for you to review. Your code, keys, and model
            stay yours.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Button size="lg" asChild className="neon-glow">
              <a href={GITHUB_URL} target="_blank" rel="noreferrer">
                <GitHubIcon />
                Get capri
                <ArrowUpRight />
              </a>
            </Button>
            <Button size="lg" variant="outline" asChild>
              <a href={README_URL} target="_blank" rel="noreferrer">
                <BookOpen />
                Read the README
              </a>
            </Button>
          </div>

          <ul className="text-muted-foreground mt-8 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs">
            {FACTS.map(({ icon: Icon, label }) => (
              <li key={label} className="flex items-center gap-1.5">
                <Icon className="size-3.5" />
                {label}
              </li>
            ))}
          </ul>
        </div>

        <div className="animate-rise mx-auto w-full max-w-2xl [animation-delay:140ms] xl:mx-0 xl:max-w-none">
          <AppPreview />
        </div>
      </div>
    </section>
  )
}
