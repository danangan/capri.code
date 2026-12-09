import { listSkillFolders, listSkills } from '@/api'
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

  return (
    <PageLayout
      title="Skills"
      subtitle="Instructions for certain kinds of work. The agent finds and follows one when it fits."
    >
      {error && <LoadError onRetry={refresh}>{error}</LoadError>}
      {!data && !error && <Skeleton className="h-48" />}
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
