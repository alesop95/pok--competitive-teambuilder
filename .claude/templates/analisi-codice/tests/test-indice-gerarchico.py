"""Esercita la CLI comune su una raccolta annidata con entrambi i client."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile


def build(root, relative, title, html=False):
    folder=root/'ricerche'/relative
    folder.mkdir(parents=True)
    (folder/'ricerca.json').write_text(json.dumps({'titolo':title,'termini':[]}),encoding='utf-8')
    (folder/'analisi.md').write_text('# '+title+'\n',encoding='utf-8')
    if html:
        (folder/(title+'.html')).write_text('<p>Pagina sintetica</p>',encoding='utf-8')


def main():
    client=sys.argv[1]
    if client not in ('claude','codex'):
        raise ValueError('Client di prova inatteso')
    explicit=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None
    tool=explicit or Path(__file__).resolve().parents[1]/'tools/ricerca.py'
    with tempfile.TemporaryDirectory(prefix='test-indice-ricerche-') as temporary:
        root=Path(temporary)
        build(root,'base','Ricerca tecnica',html=True)
        build(root,'raccolta/processo','Revisione del processo')
        build(root,'raccolta/gruppo/sottogruppo/tema','Conferma ordine',html=True)
        build(root,'altri/riservato','Fuori raccolta')
        config=root/'analisi-codice.json'
        config.write_text(json.dumps({'cartella_desktop':'Non richiesta nella prova'}),encoding='utf-8')
        def execute():
            return subprocess.run([sys.executable,'-B',str(tool),'indice'],cwd=root,capture_output=True,timeout=60)
        def valid():
            result=execute()
            if result.returncode:
                raise AssertionError(result.stderr.decode(errors='replace'))
        valid()
        md=root/'ricerche/indice.md'
        html=md.with_suffix('.html')
        assert 'Revisione del processo' not in md.read_text(encoding='utf-8')
        config.write_text(json.dumps({'raccolte_indice':[{'cartella':'raccolta','titolo':'Migrazione'}]}),encoding='utf-8')
        valid()
        text=md.read_text(encoding='utf-8')
        page=html.read_text(encoding='utf-8')
        assert '## Migrazione' in text and '### gruppo / sottogruppo' in text
        assert 'Revisione del processo' in page and 'Pagina da generare' in page
        assert 'href="raccolta/processo/analisi.md"' not in page
        assert 'href="raccolta/gruppo/sottogruppo/tema/Conferma%20ordine.html"' in page
        assert 'Ricerca tecnica' in page and 'Fuori raccolta' not in page
        def signature():return [(p.read_bytes(),p.stat().st_mtime_ns) for p in (md,html)]
        before=signature()
        valid()
        assert before==signature(),'La seconda generazione ha riscritto i file'
        config.write_text(json.dumps({'raccolte_indice':[{'cartella':'../','titolo':'Esterno'}]}),encoding='utf-8')
        assert execute().returncode!=0 and before==signature(),'Una raccolta fuori perimetro deve essere respinta'
    print(f'{client}: percorso classico, gerarchia, collegamenti, idempotenza e perimetro verificati')


if __name__=='__main__':
    main()
