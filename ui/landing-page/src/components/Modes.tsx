import { ListChecks, MessagesSquare, type LucideIcon } from 'lucide-react'

const MODES: { icon: LucideIcon; title: string; body: string }[] = [
  {
    icon: ListChecks,
    title: 'Task',
    body: 'Create an agentic task to work on things in the background. Run it once, or on a schedule.',
  },
  {
    icon: MessagesSquare,
    title: 'Chat',
    body: 'Chat with the agent to explore your codebase, plan a change, or work through it together.',
  },
]

export function Modes() {
  return (
    <section className="border-border/70 border-t">
      <div className="mx-auto max-w-7xl px-5 py-20 sm:px-8">
        <h2 className="font-heading text-2xl font-semibold tracking-tight sm:text-3xl">
          Two ways to work with Capri
        </h2>
        <div className="mt-10 grid gap-4 sm:grid-cols-2">
          {MODES.map(({ icon: Icon, title, body }) => (
            <div
              key={title}
              className="border-border bg-card/60 hover:border-highlight/40 rounded-xl border p-6 transition-colors"
            >
              <div className="flex items-center gap-3">
                <span className="bg-highlight/10 text-highlight flex size-10 items-center justify-center rounded-lg">
                  <Icon className="size-5" />
                </span>
                <h3 className="font-heading text-lg font-semibold">{title}</h3>
              </div>
              <p className="text-muted-foreground mt-4 text-sm leading-6">{body}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}
