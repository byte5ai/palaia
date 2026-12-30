import js from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";
import reactRefresh from "eslint-plugin-react-refresh";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist"] },
  {
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      ecmaVersion: 2023,
      globals: globals.browser,
    },
    plugins: {
      "react-hooks": reactHooks,
      "react-refresh": reactRefresh,
    },
    rules: {
      ...reactHooks.configs.recommended.rules,
      // A field with a restriction uses components/RestrictedInput.tsx, so all
      // of them behave the same way (docs/design/system.md §2.1).
      "no-restricted-syntax": [
        "error",
        ...["[name.name=/^(inputMode|maxLength|pattern)$/]", "[name.name='type'][value.value=/^(number|url|email|tel)$/]"].map(
          (attribute) => ({
            selector: `JSXOpeningElement[name.name=/^(input|textarea|Input|LabeledInput)$/] > JSXAttribute${attribute}`,
            message: "Use NameInput, NumberInput, AddressInput, LimitedText or RestrictedInput.",
          }),
        ),
      ],
      // The two context hooks live next to their providers on purpose;
      // everything else a component file exports is a component (issue 399).
      "react-refresh/only-export-components": [
        "warn",
        {
          allowConstantExport: true,
          allowExportNames: ["useToast", "useTheme"],
        },
      ],
    },
  },
);
