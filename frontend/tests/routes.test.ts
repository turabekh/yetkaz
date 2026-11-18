import { describe, expect, it } from 'vitest'
import { routes } from '../src/router/routes'

describe('route groups', () => {
  it.each(['/', '/staff', '/admin'])('%s has a lazy layout with a home child', (path) => {
    const group = routes.find((route) => route.path === path)

    expect(group).toBeDefined()
    expect(typeof group?.component).toBe('function')
    expect(group?.children?.some((child) => child.path === '')).toBe(true)
  })
})
