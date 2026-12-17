import js from '@eslint/js';
import prettierRecommended from 'eslint-plugin-prettier/recommended';
import globals from 'globals';

export default [
  {
    ignores: ['**/.*', '**/*.min.js', '**/*-min.js', 'static/', '**/jquery.cookies.2.2.0.js'],
  },
  js.configs.recommended,
  prettierRecommended,
  {
    languageOptions: {
      ecmaVersion: 2022,
      sourceType: 'module',
      globals: {
        ...globals.browser,
        ...globals.jquery,
        ...globals.node,
        moment: 'readonly',
        Qs: 'readonly',
      },
    },
    rules: {
      'no-unused-vars': 'warn',
      'no-console': 'warn',
      // Keep the pre-upgrade lint policy; ESLint 10 newly recommends this rule.
      'no-useless-assignment': 'off',
    },
  },
];
