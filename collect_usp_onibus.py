name: Coleta Onibus SPTrans USP

on:
  workflow_dispatch:

permissions:
  contents: write

jobs:
  coletar_onibus:
    runs-on: ubuntu-latest
    steps:
      - name: Baixar repositorio
        uses: actions/checkout@v4

      - name: Configurar Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Instalar dependencias
        run: pip install -r requirements.txt

      - name: Executar coleta de onibus SPTrans
        env:
          SPTRANS_TOKEN: ${{ secrets.SPTRANS_TOKEN }}
        run: python collect_usp_onibus.py

      - name: Salvar dados no repositorio
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "github-actions[bot]@https://github.com"
          git add data/
          git diff --staged --quiet || git commit -m "Dados Onibus USP $(date -u +'%Y-%m-%d %H:%M:%S')"
          git pull --rebase
          git push
