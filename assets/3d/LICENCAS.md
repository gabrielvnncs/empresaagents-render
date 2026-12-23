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
| quaternius-ual | Quaternius (quaternius.com) | Universal Animation Library 1 + 2 (Standard) | https://opengameart.org/content/universal-animation-library (e https://opengameart.org/content/universal-animation-library-2) | CC0 1.0 (conferida em 30/11/2026 na página e no `License.txt`) | 2 (boneco + boneca, 40 animações) |
| quaternius-fazenda | Quaternius (quaternius.com) | Farm Animals | https://opengameart.org/content/lowpoly-animated-farm-animal-pack | CC0 1.0 (conferida em 30/11/2026 na página e no `License.txt`) | 7 (vaca, cavalo, lhama, porco, pug, ovelha, zebra) |

## Por que estes pacotes

- **Kenney** (kenney.nl): personagens low-poly com esqueleto e animações prontas (Mini Characters 2.0: idle, walk, sprint, sit, interact, holding, crouch…), mobília, cidade, carros e natureza — tudo CC0.
- **Quaternius** (E7.7a.2): bonecos animados do kit de cena. A *Universal Animation Library* (1 e 2, versão Standard, CC0) traz um manequim humanoide com rig `DEF-*` e as animações de andar, correr, pular, cair (Death01), levantar (LayToIdle), sentar, pegar, empurrar, agachar, consertar ajoelhado, interagir, falar, telefone, sim/não, braços cruzados, lanterna, carregar, arremessar, regar, subir 1 m (escada/muro), levar golpe (choque) etc. O *Farm Animals* (CC0) traz animais com esqueleto (vaca, cavalo e zebra com andar/correr/pular/cair; lhama, porco, pug e ovelha com parado/pular). Os arquivos vêm de links diretos e estáveis da OpenGameArt (página oficial do autor lá).
  - `scripts/preparar_bonecos_cc0.py` (roda no Blender) junta UAL 1 + UAL 2 num só `quaternius/ual/boneco.glb` (malha Draco, sem as animações de espada/pistola/magia e sem as variantes `_RM`, exceto `ClimbUp_1m_RM`), grava o manequim feminino em `boneca.glb` e converte os animais de FBX para GLB em `quaternius/animais/`. O `License.txt` original de cada pacote está na pasta.
  - O kit aplica por cima o estilo das fichas (roupa, pele, cabelo, acessórios) e o rosto com expressões da E7.2.

## Onde ficam e por quê

- No próprio repositório (≈ 6 MB: só os GLB usados pelo catálogo + 4 texturas pequenas), com SHA-256 de cada arquivo em `manifesto.json` (o render confere antes de importar).
- Sem Git LFS: o plano Free do GitHub tem cota pequena de banda de LFS, e cada run do Actions baixaria tudo de novo. Com os arquivos no repositório, o `actions/checkout` já entrega os assets ao runner sem custo extra.
- Uma Release com anexos também funcionaria, mas exige upload manual e um passo a mais no workflow; para ~6 MB não compensa.

## Como atualizar

Baixe o pacote na página oficial, copie só os GLB necessários para `assets/3d/kenney/<pacote>/`, rode `python scripts/manifesto_3d.py` (recalcula os SHA-256) e confira a licença no `License.txt` do pacote.
