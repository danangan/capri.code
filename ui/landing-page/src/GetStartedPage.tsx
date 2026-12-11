import { ArrowLeft } from 'lucide-react'
import { useEffect } from 'react'
import { useDownload } from './components/Download'
import { Steps } from './components/get-started/Steps'
import { Nav } from './components/Nav'

export function GetStartedPage() {
  const download = useDownload()

  // React renders the steps after the browser has tried the URL's hash, so the jump
  // to #task or #chat would otherwise leave the reader at the top
  useEffect(() => {
    const id = window.location.hash.slice(1)
    document.getElementById(id)?.scrollIntoView({ behavior: 'instant' })
  }, [])

  return (
    <div className="min-h-dvh overflow-x-clip bg-background">
      <Nav page="get-started" />
      <main>
        <section className="relative overflow-hidden">
          <div className="landing-grid pointer-events-none absolute inset-0 -z-20" />
          <div className="hero-halo pointer-events-none absolute inset-0 -z-10" />

          <div className="mx-auto max-w-4xl px-5 pt-10 pb-12 sm:px-8 sm:pt-14">
            <a
              href="./index.html"
              className="text-muted-foreground hover:text-foreground inline-flex items-center gap-1.5 text-sm transition-colors"
            >
              <ArrowLeft className="size-4" />
              Back to home
            </a>

            <h1 className="font-heading mt-6 text-3xl leading-tight font-semibold tracking-tight text-balance sm:text-5xl">
              Get started <span className="text-primary">with Capri</span>
            </h1>
            <p className="text-muted-foreground mt-4 max-w-2xl text-base leading-7">
              About ten minutes, most of it waiting for the first sandbox to build. Four steps:
              what to install, the two things to connect, then your first task and chat.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">{download.button}</div>
            <p className="text-muted-foreground mt-3 flex items-center gap-2 text-xs">
              <span className="bg-highlight animate-pulse-dot size-1.5 rounded-full motion-reduce:animate-none" />
              {download.caption}
            </p>
          </div>
        </section>

        <Steps />
      </main>
    </div>
  )
}
