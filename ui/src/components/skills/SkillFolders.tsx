import { open } from '@tauri-apps/plugin-dialog'
import { FolderOpen, RefreshCw } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { addSkillFolder, removeSkillFolder, rescanSkillFolders, type ScanResult, type SkillFolder } from '@/api'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAction } from '@/hooks/useAction'

interface Props {
  folders: SkillFolder[]
  onChanged: () => Promise<void>
}

const skillCount = (count: number) => `${count} ${count === 1 ? 'skill' : 'skills'}`

export function SkillFolders({ folders, onChanged }: Props) {
  const [path, setPath] = useState('')
  const [problems, setProblems] = useState<string[]>([])
  const { pending, error, run } = useAction()

  const report = (results: ScanResult[]) => setProblems(results.flatMap((result) => result.problems))

  async function add(folderPath: string) {
    report([await addSkillFolder(folderPath)])
    setPath('')
    await onChanged()
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    run(() => add(path.trim()))
  }

  const browse = () =>
    run(async () => {
      const picked = await open({ directory: true, title: 'Choose a skills folder' })
      if (typeof picked === 'string') await add(picked)
    })

  const rescan = () =>
    run(async () => {
      report(await rescanSkillFolders())
      await onChanged()
    })

  const remove = (folderPath: string) =>
    run(async () => {
      await removeSkillFolder(folderPath)
      setProblems([])
      await onChanged()
    })

  return (
    <Card>
      <CardHeader>
        <CardTitle>Skill folders</CardTitle>
        <CardDescription>
          capri looks for SKILL.md files in these folders and their subfolders. Each one needs a{' '}
          <code className="font-mono">name</code> and <code className="font-mono">description</code>{' '}
          in its front matter. The agent reads a skill's file when it uses it, so edits show
          right away. Add or remove a SKILL.md, and rescan.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5 [&>*]:min-w-0">
        <form className="grid gap-2" onSubmit={submit}>
          <Label htmlFor="skill-folder">Folder</Label>
          <div className="flex flex-wrap gap-2">
            <Input
              id="skill-folder"
              className="min-w-0 flex-1 basis-64 font-mono"
              value={path}
              placeholder="/Users/you/skills"
              maxLength={4096}
              disabled={pending}
              onChange={(e) => setPath(e.target.value)}
              required
            />
            <Button type="button" variant="outline" disabled={pending} onClick={browse}>
              <FolderOpen /> Browse…
            </Button>
            <Button type="submit" disabled={pending || !path.trim()}>
              Add folder
            </Button>
          </div>
        </form>

        {error && <ErrorAlert className="break-words">{error}</ErrorAlert>}
        {problems.length > 0 && (
          <ErrorAlert className="break-all">
            <p>Some files were left out:</p>
            <ul className="mt-1 list-disc pl-5">
              {problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          </ErrorAlert>
        )}

        {folders.length > 0 && (
          <ul className="grid gap-2" aria-label="Skill folders">
            {folders.map((folder) => (
              <li
                key={folder.path}
                className="bg-muted/50 flex flex-wrap items-center gap-3 rounded-xl px-3 py-2"
              >
                <span className="min-w-0 flex-1 font-mono text-sm break-all">{folder.path}</span>
                <span className="text-muted-foreground text-sm">{skillCount(folder.skill_count)}</span>
                <Button
                  variant="outline"
                  size="sm"
                  aria-label={`Remove ${folder.path}`}
                  disabled={pending}
                  onClick={() => remove(folder.path)}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
        )}
        {folders.length > 0 && (
          <div>
            <Button variant="outline" size="sm" disabled={pending} onClick={rescan}>
              <RefreshCw /> {pending ? 'Working…' : 'Rescan folders'}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
