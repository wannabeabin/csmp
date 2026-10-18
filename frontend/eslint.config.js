import js from '@eslint/js'
import pluginVue from 'eslint-plugin-vue'
import globals from 'globals'

export default [
  {
    ignores: ['dist/**', 'node_modules/**'],
  },
  js.configs.recommended,
  ...pluginVue.configs['flat/recommended'],
  {
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: {
        ...globals.browser,
        ...globals.node,
      },
    },
    rules: {
      // 与既有代码风格对齐：模板排版交给 Prettier，不在此强制
      'vue/multi-word-component-names': 'off',
      'vue/attributes-order': 'off',
      'vue/max-attributes-per-line': 'off',
      'vue/singleline-html-element-content-newline': 'off',
      'vue/html-self-closing': 'off',
      'vue/html-indent': 'off',
      'vue/html-closing-bracket-newline': 'off',
      'vue/first-attribute-linebreak': 'off',
      // 未使用变量只提示，避免历史代码阻塞构建
      'no-unused-vars': ['warn', { argsIgnorePattern: '^_', caughtErrors: 'none' }],
      // 允许空的 catch（多处用于忽略非关键错误）
      'no-empty': ['error', { allowEmptyCatch: true }],
      // 中文内容里的全角空格是正常排版
      'no-irregular-whitespace': 'off',
      // 单行按钮等短标签不强制换行
      'vue/multiline-html-element-content-newline': 'off',
    },
  },
]
