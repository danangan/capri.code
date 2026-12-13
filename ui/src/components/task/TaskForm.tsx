import { useState, type FormEvent } from 'react'
import { createTask, updateTask, type ModelList, type Repository, type Task, type TaskRequest } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { PageLayout } from '@/components/page/PageLayout'
import { SidePanel } from '@/components/page/SidePanel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { useAction } from '@/hooks/useAction'
import { fromCron, toCron, type Schedule } from '@/lib/schedule'
import { ModelSelect } from '@/components/common/ModelSelect'
import { RepoMultiSelect } from '@/components/common/RepoMultiSelect'
import { SchedulePicker } from './SchedulePicker'
import { SegmentedControl } from '@/components/common/SegmentedControl'

type TaskType = 'one-time' | 'scheduled'

const TYPES: { value: TaskType; label: string }[] = [
  { value: 'one-time', label: 'One-time' },
  { value: 'scheduled', label: 'Scheduled' },
]

const DEFAULT_SCHEDULE: Schedule = {
  frequency: 'daily',
  interval: 15,
  hours: 3,
  time: '09:00',
  weekdays: [1],
}

/** The most the API accepts. */
const MAX_TITLE_CHARS = 80
const MAX_PROMPT_CHARS = 20_000

const browserTimezone = Intl.DateTimeFormat().resolvedOptions().timeZone

const DEFAULT_TIMEOUT_MINUTES = 15
const MAX_TIMEOUT_MINUTES = 12 * 60
/** The app ships for macOS; Ctrl+Enter also works, for the browser in development. */
const SUBMIT_SHORTCUT = '⌘↵'

interface Values {
  title: string
  instruction: string
  systemPrompt: string
  repos: Repository[]
  model: string | undefined
  /** As typed, so the field can be empty while editing */
  timeoutMinutes: string
  cron: string | null
  timezone: string
}

function toRequest(values: Values): TaskRequest {
  const { repos } = values
  return {
    title: values.title.trim() || undefined,
    instruction: values.instruction.trim(),
    system_prompt: values.systemPrompt.trim() || undefined,
    ...(repos.length > 0 && {
      repo: repos[0].full_name,
      repos: repos.map((r) => r.full_name),
    }),
    // Empty only while the submit button is disabled
    model: values.model ?? '',
    timeout_minutes: Number(values.timeoutMinutes),
    ...(values.cron && { schedule: values.cron, timezone: values.timezone }),
  }
}

function initialValues(task: Task): Values {
  return {
    title: task.title ?? '',
    instruction: task.instruction,
    systemPrompt: task.system_prompt ?? '',
    repos: task.repos.map((full_name) => ({ full_name, default_branch: '' })),
    model: task.model ?? undefined,
    timeoutMinutes: String(task.timeout_minutes),
    cron: task.schedule,
    timezone: task.timezone ?? browserTimezone,
  }
}

interface Props {
  /** From LlmGate: null until the LLM server answers */
  models: ModelList | null
  refreshModels: () => Promise<void>
  /** Set when loading or refreshing the model list fails. */
  modelsError?: string | null
  /** Edits this task instead of creating one. */
  task?: Task
  onSaved: (id: string) => void
  onCancel?: () => void
}

