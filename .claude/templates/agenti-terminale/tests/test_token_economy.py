"""Prove effettive dei frontend PowerShell su profili isolati, senza account veri."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
if os.environ.get('TEST_TOKEN_TOOLS'):
    TOOLS = Path(os.environ['TEST_TOKEN_TOOLS'])
SHELL = shutil.which('powershell')


@unittest.skipUnless(SHELL and os.name == 'nt', 'Frontend PowerShell di Windows')
class TokenEconomyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='economia-token-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.profile = self.root / 'profilo'
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.profile.mkdir()
        for name in ['.claude-account1', '.codex-account1']:
            (self.profile / name).mkdir()
        self.state = self.root / 'stato.json'
        self.calls = self.root / 'chiamate.jsonl'
        self.state.write_text(json.dumps({'mode': 'valido', 'installed': []}), encoding='utf-8')
        self.fake = self.bin / 'fake.py'
        self.fake.write_text('''import json, os, sys
from pathlib import Path
p=Path(os.environ['FAKE_TOKEN_STATE']);s=json.loads(p.read_text());a=sys.argv[2:];tool=sys.argv[1]
with open(os.environ['FAKE_TOKEN_CALLS'],'a',encoding='utf-8') as f:f.write(json.dumps({'tool':tool,'args':a,'codex':os.environ.get('CODEX_HOME'),'claude':os.environ.get('CLAUDE_CONFIG_DIR'),'cwd':os.getcwd(),'pid':os.getpid()})+'\\n')
if s.get('mode')=='attesa':
 import time
 time.sleep(3)
if tool=='npx':
 mode=s.get('mode');codex=Path(os.environ.get('CODEX_HOME','')).name.startswith('.codex-account');n=20 if codex else 10
 if mode=='fallisce': print('backend unavailable');sys.exit(7)
 if mode=='schema': print('{}');sys.exit(0)
 if mode=='malformato': print('{not json');sys.exit(0)
 rows=[] if mode=='vuoto' else [{'date':'2026-12-18','inputTokens':n,'outputTokens':5,'cacheCreationTokens':0,'cacheReadTokens':3,'totalTokens':n+8}]
 print(json.dumps({'daily':rows}));sys.exit(0)
if tool=='codex' and a[:2]==['plugin','list']:
 if s.get('mode')=='fallisce': print('unavailable');sys.exit(7)
 print(json.dumps({'installed':s['installed'],'available':[]}));sys.exit(0)
if tool=='codex' and a[:2]==['plugin','add']:
 (Path(os.environ['CODEX_HOME'])/'plugins/cache/prova/strumento').mkdir(parents=True,exist_ok=True)
 s['installed']=[{'pluginId':a[2],'installed':True,'enabled':True}];p.write_text(json.dumps(s));sys.exit(0)
if tool=='claude' and a[:2]==['plugin','install']:
 r=Path(os.environ['CLAUDE_CONFIG_DIR'])/'plugins';r.mkdir(exist_ok=True)
 (r/'installed_plugins.json').write_text(json.dumps({'plugins':{a[-1]:[{'scope':'user'}]}}));sys.exit(0)
sys.exit(2)
''', encoding='utf-8')
        for tool in ['npx', 'codex', 'claude']:
            (self.bin / (tool + '.cmd')).write_text(
                '@"' + sys.executable + '" "' + str(self.fake) + '" ' + tool + ' %*\r\n', encoding='utf-8')
        self.env = dict(os.environ, USERPROFILE=str(self.profile),
                        PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                        FAKE_TOKEN_STATE=str(self.state), FAKE_TOKEN_CALLS=str(self.calls),
                        CODEX_HOME='origine-codex', CLAUDE_CONFIG_DIR='origine-claude',
                        PYTHONDONTWRITEBYTECODE='1')

    def mode(self, name):
        d = json.loads(self.state.read_text())
        d['mode'] = name
        self.state.write_text(json.dumps(d))

    def run_script(self, name, *args):
        return subprocess.run([SHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass',
                               '-File', str(TOOLS / name), *args], env=self.env,
                              capture_output=True, timeout=30)

    def json_output(self, result):
        try:
            return json.loads(result.stdout)
        except ValueError:
            self.fail('La modalita JSON emette testo estraneo: ' + result.stdout.decode('utf-8', 'replace')[:150])

    def plugin_values(self, client='codex'):
        p = self.root / 'valori.json'
        p.write_text(json.dumps({'plugin': {client: ['strumento@prova']}}))
        return str(p)

    def history(self):
        return [json.loads(x) for x in self.calls.read_text().splitlines()] if self.calls.exists() else []

    def test_consumo_delle_due_flotte_json_puro(self):
        result = self.run_script('Consumo-Agenti.ps1', '-Json')
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = self.json_output(result)
        self.assertEqual({x['Agente']: x['Token'] for x in rows}, {'Claude': 18, 'Codex': 28})

    def test_zero_soltanto_con_report_valido_vuoto(self):
        self.mode('vuoto')
        result = self.run_script('Consumo-Agenti.ps1', '-Json')
        self.assertEqual(result.returncode, 0)
        self.assertTrue(all(x['Token'] == 0 for x in self.json_output(result)))

    def test_backend_fallito_non_diventa_consumo_zero(self):
        self.mode('fallisce')
        result = self.run_script('Consumo-Agenti.ps1', '-Json')
        self.assertEqual(result.returncode, 1)
        self.assertTrue(all(x['Token'] is None for x in self.json_output(result)))

    def test_schema_sconosciuto_non_diventa_consumo_zero(self):
        self.mode('schema')
        result = self.run_script('Consumo-Agenti.ps1', '-Json')
        self.assertEqual(result.returncode, 1)
        self.assertTrue(all(x['Token'] is None for x in self.json_output(result)))

    def test_cache_codex_orfana_non_e_installazione(self):
        cache = self.profile / '.codex-account1/plugins/cache/prova/strumento'
        cache.mkdir(parents=True)
        result = self.run_script('Installa-Plugin.ps1', '-Valori', self.plugin_values(), '-Verifica')
        self.assertEqual(result.returncode, 1)
        self.assertIn(b'MANCA', result.stdout)

    def test_plugin_codex_disabilitato_dichiarato_e_conservato(self):
        d = {'mode': 'valido', 'installed': [{'pluginId': 'strumento@prova', 'installed': True, 'enabled': False}]}
        self.state.write_text(json.dumps(d))
        result = self.run_script('Installa-Plugin.ps1', '-Valori', self.plugin_values(), '-Verifica')
        self.assertEqual(result.returncode, 1)
        self.assertIn(b'disabilitato', result.stdout)
        self.assertFalse(any(x['args'][:2] == ['plugin', 'add'] for x in self.history()))

    def test_plugin_codex_installato_senza_cache_nella_posizione_presunta(self):
        self.state.write_text(json.dumps({'mode': 'valido', 'installed': [{'pluginId': 'strumento@prova', 'installed': True, 'enabled': True}]}))
        result = self.run_script('Installa-Plugin.ps1', '-Valori', self.plugin_values(), '-Verifica')
        self.assertEqual(result.returncode, 0)
        self.assertIn(b'presente', result.stdout)

    def test_installazione_codex_due_volte_non_duplica(self):
        values = self.plugin_values()
        first = self.run_script('Installa-Plugin.ps1', '-Valori', values)
        self.assertEqual(first.returncode, 0, first.stderr)
        before = self.state.read_bytes()
        second = self.run_script('Installa-Plugin.ps1', '-Valori', values)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(before, self.state.read_bytes())
        installs = [x for x in self.history() if x['tool'] == 'codex' and x['args'][:2] == ['plugin', 'add']]
        self.assertEqual(len(installs), 1)

    def test_installazione_claude_due_volte_non_duplica(self):
        values = self.plugin_values('claude')
        self.assertEqual(self.run_script('Installa-Plugin.ps1', '-Valori', values).returncode, 0)
        self.assertEqual(self.run_script('Installa-Plugin.ps1', '-Valori', values).returncode, 0)
        installs = [x for x in self.history() if x['tool'] == 'claude' and x['args'][:2] == ['plugin', 'install']]
        self.assertEqual(len(installs), 1)

    def test_stato_codex_non_leggibile_non_autorizza_installazione(self):
        self.mode('fallisce')
        result = self.run_script('Installa-Plugin.ps1', '-Valori', self.plugin_values())
        self.assertEqual(result.returncode, 1)
        self.assertFalse(any(x['args'][:2] == ['plugin', 'add'] for x in self.history()))

    def test_cache_orfana_riparata_senza_forza(self):
        (self.profile / '.codex-account1/plugins/cache/prova/strumento').mkdir(parents=True)
        values = self.plugin_values()
        self.assertEqual(self.run_script('Installa-Plugin.ps1', '-Valori', values).returncode, 0)
        installed = json.loads(self.state.read_text())['installed']
        self.assertTrue(installed and installed[0]['enabled'])
        self.assertEqual(self.run_script('Installa-Plugin.ps1', '-Valori', values).returncode, 0)
        self.assertEqual(len([x for x in self.history() if x['args'][:2] == ['plugin', 'add']]), 1)

    def test_schema_codex_inatteso_non_autorizza_installazione(self):
        self.state.write_text(json.dumps({'mode': 'valido', 'installed': [{'id_v2': 'sconosciuto'}]}))
        result = self.run_script('Installa-Plugin.ps1', '-Valori', self.plugin_values())
        self.assertEqual(result.returncode, 1)
        self.assertFalse(any(x['args'][:2] == ['plugin', 'add'] for x in self.history()))

    def test_verifica_codex_preserva_impostazioni_e_credenziali(self):
        root = self.profile / '.codex-account1'
        (root / 'auth.json').write_text('{"fixture":"da conservare"}')
        (root / 'config.toml').write_text('sandbox_mode = "workspace-write"\n')
        before = {p.name: p.read_bytes() for p in root.iterdir()}
        self.state.write_text(json.dumps({'mode': 'valido', 'installed': [{'pluginId': 'strumento@prova', 'installed': True, 'enabled': True}]}))
        result = self.run_script('Installa-Plugin.ps1', '-Valori', self.plugin_values(), '-Verifica')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, {p.name: p.read_bytes() for p in root.iterdir()})
        self.assertTrue(all(Path(x['cwd']) == root for x in self.history()))

    def test_timeout_termina_anche_il_figlio_del_comando(self):
        self.mode('attesa')
        result = subprocess.run([sys.executable, '-B', str(TOOLS / 'codex-plugin-stato.py'),
                                 '--radice', str(self.profile / '.codex-account1'),
                                 '--plugin', 'strumento@prova', '--attesa', '1'],
                                env=self.env, capture_output=True, timeout=8)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('tempo massimo', self.json_output(result)['errore'])
        self.assertTrue(self.history(), 'La prova deve avviare davvero il processo figlio')
        pid = self.history()[0]['pid']
        check = subprocess.run(['tasklist', '/FI', f'PID eq {pid}', '/FO', 'CSV', '/NH'], capture_output=True, timeout=5)
        self.assertNotIn(('"' + str(pid) + '"').encode(), check.stdout)

    def test_dettaglio_riusa_i_report_gia_letti(self):
        result = self.run_script('Consumo-Agenti.ps1', '-Dettaglio')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len([x for x in self.history() if x['tool'] == 'npx']), 2)


if __name__ == '__main__':
    unittest.main()
