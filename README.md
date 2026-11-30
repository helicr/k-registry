<!-- kordada:header:start -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset=".github/assets/kordada-icon-dark.svg">
    <img src=".github/assets/kordada-icon-light.svg" width="72" alt="Kordada">
  </picture>
</p>
<h1 align="center">k-registry</h1>
<p align="center"><b>Kordada Studio</b><br>
ES: Integramos la IA en tu empresa, y avanzamos juntos.<br>
EN: We integrate AI into your company, and climb together.</p>
<!-- kordada:header:end -->


**ES.** Registro de K-Gear: el servicio que Kordada opera en su GCP (`kordada-registry-prod` / `-dev`, `europe-west1`) para publicar MCP, plugins y packs de skills firmados, y el constructor de paquetes offline `.kgb`. Cada instalación de Kordada Studio se sincroniza siempre desde dentro hacia fuera; nada se instala sin aprobación del Admin. Diseño: ADR 0017 en `kordada-brand-docs`.

**EN.** K-Gear registry: the service Kordada runs in its own GCP to publish signed MCPs, plugins and skill packs, plus the offline `.kgb` bundle builder. Each Kordada Studio installation always syncs from the inside out; nothing is installed without Admin approval. Design: ADR 0017 in `kordada-brand-docs`.

> Este repositorio no se entrega al cliente. / This repository is not shipped to customers.

## Estado / Status

**ES.** Hoy el repo contiene el **constructor local** (R1.8): a partir de una carpeta de releases genera el índice por canal firmado, los avisos firmados y los `.kgb` completos y delta firmados, con el escritor de `kordada-gear-sdk`. Lo que **falta** es de la fase 2: la API en Cloud Run (activaciones, tokens, índice filtrado, descargas), el firmante KMS real (`signing/kms.py` es solo un esqueleto), el Terraform y el portal.

**EN.** Today the repo holds the **local builder** (R1.8): from a releases folder it produces the signed per-channel index, the signed advisories and the signed full and delta `.kgb` files, using the `kordada-gear-sdk` writer. What is **missing** belongs to phase 2: the Cloud Run API (activations, tokens, filtered index, downloads), the real KMS signer (`signing/kms.py` is only a skeleton), Terraform and the portal.

## Instalación / Installation

**ES.** Python 3.12. El paquete depende de `kordada-gear-sdk[kgb]` (rama con el paquete `registry`). En desarrollo, `pyproject.toml` lo busca en la carpeta hermana (`../kordada-gear-sdk`, ruta relativa y editable). Para otra ubicación:

**EN.** Python 3.12. The package depends on `kordada-gear-sdk[kgb]` (the branch with the `registry` package). In development `pyproject.toml` looks for it in the sibling folder (`../kordada-gear-sdk`, relative and editable). For another location:

```bash
uv sync --all-extras                                  # con el SDK hermano / with the sibling SDK
# o / or, SDK en otra ruta / SDK elsewhere:
uv pip install -e "<ruta/path>/kordada-gear-sdk[kgb]" -e ".[dev]"
# sin instalar (tests) / without installing (tests):
PYTHONPATH=<ruta/path>/kordada-gear-sdk/src pytest   # PowerShell: $env:PYTHONPATH="..."
```

## Construir un paquete en local / Build a package locally

**ES.** Carpeta de releases de entrada:

**EN.** Input releases folder:

```text
releases/
  catalog.json                    {"items": {"<id>": {"entitlement": "<entitlement>"}}}
  advisories.json                 opcional / optional: {"advisories": [], "withdrawn": [], "keys": {}}
  licence/kordada-licence.jwt     opcional / optional (si falta: --customer y --entitlements)
  items/<id>/<versión>/release.json [+ release.json.sig] y sus artefactos / and its artifacts
  oci/...                         opcional / optional
```

