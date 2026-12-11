import { ArrowUpRight } from 'lucide-react'
import { Logo } from '@/components/app/Logo'
import { Button } from '@/components/ui/button'
import { GET_STARTED_PATH, GITHUB_URL } from '../links'
import { GitHubIcon } from './GitHubIcon'

export function Nav({ page = 'home' }: { page?: 'home' | 'get-started' }) {
  return (
    <header className="bg-background/75 sticky top-0 z-50 border-b border-border/70 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-7xl items-center gap-6 px-5 sm:px-8">
        <a
          href={page === 'home' ? '#top' : './index.html'}
          aria-label="Capri home"
          className="shrink-0"
        >
          <Logo />
        </a>

        <div className="ml-auto flex items-center gap-1.5">
          <Button variant="ghost" size="sm" asChild className="hidden sm:inline-flex">
            <a href={GITHUB_URL} target="_blank" rel="noreferrer">
              <GitHubIcon />
              GitHub
            </a>
          </Button>
          {page === 'home' && (
            <Button size="sm" asChild>
              <a href={GET_STARTED_PATH}>
                Get started
                <ArrowUpRight />
              </a>
            </Button>
          )}
        </div>
      </div>
    </header>
  )
}
