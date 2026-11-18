const flagReadPattern = /\.on\(\s*(['"`])([a-z0-9_]+(?:\.[a-z0-9_]+)+)\1/g

export function flagKeysReadIn(source: string): string[] {
  return [...source.matchAll(flagReadPattern)].map((match) => match[2] ?? '')
}

export function unregisteredFlagReads(source: string, known: readonly string[]): string[] {
  return flagKeysReadIn(source).filter((key) => !known.includes(key))
}
