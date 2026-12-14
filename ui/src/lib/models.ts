import type { ModelList } from '@/api'

const PROBLEMS: Record<NonNullable<ModelList['problem']>, string> = {
  unreachable: "Can't reach the LLM provider. Please check your settings.",
  not_configured: 'Set up an LLM provider in Settings to choose a model.',
}

/** Why no model can be used, if the LLM providers can't be reached or aren't set up. */
export function modelProblem(models: ModelList | null | undefined): string | null {
  return models?.problem ? PROBLEMS[models.problem] : null
}

/** The `provider/model` id split at its first `/`. An id without one has no provider. */
function splitModel(id: string): { provider: string | undefined; name: string } {
  const separator = id.indexOf('/')
  return separator > 0 ? { provider: id.slice(0, separator), name: id.slice(separator + 1) } : { provider: undefined, name: id }
}

/** What the user sees for a model: its upstream id, without the provider. The full
 *  `provider/model` id is only for the API and the database. */
export function modelName(id: string): string {
  return splitModel(id).name
}

/** Orders providers by name, ignoring case, rather than by when they were added. */
export const byProviderName = (a: string, b: string) => a.localeCompare(b, undefined, { sensitivity: 'base' })

/**
 * A model picker's options, grouped under each provider's name, providers in name order,
 * and labelled with the model's name alone. Within a provider, models keep the order it
 * lists them in. The value stays the full `provider/model` id, which search also matches.
 * `suffix` labels some of them, such as the default.
 */
export function modelOptions(names: string[], suffix: (name: string) => string = () => '') {
  const options = names.map((id) => {
    const { provider, name } = splitModel(id)
    return { value: id, label: `${name}${suffix(id)}`, group: provider }
  })
  // A stable sort, so each provider's own order stays. Ids without a provider go last.
  return options.sort((a, b) =>
    a.group === b.group ? 0 : a.group === undefined ? 1 : b.group === undefined ? -1 : byProviderName(a.group, b.group),
  )
}
