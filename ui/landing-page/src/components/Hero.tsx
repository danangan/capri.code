import { ArrowUpRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { GET_STARTED_URL } from '../links'
import { AppPreview } from './AppPreview'
import { useDownload } from './Download'

export function Hero() {
  const download = useDownload()

  return (
    <section
      id="top"
      className="relative flex min-h-[calc(100dvh-4rem)] items-center overflow-hidden"
    >
      <div className="landing-grid pointer-events-none absolute inset-0 -z-20" />
      <div className="hero-halo pointer-events-none absolute inset-0 -z-10" />

      <div className="mx-auto grid w-full max-w-7xl items-center gap-16 px-5 py-16 sm:px-8 sm:py-20 xl:grid-cols-[1.1fr_0.9fr] xl:gap-10">
        <div className="animate-rise">
          <h1 className="font-heading text-[2.2rem] leading-[1.03] font-semibold tracking-[-0.035em] text-balance sm:text-5xl lg:text-[3rem] xl:text-[3.7rem]">
            Build your code factory
            <br />
            <span className="text-primary">with Capri</span>
          </h1>

          <p className="text-muted-foreground mt-6 max-w-xl text-base leading-7 sm:text-lg sm:leading-8">
            Capri is desktop agent harness designed for software engineering work. Ask it to triage issues, fix
            bugs, build features, maintain CI/CD pipeline, and much more. Privacy and security come first: all your data stays on your
            computer, and every agent runs in its own secure sandbox.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            {download.button}
            <Button size="lg" variant="outline" asChild>
              <a href={GET_STARTED_URL} target="_blank" rel="noreferrer">
                Get started
                <ArrowUpRight />
              </a>
            </Button>
          </div>
          <p className="text-muted-foreground mt-3 flex items-center gap-2 text-xs">
            <span className="bg-highlight animate-pulse-dot size-1.5 rounded-full motion-reduce:animate-none" />
            {download.caption}
          </p>
        </div>

        <div className="animate-rise mx-auto w-full max-w-2xl [animation-delay:140ms] xl:mx-0 xl:max-w-none">
          <AppPreview />
        </div>
      </div>
    </section>
  )
}
