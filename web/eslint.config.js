import js from '@eslint/js'
import reactHooks from 'eslint-plugin-react-hooks'
import { defineConfig, globalIgnores } from 'eslint/config'
import globals from 'globals'
import tseslint from 'typescript-eslint'

export default defineConfig([
  globalIgnores(['dist', 'public', 'src/api/generated', 'playwright-report', 'test-results']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [js.configs.recommended, tseslint.configs.recommended, reactHooks.configs.flat.recommended],
    languageOptions: { globals: globals.browser },
    rules: {
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      // Other features are used only through their index.ts (contract section 15.2).
      'no-restricted-imports': ['error', { patterns: ['@/features/*/*'] }],
    },
  },
  { files: ['**/*.mjs', '*.js'], extends: [js.configs.recommended], languageOptions: { globals: globals.node } },
])
