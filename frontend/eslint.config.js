import js from '@eslint/js'
import tseslint from 'typescript-eslint'
import pluginVue from 'eslint-plugin-vue'
import vueParser from 'vue-eslint-parser'
import globals from 'globals'

export const coreBoundary = {
  files: ['src/core/**/*.{ts,vue}'],
  rules: {
    'no-restricted-imports': [
      'error',
      {
        patterns: [
          { regex: '^quasar(/.*)?$', message: 'src/core must not import Quasar.' },
          { regex: '^@quasar/', message: 'src/core must not import Quasar.' },
          { regex: '^#q-app', message: 'src/core must not import Quasar.' },
          { regex: '(^|/)ui(/|$)', message: 'src/core must not import src/ui.' }
        ]
      }
    ]
  }
}

export default tseslint.config(
  { ignores: ['.quasar/**', 'dist/**', 'node_modules/**', 'src-pwa/sw/**'] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  ...pluginVue.configs['flat/recommended'],
  {
    files: ['**/*.vue'],
    languageOptions: {
      parser: vueParser,
      parserOptions: { parser: tseslint.parser, extraFileExtensions: ['.vue'], sourceType: 'module' }
    }
  },
  {
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: { ...globals.browser, ...globals.node }
    },
    rules: {
      'vue/multi-word-component-names': 'off',
      'vue/max-attributes-per-line': 'off',
      'vue/singleline-html-element-content-newline': 'off'
    }
  },
  coreBoundary
)
