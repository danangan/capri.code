// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SortControl } from './SortControl'

describe('SortControl', () => {
  afterEach(cleanup)

  it('shows the applied field and direction', () => {
    render(<SortControl direction="desc" onDirectionChange={vi.fn()} />)
    expect(screen.getByLabelText('Sort by')).toHaveValue('date')
    expect(screen.getByLabelText('Sort direction')).toHaveValue('desc')
  })

  it('reports a direction change', () => {
    const onDirectionChange = vi.fn()
    render(<SortControl direction="desc" onDirectionChange={onDirectionChange} />)
    fireEvent.change(screen.getByLabelText('Sort direction'), { target: { value: 'asc' } })
    expect(onDirectionChange).toHaveBeenCalledWith('asc')
  })
})
