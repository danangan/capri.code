import { ChevronDown } from 'lucide-react'
import { useId, useState } from 'react'
import { Button } from '@/components/ui/button'
import { instructionPreview, isLongInstruction } from '@/lib/instruction'
import { cn } from '@/lib/utils'

/** The task's instruction. A long one is cut short, so the page isn't a wall of text, with
 *  a control to read all of it and to put it back. */
export function TaskInstruction({ instruction }: { instruction: string }) {
  const [expanded, setExpanded] = useState(false)
  const textId = useId()
  const long = isLongInstruction(instruction)
  const shown = long && !expanded ? instructionPreview(instruction) : instruction

  return (
    <div className="grid gap-1.5">
      <h2 className="text-muted-foreground text-xs font-medium tracking-wide uppercase">Instruction</h2>
      <p
        id={textId}
        className="border-border border-l-2 pl-4 text-sm leading-relaxed break-words whitespace-pre-wrap"
      >
        {shown}
      </p>
      {long && (
        <Button
          variant="ghost"
          size="sm"
          className="text-muted-foreground hover:text-foreground w-fit"
          aria-expanded={expanded}
          aria-controls={textId}
          onClick={() => setExpanded(!expanded)}
        >
          <ChevronDown className={cn('transition-transform', expanded && 'rotate-180')} />
          {expanded ? 'Hide full instruction' : 'Show full instruction'}
        </Button>
      )}
    </div>
  )
}
