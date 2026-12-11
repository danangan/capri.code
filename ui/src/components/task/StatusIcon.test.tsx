// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { StatusIcon } from './StatusIcon'

describe('StatusIcon', () => {
  afterEach(cleanup)

  it('shows the status', () => {
    render(<StatusIcon status="success" />)
    expect(screen.getByRole('img', { name: 'Success' })).toBeInTheDocument()
  })

  it('shows disabled instead of the last run status', () => {
    render(<StatusIcon status="success" disabled />)
    expect(screen.getByRole('img', { name: 'Disabled' })).toBeInTheDocument()
    expect(screen.queryByRole('img', { name: 'Success' })).toBeNull()
  })
})
