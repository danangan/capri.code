import { listSkillFolders, listSkills, type SkillFolder } from '@/api'
import { LoadError } from '@/components/common/LoadError'
import { PageLayout } from '@/components/page/PageLayout'
import { Skeleton } from '@/components/ui/skeleton'
import { usePolling } from '@/hooks/usePolling'
import { SkillCard } from './SkillCard'
import { SkillFolders } from './SkillFolders'

const loadSkillsPage = () => Promise.all([listSkillFolders(), listSkills()])

export function Skills() {
  const { data, error, refresh } = usePolling(loadSkillsPage, null)
  const [folders, skills] = data ?? [null, null]
  const leftOut = folders?.filter((folder) => folder.problems.length > 0) ?? []

  return (
    <PageLayout
      title="Skills"
      subtitle="Instructions for certain kinds of work. The agent finds and follows one when it fits."
    >
      {error && <LoadError onRetry={refresh}>{error}</LoadError>}
      {!data && !error && <Skeleton className="h-48" />}
      {leftOut.length > 0 && <LeftOutWarning folders={leftOut} />}
      {folders && <SkillFolders folders={folders} onChanged={refresh} />}
      {skills && (
        <section className="grid gap-3">
          <h2 className="text-muted-foreground text-sm">Skills</h2>
          {skills.length === 0 && (
            <p className="text-muted-foreground text-sm">
              No skills yet. Add a folder with SKILL.md files to teach the agent how you like a kind
              of work done.
            </p>
          )}
          {skills.map((skill) => (
            <SkillCard key={skill.name} skill={skill} />
          ))}
        </section>
      )}
    </PageLayout>
  )
}

/**
 * A SKILL.md the last scan couldn't index needs front matter, so the page says so and
 * names the files, until a scan picks them up.
 */
function LeftOutWarning({ folders }: { folders: SkillFolder[] }) {
  return (
    <div
      role="note"
      aria-label="Files left out"
      className="bg-card grid gap-2 rounded-xl border px-3.5 py-3 text-sm"
    >
      <p className="font-medium">
        A SKILL.md needs front matter with a <code className="font-mono">name</code> and a{' '}
        <code className="font-mono">description</code> to be indexed. These were left out of the
        last scan:
      </p>
      {folders.map((folder) => (
        <div key={folder.path} className="grid gap-1">
          <p className="text-muted-foreground font-mono text-xs break-all">{folder.path}</p>
          <ul className="text-muted-foreground list-disc break-all pl-5">
            {folder.problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  )
}
