import { request } from './client'

/** A SKILL.md file in one of the skill folders. Its instructions stay in the file. */
export interface Skill {
  name: string
  description: string
  /** The SKILL.md file's path. */
  location: string
  /** The folder it was found in. */
  folder: string
  /** When a scan last found the file. */
  last_seen_at: string
}

export interface SkillFolder {
  path: string
  added_at: string
  skill_count: number
  /** The files the last scan of this folder left out, and why. */
  problems: string[]
}

export interface ScanResult {
  folder: SkillFolder
  /** Files that couldn't be used, and why. */
  problems: string[]
}

export const listSkills = () => request<Skill[]>('/skills')

export const listSkillFolders = () => request<SkillFolder[]>('/skill-folders')

/** Indexes it, or indexes it again if it's already there. */
export const addSkillFolder = (path: string) =>
  request<ScanResult>('/skill-folders', { method: 'POST', body: JSON.stringify({ path }) })

export const removeSkillFolder = (path: string) =>
  request<void>(`/skill-folders?path=${encodeURIComponent(path)}`, { method: 'DELETE' })

export const rescanSkillFolders = () =>
  request<ScanResult[]>('/skill-folders/rescan', { method: 'POST' })