**ES.** Un `release.json` sin `.sig` se canonicaliza y se firma con el rol `metadata`; con `.sig` se respeta. Cada artefacto se comprueba contra su release (SHA-256 y tamaño).

**EN.** A `release.json` without `.sig` is canonicalised and signed with the `metadata` role; with a `.sig` it is kept. Each artifact is checked against its release (SHA-256 and size).

```bash
# Paquete completo / full package
k-registry bundle build --channel stable --from releases --out dist --test-signer
# Delta desde la sequence 1 / delta from sequence 1
k-registry bundle build --channel stable --from releases --out dist --delta-from 1 --test-signer
# Solo índice, avisos y releases firmados / only signed index, advisories and releases
k-registry index build --channel stable --from releases --out dist-index --test-signer
```

**ES.** Opciones útiles: `--customer`, `--entitlements a,b`, `--now <ISO con zona>` (reproducible), `--expires-days` (14 en el índice en línea, 90 en el `.kgb`), `--sequence N`, `--state-dir` (por defecto `<out>/state`), `--no-oci`, `--level`.

**EN.** Useful options: `--customer`, `--entitlements a,b`, `--now <ISO with zone>` (reproducible), `--expires-days` (14 for the online index, 90 for the `.kgb`), `--sequence N`, `--state-dir` (default `<out>/state`), `--no-oci`, `--level`.

**ES.** Estado: en `<state-dir>/<canal>/` se guardan `state.json` y `introduced.json`. `sequence` solo sube cuando cambia el contenido del canal (si nada cambió se reconstruye el mismo resultado byte a byte). Un delta exige que su base sea una `sequence` ya publicada **en ese canal** y menor que la actual; si no, se rechaza sin gastar `sequence`. Conserva la carpeta de estado entre construcciones.

**EN.** State: `<state-dir>/<channel>/` keeps `state.json` and `introduced.json`. `sequence` only grows when the channel content changes (if nothing changed, the same result is rebuilt byte for byte). A delta needs its base to be an already published `sequence` **of that channel**, lower than the current one; otherwise it is rejected without spending a `sequence`. Keep the state folder between builds.

> **ES.** `--test-signer` firma con una semilla **pública** del SDK: sirve para pruebas y desarrollo, nunca para publicar. Sin él, la CLI se niega (el firmante KMS es de la fase 2). Un índice en línea (14 días) y el de un `.kgb` (90 días) con la misma `sequence` tienen bytes distintos: un cliente que importe ambos los verá como conflicto; publica uno por `sequence` o alinea `--expires-days`.
>
> **EN.** `--test-signer` signs with a **public** SDK seed: for tests and development, never to publish. Without it the CLI refuses (the KMS signer is phase 2). An online index (14 days) and a `.kgb` index (90 days) with the same `sequence` have different bytes: a client importing both will see a conflict; publish one per `sequence` or align `--expires-days`.

## API de Python / Python API

```python
from k_registry.builder import build_index, build_kgb, load_source
from k_registry.signing.local import LocalSigner   # solo pruebas / tests only

built = build_kgb(load_source("releases"), "stable", signer=LocalSigner(),
                  state_dir="state", now=now_utc, delta_from=None)
built.data, built.name, built.sha256, built.sequence
```

**ES.** `k_registry.signing.base.Signer` es la interfaz inyectable (`for_role("metadata" | "bundle")`). `signing/local.py` es el firmante de pruebas; `signing/kms.py` es un esqueleto documentado.

**EN.** `k_registry.signing.base.Signer` is the injectable interface (`for_role("metadata" | "bundle")`). `signing/local.py` is the test signer; `signing/kms.py` is a documented skeleton.

## Pruebas / Tests

```bash
pytest && ruff check . && ruff format --check .
```

**ES.** Sin red ni credenciales: los tests derivan las claves de la semilla pública del SDK y no escriben ficheros de clave.

**EN.** No network or credentials: tests derive keys from the SDK public seed and write no key files.