import { useState } from 'react'
import type { Skill } from '@/api'
import { Pagination } from '@/components/common/Pagination'
import { SearchInput } from '@/components/common/SearchInput'
import { SkillCard } from './SkillCard'

const PAGE_SIZE = 10

export function SkillList({ skills }: { skills: Skill[] }) {
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const query = search.trim().toLowerCase()
  const matches = skills
    .filter(
      (skill) =>
        !query ||
        skill.name.toLowerCase().includes(query) ||
        skill.description.toLowerCase().includes(query),
    )
    .sort((a, b) => a.name.localeCompare(b.name))
  const pages = Math.max(1, Math.ceil(matches.length / PAGE_SIZE))
  // A rescan can remove the last skill on the current page.
  const currentPage = Math.min(page, pages - 1)
  const visible = matches.slice(currentPage * PAGE_SIZE, (currentPage + 1) * PAGE_SIZE)

  function changeSearch(value: string) {
    setSearch(value)
    setPage(0)
  }

  return (
    <section className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-muted-foreground text-sm">Skills</h2>
        {skills.length > 0 && (
          <div className="w-full sm:w-64" role="search">
            <SearchInput label="Search skills" value={search} onChange={changeSearch} />
          </div>
        )}
      </div>
      {skills.length === 0 && (
        <p className="text-muted-foreground text-sm">
          No skills yet. Add a folder with SKILL.md files to teach the agent how you like a kind of
          work done.
        </p>
      )}
      {skills.length > 0 && matches.length === 0 && (
        <p className="text-muted-foreground text-sm" role="status">
          No skills match your search.
        </p>
      )}
      {visible.map((skill) => (
        <SkillCard key={skill.name} skill={skill} />
      ))}
      <Pagination label="Skills pages" page={currentPage} pages={pages} onChange={setPage} />
    </section>
  )
}
