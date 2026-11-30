# Licenças dos assets 3D (Estilo D)

Todos os modelos em `assets/3d/` são de pacotes **CC0 1.0** (domínio público: uso comercial permitido, atribuição **não** obrigatória). A licença foi conferida na página oficial de cada pacote e no `License.txt` que vem dentro do pacote (copiado em cada pasta). Conferido em **26/11/2026**.

| Pacote | Autor | Versão | URL oficial | Licença | Modelos usados |
|---|---|---|---|---|---|
| mini-characters | Kenney (www.kenney.nl) | 2.0 | https://kenney.nl/assets/mini-characters | CC0 1.0 (conferida em 26/11/2026) | 13 |
| furniture-kit | Kenney (www.kenney.nl) | 2.0 | https://kenney.nl/assets/furniture-kit | CC0 1.0 (conferida em 26/11/2026) | 46 |
| city-kit-suburban | Kenney (www.kenney.nl) | 2.0 | https://kenney.nl/assets/city-kit-suburban | CC0 1.0 (conferida em 26/11/2026) | 16 |
| city-kit-roads | Kenney (www.kenney.nl) | 2.2 | https://kenney.nl/assets/city-kit-roads | CC0 1.0 (conferida em 26/11/2026) | 15 |
| car-kit | Kenney (www.kenney.nl) | 3.1 | https://kenney.nl/assets/car-kit | CC0 1.0 (conferida em 26/11/2026) | 7 |
| nature-kit | Kenney (www.kenney.nl) | 2.1 | https://kenney.nl/assets/nature-kit | CC0 1.0 (conferida em 26/11/2026) | 23 |

## Por que estes pacotes

- **Kenney** (kenney.nl): personagens low-poly com esqueleto e animações prontas (Mini Characters 2.0: idle, walk, sprint, sit, interact, holding, crouch…), mobília, cidade, carros e natureza — tudo CC0.
- **Quaternius** (quaternius.com) também é CC0 (conferido nas páginas dos pacotes), mas os arquivos só são distribuídos por pastas do Google Drive/itch.io, sem link direto estável; ficaram de fora desta etapa (dá para acrescentar ao manifesto depois, com SHA-256).

## Onde ficam e por quê

- No próprio repositório (≈ 6 MB: só os GLB usados pelo catálogo + 4 texturas pequenas), com SHA-256 de cada arquivo em `manifesto.json` (o render confere antes de importar).
- Sem Git LFS: o plano Free do GitHub tem cota pequena de banda de LFS, e cada run do Actions baixaria tudo de novo. Com os arquivos no repositório, o `actions/checkout` já entrega os assets ao runner sem custo extra.
- Uma Release com anexos também funcionaria, mas exige upload manual e um passo a mais no workflow; para ~6 MB não compensa.

## Como atualizar

Baixe o pacote na página oficial, copie só os GLB necessários para `assets/3d/kenney/<pacote>/`, rode `python scripts/manifesto_3d.py` (recalcula os SHA-256) e confira a licença no `License.txt` do pacote.
