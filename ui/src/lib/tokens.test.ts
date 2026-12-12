import { describe, expect, it } from 'vitest'
import { formatTokens } from './tokens'

describe('formatTokens', () => {
  it('leaves anything under a thousand as it is', () => {
    expect(formatTokens(0)).toBe('0')
    expect(formatTokens(950)).toBe('950')
    expect(formatTokens(999)).toBe('999')
  })

  it('counts thousands in k', () => {
    expect(formatTokens(1000)).toBe('1k')
    expect(formatTokens(12_300)).toBe('12.3k')
    expect(formatTokens(999_000)).toBe('999k')
  })

  it('counts millions in M', () => {
    expect(formatTokens(1_200_000)).toBe('1.2M')
    expect(formatTokens(2_000_000)).toBe('2M')
    expect(formatTokens(999_000_000)).toBe('999M')
  })

  it('counts billions in B, not thousands of millions', () => {
    expect(formatTokens(1_000_000_000)).toBe('1B')
    expect(formatTokens(1_163_000_000)).toBe('1.2B')
    expect(formatTokens(123_400_000_000)).toBe('123B')
  })

  it('counts trillions in T', () => {
    expect(formatTokens(1_000_000_000_000)).toBe('1T')
    expect(formatTokens(1_500_000_000_000)).toBe('1.5T')
    expect(formatTokens(116_300_000_000_000)).toBe('116T')
  })

  it('drops the decimal from 100 up, as the smaller units do', () => {
    expect(formatTokens(100_000)).toBe('100k')
    expect(formatTokens(100_000_000)).toBe('100M')
    expect(formatTokens(100_000_000_000)).toBe('100B')
    expect(formatTokens(100_000_000_000_000)).toBe('100T')
  })
})
