"""Legge lo stato dichiarato dalla CLI Codex, senza inferirlo dalla sola cache."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess


def leggi(radice, plugin, attesa=15):
    if not re.fullmatch(r'[A-Za-z0-9._-]+@[A-Za-z0-9._-]+', plugin):
        raise ValueError('Identificatore plugin non valido')
    comando = shutil.which('codex')
    if not comando:
        raise ValueError('CLI Codex non disponibile')
    ambiente = dict(os.environ, CODEX_HOME=str(Path(radice).resolve()))
    opzioni = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {'start_new_session': True}
    processo = subprocess.Popen([comando, 'plugin', 'list', '--json', '--marketplace', plugin.split('@', 1)[1]],
                               env=ambiente, cwd=str(Path(radice).resolve()), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, **opzioni)
    try:
        stdout, _ = processo.communicate(timeout=attesa)
    except subprocess.TimeoutExpired as errore:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/PID', str(processo.pid), '/T', '/F'],
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, check=False)
        else:
            import signal
            os.killpg(processo.pid, signal.SIGKILL)
        try:
            processo.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            processo.kill()
            processo.stdout.close()
            processo.stderr.close()
        raise ValueError('Stato Codex non verificabile: tempo massimo superato') from errore
    if processo.returncode:
        raise ValueError('Stato Codex non verificabile: CLI uscita ' + str(processo.returncode))
    try:
        dati = json.loads(stdout)
    except (ValueError, UnicodeError) as errore:
        raise ValueError('Stato Codex non verificabile: JSON non valido') from errore
    if not isinstance(dati, dict) or not isinstance(dati.get('installed'), list):
        raise ValueError('Stato Codex non verificabile: schema sconosciuto')
    if any(not isinstance(r, dict) or not isinstance(r.get('pluginId'), str)
           or r.get('installed') is not True or not isinstance(r.get('enabled'), bool)
           for r in dati['installed']):
        raise ValueError('Stato Codex non verificabile: elenco installato incoerente')
    trovati = [r for r in dati['installed'] if isinstance(r, dict) and r.get('pluginId') == plugin]
    if not trovati:
        return {'stato': 'assente', 'plugin': plugin}
    if len(trovati) != 1 or trovati[0].get('installed') is not True or not isinstance(trovati[0].get('enabled'), bool):
        raise ValueError('Stato Codex non verificabile: voce installata incoerente')
    return {'stato': 'attivo' if trovati[0]['enabled'] else 'disabilitato', 'plugin': plugin}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--radice', required=True)
    p.add_argument('--plugin', required=True)
    p.add_argument('--attesa', type=float, default=15)
    a = p.parse_args()
    if not 0 < a.attesa <= 120:
        p.error('attesa deve essere maggiore di zero e non oltre 120 secondi')
    try:
        risultato = leggi(a.radice, a.plugin, a.attesa)
    except (OSError, ValueError) as errore:
        print(json.dumps({'stato': 'indeterminato', 'errore': str(errore)}))
        return 1
    print(json.dumps(risultato))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