export function TaskForm({ models, refreshModels, modelsError = null, task, onSaved, onCancel }: Props) {
  const [initial] = useState(() => (task ? initialValues(task) : null))
  const [title, setTitle] = useState(initial?.title ?? '')
  const [instruction, setInstruction] = useState(initial?.instruction ?? '')
  const [systemPrompt, setSystemPrompt] = useState(initial?.systemPrompt ?? '')
  const [repos, setRepos] = useState<Repository[]>(initial?.repos ?? [])
  const [selectedModel, setSelectedModel] = useState<string | null>(initial?.model ?? null)
  const [timeoutMinutes, setTimeoutMinutes] = useState(
    initial?.timeoutMinutes ?? String(DEFAULT_TIMEOUT_MINUTES),
  )
  const model = selectedModel ?? models?.default ?? undefined
  const [type, setType] = useState<TaskType>(initial?.cron ? 'scheduled' : 'one-time')
  const [schedule, setSchedule] = useState(
    () => (initial?.cron && fromCron(initial.cron, DEFAULT_SCHEDULE)) || DEFAULT_SCHEDULE,
  )
  // A schedule from the API that the picker can't show, until the user picks another
  const [customCron, setCustomCron] = useState(
    initial?.cron && !fromCron(initial.cron, DEFAULT_SCHEDULE) ? initial.cron : null,
  )
  const timezone = initial?.timezone ?? browserTimezone
  const { pending: submitting, error, run } = useAction()

  const request = toRequest({
    title,
    instruction,
    systemPrompt,
    repos,
    model,
    timeoutMinutes,
    cron: type === 'scheduled' ? (customCron ?? toCron(schedule)) : null,
    timezone,
  })
  const unchanged = initial !== null && JSON.stringify(request) === JSON.stringify(toRequest(initial))
  const timeout = Number(timeoutMinutes)
  const timeoutValid = /^\d+$/.test(timeoutMinutes) && timeout >= 1 && timeout <= MAX_TIMEOUT_MINUTES
  const disabledReason =
    instruction.trim() === ''
      ? 'Add an instruction first.'
      : !model
        ? 'Choose a model first.'
        : !timeoutValid
          ? `Set a timeout from 1 to ${MAX_TIMEOUT_MINUTES} minutes.`
          : unchanged
            ? 'No changes to save yet.'
            : null
  const canSubmit = disabledReason === null

  function changeSchedule(next: Schedule) {
    setCustomCron(null)
    setSchedule(next)
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!canSubmit) return
    await run(async () => {
      onSaved(task ? (await updateTask(task.id, request)).id : (await createTask(request)).id)
    })
  }

  const panel = (
    <SidePanel
      title="Task options"
      highlight={
        <ModelSelect
          models={models}
          value={model ?? ''}
          onChange={setSelectedModel}
          error={modelsError}
          onRetry={refreshModels}
        />
      }
      footer={
        <div className="grid gap-3">
          {error && <ErrorAlert>{error}</ErrorAlert>}
          <Button
            type="submit"
            size="lg"
            disabled={submitting || !canSubmit}
            aria-describedby={disabledReason ? 'submit-reason' : undefined}
          >
            {task ? (submitting ? 'Saving…' : 'Save changes') : submitting ? 'Creating…' : 'Create task'}
          </Button>
          {disabledReason && (
            <p id="submit-reason" className="text-muted-foreground text-center text-xs">
              {disabledReason}
            </p>
          )}
          {onCancel && (
            <Button type="button" variant="outline" size="lg" disabled={submitting} onClick={onCancel}>
              Cancel
            </Button>
          )}
        </div>
      }
    >
      <div className="grid min-w-0 gap-2">
        <RepoMultiSelect
          label="Repositories (optional)"
          value={repos}
          onChange={setRepos}
        />
      </div>
      <div className="grid gap-2">
        <Label asChild>
          <span>Type</span>
        </Label>
        <SegmentedControl label="Type" options={TYPES} value={type} onChange={setType} fill />
      </div>
      {type === 'scheduled' && (
        <>
          {customCron && (
            <p className="text-muted-foreground text-sm">
              Current schedule: <span className="font-mono">{customCron}</span> ({timezone}). Choosing
              another replaces it.
            </p>
          )}
          <SchedulePicker value={schedule} timezone={timezone} onChange={changeSchedule} />
        </>
      )}
    </SidePanel>
  )

  return (
    <form className="h-full" onSubmit={submit}>
      <PageLayout
        title={task ? 'Edit task' : 'New task'}
        subtitle={
          task
            ? 'Changes apply to the next run.'
            : "The agent works from each repository's default branch, unless your instruction names another."
        }
        panel={panel}
      >
        {/* The one required field comes first */}
        <div className="flex flex-1 flex-col gap-2">
          <div className="flex items-baseline justify-between gap-3">
            <Label htmlFor="instruction">Instruction</Label>
            <span className="text-muted-foreground text-xs" aria-hidden>
              {SUBMIT_SHORTCUT} to {task ? 'save' : 'create'}
            </span>
          </div>
          <Textarea
            id="instruction"
            value={instruction}
            onChange={(e) => setInstruction(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
                e.preventDefault()
                e.currentTarget.form?.requestSubmit()
              }
            }}
            aria-keyshortcuts="Meta+Enter Control+Enter"
            placeholder="Describe the task: a question, a review, a plan or a change…"
            className="bg-card min-h-48 flex-1 resize-none rounded-2xl p-4"
            autoFocus={!task}
            required
          />
        </div>
        <div className="grid gap-2">
          <Label htmlFor="title">Title (optional)</Label>
          <Input
            id="title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="A short name to find it by"
            maxLength={MAX_TITLE_CHARS}
          />
        </div>
        <details
          open={
            Boolean(initial?.systemPrompt) ||
            (initial !== null && initial.timeoutMinutes !== String(DEFAULT_TIMEOUT_MINUTES)) ||
            undefined
          }
        >
          <summary className="cursor-pointer text-sm font-medium">Advanced</summary>
          <div className="mt-4 grid gap-2">
            <Label htmlFor="timeout">Timeout (minutes)</Label>
            <Input
              id="timeout"
              type="number"
              inputMode="numeric"
              min={1}
              max={MAX_TIMEOUT_MINUTES}
              step={1}
              value={timeoutMinutes}
              onChange={(e) => setTimeoutMinutes(e.target.value)}
              aria-describedby="timeout-help"
              aria-invalid={!timeoutValid || undefined}
              className="w-32"
            />
            <p id="timeout-help" className="text-muted-foreground text-sm">
              A run that takes longer is stopped and marked as failed. {DEFAULT_TIMEOUT_MINUTES}{' '}
              minutes by default, up to {MAX_TIMEOUT_MINUTES / 60} hours.
            </p>
          </div>
          <div className="mt-6 grid gap-2">
            <Label htmlFor="system-prompt">System prompt (optional)</Label>
            <Textarea
              id="system-prompt"
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
              placeholder="You are a technical writer. Answer with a short summary…"
              maxLength={MAX_PROMPT_CHARS}
              aria-describedby="system-prompt-help"
              className="bg-card max-h-96 min-h-32 rounded-2xl p-4"
            />
            <p id="system-prompt-help" className="text-muted-foreground text-sm">
              Your own instructions replace the default ones for this task. The agent still follows
              its base rules, such as keeping secrets out of its work, and still has the sandbox
              and API integrations.
            </p>
          </div>
        </details>
      </PageLayout>
    </form>
  )
}
