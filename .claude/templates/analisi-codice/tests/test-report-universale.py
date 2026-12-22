"""Verifica il formato comune attraverso la CLI delle ricerche."""
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from uuid import uuid4


def main():
    client = sys.argv[1]
    assert client in ('claude', 'codex')
    tools = Path(__file__).resolve().parents[1] / 'tools'
    formato = runpy.run_path(str(tools / 'report-universale.py'))
    sezioni = {chiave: [f'Evidenza sintetica per {titolo.lower()}.', '']
               for chiave, titolo in formato['SEZIONI'] if chiave != 'architettura'}
    livelli = {nome: [f'Fonte sintetica per {nome.lower()}.', ''] for nome in formato['LIVELLI']}
    etichette = {'partenza': 'Versione 1', 'arrivo': 'Versione 2'}
    righe = formato['componi'](['---', 'titolo: Ricerca sintetica', '---', '', '# Ricerca sintetica'],
                               sezioni, livelli, etichette)
    assert righe == formato['componi'](righe[:5], sezioni, livelli, etichette)

    parent = (Path.cwd() / '_notes').resolve()
    assert parent.is_dir() and parent.parent == Path.cwd().resolve()
    root = parent / ('.test-report-universale-' + uuid4().hex)
    root.mkdir()
    try:
        ricerca = root / 'ricerche' / 'sintetica'
        ricerca.mkdir(parents=True)
        sorgenti = root / 'sorgenti'
        sorgenti.mkdir()
        (sorgenti / 'manifest.json').write_text('{"sorgenti": {}}', encoding='utf-8')
        config = ricerca / 'ricerca.json'
        config.write_text(json.dumps({'titolo': 'Ricerca sintetica', 'formato_report': 'universale',
                                      'etichette_report': etichette}), encoding='utf-8')
        md = ricerca / 'analisi.md'
        mappa = ricerca / 'mappa.md'
        mappa.write_text('## Mappa delle occorrenze\n\nUna riga di fonte sintetica.\n', encoding='utf-8')
        html = ricerca / 'Ricerca sintetica.html'

        def avvia(comando):
            return subprocess.run([sys.executable, '-B', str(tools / 'ricerca.py'), comando, 'sintetica'],
                                  cwd=root, capture_output=True, encoding='utf-8', errors='replace', timeout=60)

        md.write_text('\n'.join(r for r in righe if r != '### Sicurezza'), encoding='utf-8')
        esito = avvia('genera')
        assert esito.returncode and 'Formato universale' in esito.stdout and not html.exists(), esito
        md.write_text('\n'.join(righe) + '\n', encoding='utf-8')
        esito = avvia('genera')
        assert esito.returncode == 0 and html.is_file(), esito
        pagina = html.read_text(encoding='utf-8')
        assert pagina.index('Mappa delle occorrenze') < pagina.index('Difetti e rischi')
        assert 'Storia dei commit' in pagina and 'Versione 2' in pagina and 'Sicurezza' in pagina
        assert avvia('genera').returncode == 0 and html.read_text(encoding='utf-8') == pagina
        config.write_text(json.dumps({'titolo': 'Ricerca sintetica'}), encoding='utf-8')
        md.write_text('---\ntitolo: Ricerca sintetica\n---\n\n# Ricerca sintetica\n\n'
                      'Contenuto di una ricerca preesistente.\n', encoding='utf-8')
        esito = avvia('genera')
        assert esito.returncode == 0 and 'Contenuto di una ricerca preesistente' in html.read_text(encoding='utf-8'), esito
    finally:
        assert root.resolve().parent == parent and root.name.startswith('.test-report-universale-')
        shutil.rmtree(root)
    print(f'{client}: quattro livelli, storia, mappa, compatibilità e doppia generazione verificati')


if __name__ == '__main__':
    main()
