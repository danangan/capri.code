import type { ModelList } from '@/api'

const PROBLEMS: Record<NonNullable<ModelList['problem']>, string> = {
  unreachable: "Can't reach the LLM provider. Please check your settings.",
  not_configured: 'Set up an LLM provider in Settings to choose a model.',
}

/** Why no model can be used, if the LLM providers can't be reached or aren't set up. */
export function modelProblem(models: ModelList | null | undefined): string | null {
  return models?.problem ? PROBLEMS[models.problem] : null
}

/**
 * A model picker's options, grouped under each provider's name and labelled with the
 * upstream id. The value stays the full `provider/model` id. `suffix` labels some of them,
 * such as the default.
 */
export function modelOptions(names: string[], suffix: (name: string) => string = () => '') {
  return names.map((name) => {
    const separator = name.indexOf('/')
    const tail = suffix(name)
    return {
      value: name,
      label: `${name}${tail}`,
      itemLabel: `${separator > 0 ? name.slice(separator + 1) : name}${tail}`,
      group: separator > 0 ? name.slice(0, separator) : undefined,
    }
  })
}
