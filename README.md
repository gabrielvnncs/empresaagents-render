# Render 3D (repositório gerado automaticamente)

**Não edite à mão.** Este repositório é montado e atualizado pelo escritório (repositório privado) a cada render: o
código de render vem de uma lista branca do próprio escritório e qualquer mudança feita aqui é sobrescrita.

## O que é

Só o necessário para renderizar cenas 3D com o Blender no GitHub Actions (runner padrão, grátis em repositório
público):

- `backend/estudio3d/` — o renderizador (`render3d.py`), os scripts que rodam dentro do Blender (`blender/`), a
  conferência dos assets (`assets.py`) e a cifra (`cofre.py`);
- `assets/3d/` — modelos low-poly da Kenney, licença **CC0 1.0** (domínio público), conferidos por SHA-256
  (`manifesto.json`; detalhes em `assets/3d/LICENCAS.md`);
- `.github/workflows/render.yml` — o workflow (planejar + uma parte por job).

## Segurança

- Os trabalhos chegam **cifrados** (`trabalhos/<id>/trabalho.enc`, Fernet) e os resultados saem **cifrados**
  (artifacts só com `*.enc`, retenção de 1 dia). A chave fica no secret `RENDER_CHAVE` deste repositório e no
  escritório; nunca no código nem no log.
- O log só mostra contagens, ids de cena, quadros, tempos e núcleos.
- Gatilhos: push no branch `fila-render` (o escritório) e disparo manual. Pull requests e forks não disparam render nem
  recebem o secret.
- Ids dos trabalhos são opacos (o significado fica só no escritório).

## Licença

Código: uso interno do escritório, publicado apenas para rodar o render. Assets 3D: CC0 1.0 (Kenney, www.kenney.nl).
