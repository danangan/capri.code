// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { TaskInstruction } from './TaskInstruction'

const long = ['First step of the task']
  .concat(Array.from({ length: 12 }, (_, i) => `Further detail ${i + 2}`))
  .join('\n')

describe('TaskInstruction', () => {
  afterEach(cleanup)

  it('shows a short instruction in full, with nothing to expand', () => {
    render(<TaskInstruction instruction="Sum two numbers" />)
    expect(screen.getByText('Sum two numbers')).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('cuts a long one, then shows all of it and hides it again', () => {
    render(<TaskInstruction instruction={long} />)

    // The last line is out of the preview
    expect(screen.getByText(/First step of the task/)).toBeInTheDocument()
    expect(screen.queryByText(/Further detail 13/)).not.toBeInTheDocument()

    const show = screen.getByRole('button', { name: 'Show full instruction' })
    expect(show).toHaveAttribute('aria-expanded', 'false')

    fireEvent.click(show)
    expect(screen.getByText(/Further detail 13/)).toBeInTheDocument()

    const hide = screen.getByRole('button', { name: 'Hide full instruction' })
    expect(hide).toHaveAttribute('aria-expanded', 'true')

    fireEvent.click(hide)
    expect(screen.queryByText(/Further detail 13/)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Show full instruction' })).toHaveAttribute(
      'aria-expanded',
      'false',
    )
  })
})
