import { FlatCompat } from "@eslint/eslintrc";
import js from "@eslint/js";
import tseslint from "typescript-eslint";
import prettier from "eslint-config-prettier";

const compat = new FlatCompat({ baseDirectory: import.meta.dirname });

export default tseslint.config(
  {
    ignores: [
      ".next/**",
      "node_modules/**",
      "coverage/**",
      "playwright-report/**",
      "test-results/**",
      "next-env.d.ts",
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.strict,
  // `next/core-web-vitals` already registers eslint-plugin-jsx-a11y and its a11y
  // rules; do NOT add jsx-a11y separately (it would redefine the plugin).
  ...compat.extends("next/core-web-vitals", "next/typescript"),
  // Keep last: turns off stylistic rules that conflict with Prettier.
  prettier,
);
