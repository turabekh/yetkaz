import { describe, expect, it } from 'vitest'
import { formatQty, isAtMax, isAtMin, milliToText, stepDown, stepUp, toMilli, typedQty } from '../src/core/domain/quantity'

describe('quantity in thousandths', () => {
  it.each([
    ['0.1', 100],
    [0.3, 300],
    ['1.5', 1500],
    ['2', 2000],
    ['0.0015', 2],
    ['0.0014', 1],
    [0.0015, 2],
    ['-1.25', -1250]
  ] as const)('%s is %i thousandths', (qty, milli) => {
    expect(toMilli(qty)).toBe(milli)
  })

  it('rejects text that is not a number', () => {
    expect(() => toMilli('abc')).toThrow()
  })

  it.each([
    [1500, '1.5'],
    [2000, '2'],
    [125, '0.125'],
    [-250, '-0.25']
  ])('%i thousandths prints as %s', (milli, text) => {
    expect(milliToText(milli)).toBe(text)
  })
})

describe('stepping', () => {
  it.each([
    { name: 'piece up', qty: 1, range: { step: 1, min: 1 }, up: 2, down: 1 },
    { name: 'half kilo', qty: 1.5, range: { step: 0.5, min: 0.5 }, up: 2, down: 1 },
    { name: 'tenth litre', qty: 0.2, range: { step: 0.1, min: 0.1 }, up: 0.3, down: 0.1 },
    { name: 'below min goes to min', qty: 0, range: { step: 0.5, min: 1 }, up: 1, down: 1 },
    { name: 'down clamps to min', qty: 0.7, range: { step: 0.5, min: 0.5 }, up: 1.2, down: 0.5 },
    { name: 'capped at max', qty: 4.5, range: { step: 1, min: 1, max: 5 }, up: 5, down: 3.5 }
  ])('$name', ({ qty, range, up, down }) => {
    expect(stepUp(qty, range)).toBe(up)
    expect(stepDown(qty, range)).toBe(down)
  })

  it('adds 0.1 thirty times without float drift', () => {
    let qty = 0
    for (let i = 0; i < 30; i += 1) qty = stepUp(qty, { step: 0.1, min: 0.1 })
    expect(qty).toBe(3)
  })

  it('knows the ends of the range', () => {
    expect(isAtMin(0.5, { step: 0.5, min: 0.5 })).toBe(true)
    expect(isAtMin(1, { step: 0.5, min: 0.5 })).toBe(false)
    expect(isAtMax(5, { step: 1, min: 1, max: 5 })).toBe(true)
    expect(isAtMax(5, { step: 1, min: 1 })).toBe(false)
  })

  it('formats with a decimal comma and the unit', () => {
    expect(formatQty(1.5, 'kg')).toBe('1,5 kg')
    expect(formatQty(3, 'dona')).toBe('3 dona')
  })
})

describe('typed quantity', () => {
  it('accepts comma or dot, snaps to the step and keeps inside the range', () => {
    const kg = { step: 0.1, min: 0.1, max: 20 }
    expect(typedQty('5', kg)).toBe(5)
    expect(typedQty(' 2,5 ', kg)).toBe(2.5)
    expect(typedQty('1.26', kg)).toBe(1.3)
    expect(typedQty('.5', kg)).toBe(0.5)
    expect(typedQty('3.', kg)).toBe(3)
    expect(typedQty('0.01', kg)).toBe(0.1)
    expect(typedQty('99', kg)).toBe(20)
    expect(typedQty('0', kg)).toBe(0)
    expect(typedQty('1.2', { step: 0.5, min: 0.5 })).toBe(1)
    expect(typedQty('2.4', { step: 1, min: 1 })).toBe(2)
  })

  it('rejects anything that is not a plain number', () => {
    const range = { step: 1, min: 1 }
    for (const text of ['', 'abc', '-2', '1,2,3', '1e3', ',']) expect(typedQty(text, range)).toBeNull()
  })
})
