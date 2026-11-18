import { describe, expect, it } from 'vitest'
import { ESLint } from 'eslint'

const eslint = new ESLint({ cwd: process.cwd() })

async function restrictedImportErrors(code: string, filePath: string): Promise<number> {
  const [result] = await eslint.lintText(code, { filePath })
  return result?.messages.filter((m) => m.ruleId === 'no-restricted-imports').length ?? 0
}

describe('src/core import boundary', { timeout: 30000 }, () => {
  it.each([
    "import { Notify } from 'quasar'\nexport const n = Notify\n",
    "import { colors } from 'quasar/src/utils'\nexport const c = colors\n",
    "import Page from '../ui/admin/AdminHomePage.vue'\nexport const p = Page\n",
    "import Page from 'src/ui/admin/AdminHomePage.vue'\nexport const p = Page\n"
  ])('rejects %s in src/core', async (code) => {
    expect(await restrictedImportErrors(code, 'src/core/stores/example.ts')).toBe(1)
  })

  it('allows pinia in src/core', async () => {
    expect(await restrictedImportErrors("import { defineStore } from 'pinia'\nexport const d = defineStore\n", 'src/core/stores/example.ts')).toBe(0)
  })

  it('allows quasar in src/ui', async () => {
    expect(await restrictedImportErrors("import { Notify } from 'quasar'\nexport const n = Notify\n", 'src/ui/admin/example.ts')).toBe(0)
  })
})
