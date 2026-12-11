import { Features } from './components/Features'
import { Hero } from './components/Hero'
import { Modes } from './components/Modes'
import { Nav } from './components/Nav'

export function LandingPage() {
  return (
    <div className="min-h-dvh overflow-x-clip bg-background">
      <Nav />
      <main>
        <Hero />
        <Modes />
        <Features />
      </main>
    </div>
  )
}
