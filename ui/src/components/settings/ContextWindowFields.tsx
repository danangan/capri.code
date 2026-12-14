import { X } from 'lucide-react'
import { useState } from 'react'
import type { ContextWindows } from '@/api'
import { RemoteSelect } from '@/components/common/RemoteSelect'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { modelName, modelOptions } from '@/lib/models'
import { validTokens } from '@/lib/settings'

/** A model's window as typed, so a half-typed number isn't lost. */
export interface ContextWindowRow {
  model: string
  tokens: string
}

interface Props {
  rows: ContextWindowRow[]
  onChange: (rows: ContextWindowRow[]) => void
  models: string[]
  windows: ContextWindows | null
  error: string | null
  onRetry: () => void
}

const format = (tokens: number) => tokens.toLocaleString('en-US')

function reported(model: string, windows: ContextWindows | null) {
  if (!windows) return null
  const detected = windows.detected[model] ?? windows.detected['*']
  return detected
    ? `The LLM provider reports ${format(detected)}.`
    : `The LLM provider doesn't report it. Without this, ${format(windows.default)} is used.`
}

export function ContextWindowFields({ rows, onChange, models, windows, error, onRetry }: Props) {
  const [model, setModel] = useState('')
  const unused = models.filter((name) => !rows.some((row) => row.model === name))

  function update(index: number, tokens: string) {
    onChange(rows.map((row, i) => (i === index ? { ...row, tokens } : row)))
  }

  return (
    <div className="grid gap-3">
      <div className="grid gap-1">
        <h3 className="text-sm font-medium">Context windows</h3>
        <p className="text-muted-foreground text-sm">
          How many tokens a model can take. Capri uses what the LLM provider reports, so only set
          one here if that's missing or wrong. It must not be more than the provider runs with.
        </p>
      </div>

      {rows.map((row, index) => (
        <div key={row.model} className="grid gap-1">
          <div className="flex items-center gap-2">
            <Label htmlFor={`context-window-${index}`} className="min-w-0 flex-1 truncate" title={row.model}>
              {modelName(row.model)}
            </Label>
            <Input
              id={`context-window-${index}`}
              type="number"
              inputMode="numeric"
              min={1}
              step={1}
              value={row.tokens}
              onChange={(e) => update(index, e.target.value)}
              aria-describedby={`context-window-help-${index}`}
              aria-invalid={!validTokens(row.tokens) || undefined}
              className="w-36"
            />
            <Button
              type="button"
              variant="ghost"
              size="icon-sm"
              aria-label={`Remove ${modelName(row.model)}'s context window`}
              title="Remove"
              onClick={() => onChange(rows.filter((_, i) => i !== index))}
            >
              <X />
            </Button>
          </div>
          <p id={`context-window-help-${index}`} className="text-muted-foreground text-sm">
            {reported(row.model, windows)}
          </p>
        </div>
      ))}

      <div className="flex items-end gap-2">
        <div className="min-w-0 flex-1">
          <RemoteSelect
            id="context-window-model"
            label="Set one for"
            value={model}
            onChange={setModel}
            options={modelOptions(unused)}
            placeholder={models.length ? 'Choose a model' : 'No models listed'}
            searchPlaceholder="Search models…"
            error={error}
            onRetry={onRetry}
          />
        </div>
        <Button
          type="button"
          variant="outline"
          disabled={!model}
          onClick={() => {
            const detected = windows?.detected[model] ?? windows?.detected['*']
            onChange([...rows, { model, tokens: String(detected ?? windows?.default ?? '') }])
            setModel('')
          }}
        >
          Add
        </Button>
      </div>
    </div>
  )
}
