# Contribuir / Contributing

**ES.** Gracias por contribuir a Kordada. Sigue la [guía de nomenclatura](https://github.com/helicr/kordada-brand-docs/blob/main/docs/nomenclatura.md).

**EN.** Thanks for contributing to Kordada. Follow the [naming guide](https://github.com/helicr/kordada-brand-docs/blob/main/docs/nomenclatura.md).

## Flujo / Workflow

1. ES: Crea una rama `tipo/<issue>-descripcion-corta` desde `main`. EN: Branch `type/<issue>-short-description` off `main`.
2. ES: Instala los hooks: `uvx pre-commit install`. EN: Install hooks: `uvx pre-commit install`.
3. ES: Commits convencionales: `feat(k-agent): ...`. EN: Conventional commits: `feat(k-agent): ...`.
4. ES: `uv run ruff check . && uv run pytest` antes de abrir el PR. EN: run them before opening the PR.
5. ES: Abre un PR con la plantilla; necesita revisión de CODEOWNERS y CI en verde. EN: Open a PR using the template; needs CODEOWNERS review and green CI.

## Reglas / Rules

- ES: Nada de credenciales en el código; van en `.secrets/` (fuera del repo). EN: No credentials in code; they live in `.secrets/` (outside the repo).
- ES: Contenido y documentación bilingües; nombres de producto idénticos en ambos idiomas. EN: Bilingual content and docs; product names identical in both languages.
- ES: Identificadores de código en inglés. EN: Code identifiers in English.
