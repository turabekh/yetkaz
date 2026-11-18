export interface KeyValueStorage {
  read(key: string): string | null
  write(key: string, value: string): void
}

export function browserStorage(): KeyValueStorage {
  return {
    read(key) {
      try {
        return globalThis.localStorage.getItem(key)
      } catch {
        return null
      }
    },
    write(key, value) {
      try {
        globalThis.localStorage.setItem(key, value)
      } catch {
        return
      }
    }
  }
}
