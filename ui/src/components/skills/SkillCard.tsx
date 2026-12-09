import type { Skill } from '@/api'

export function SkillCard({ skill }: { skill: Skill }) {
  return (
    <article className="bg-card grid min-w-0 gap-2 rounded-2xl p-4" aria-label={skill.name}>
      <h3 className="font-mono text-sm font-medium break-all">{skill.name}</h3>
      <p className="text-sm break-words">{skill.description}</p>
      <p className="text-muted-foreground font-mono text-xs break-all">{skill.location}</p>
    </article>
  )
}
