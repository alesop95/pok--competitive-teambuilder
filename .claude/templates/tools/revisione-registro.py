#!/usr/bin/env python3
"""Registro della revisione del codice prima di una milestone.

Decisione del proprietario del 2026-12-22: prima di proporre `chiudi` su una milestone che tocca
codice, l'agente fa revisionare il diff (Claude Code `/code-review`, Codex `/review`) e registra
qui che lo ha fatto, con l'impronta di ogni file di codice cambiato. Il passo `revisione` del
pre-commit confronta i file di codice in stage con il registro e avvisa per quelli che nessuna
revisione ha visto, o che sono cambiati dopo. Avvisa e non blocca: la revisione la giudica una
persona, e un controllo che blocca un commit urgente insegna a disattivarlo.

    python revisione-registro.py registra --esito "sintesi dei rilievi e di che cosa si e' fatto"
    python revisione-registro.py controlla --stage      i file di codice in stage (pre-commit)
    python revisione-registro.py controlla              i file di codice cambiati nell'albero
    python revisione-registro.py --autotest

Il registro vive nel livello privato, `_notes/revisione-ultima.json`, perche' l'esito puo' citare
dettagli del codice che non servono alla storia. L'impronta si calcola sul contenuto con i fine
riga normalizzati, cosi' la copia nell'albero e quella nello stage coincidono anche dove git
converte CRLF.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

REGISTRO = Path("_notes/revisione-ultima.json")
CODICE = {".py", ".ps1", ".psm1", ".sh", ".bash", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
          ".vue", ".svelte", ".astro", ".go", ".rs", ".java", ".kt", ".cs", ".c", ".h", ".cpp",
          ".hpp", ".rb", ".php", ".sql", ".lua", ".swift", ".dart", ".scala", ".r", ".jl",
          ".html", ".css", ".scss", ".tex", ".cls", ".sty", ".toml", ".yaml", ".yml"}


def git(radice: Path, *args: str, ingresso: bytes | None = None) -> bytes:
    p = subprocess.run(["git", "-C", str(radice), "-c", "core.quotepath=off", *args],
                       capture_output=True, input=ingresso)
    if p.returncode:
        raise SystemExit("revisione-registro: git non leggibile: " + p.stderr.decode("utf-8", "replace").strip())
    return p.stdout


def e_codice(percorso: str) -> bool:
    return Path(percorso).suffix.lower() in CODICE


def impronta(dati: bytes | None) -> str:
    if dati is None:
        return "eliminato"
    return hashlib.sha256(dati.replace(b"\r\n", b"\n")).hexdigest()


def cambiati_nell_albero(radice: Path) -> dict[str, str]:
    """File di codice cambiati rispetto a HEAD, nell'albero di lavoro, con la loro impronta."""
    voci = {}
    for riga in git(radice, "status", "--porcelain", "-uall", "-z").split(b"\0"):
        if len(riga) < 4:
            continue
        stato, nome = riga[:2].decode(), riga[3:].decode("utf-8")
        if not e_codice(nome):
            continue
        f = radice / nome
        voci[nome] = impronta(f.read_bytes() if f.is_file() else None) if "D" not in stato else "eliminato"
    return voci


def in_stage(radice: Path) -> dict[str, str]:
    voci = {}
    for nome in git(radice, "diff", "--cached", "--name-only", "--no-renames", "-z").split(b"\0"):
        nome = nome.decode("utf-8")
        if not nome or not e_codice(nome):
            continue
        p = subprocess.run(["git", "-C", str(radice), "cat-file", "blob", ":" + nome], capture_output=True)
        voci[nome] = impronta(p.stdout if p.returncode == 0 else None)
    return voci


def registra(radice: Path, esito: str, client: str) -> int:
    voci = cambiati_nell_albero(radice)
    if not voci:
        print("revisione-registro: nessun file di codice cambiato, niente da registrare")
        return 0
    f = radice / REGISTRO
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"il": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                             "client": client, "esito": esito, "file": voci},
                            indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"revisione-registro: registrata la revisione di {len(voci)} file di codice")
    return 0


def controlla(radice: Path, stage: bool) -> int:
    voci = in_stage(radice) if stage else cambiati_nell_albero(radice)
    if not voci:
        return 0
    f = radice / REGISTRO
    visti = json.loads(f.read_text(encoding="utf-8")).get("file", {}) if f.is_file() else {}
    scoperti = sorted(n for n, h in voci.items() if visti.get(n) != h)
    if not scoperti:
        print(f"revisione: {len(voci)} file di codice, tutti visti dall'ultima revisione registrata")
        return 0
    print(f"revisione: {len(scoperti)} file di codice su {len(voci)} senza revisione registrata per"
          " questo contenuto (avviso, non blocca). Prima di chiudi: /code-review in Claude Code,"
          " /review in Codex, poi revisione-registro.py registra --esito \"...\"")
    for n in scoperti[:20]:
        print("   " + n)
    if len(scoperti) > 20:
        print(f"   ... e altri {len(scoperti) - 20}")
    return 1


def autotest() -> int:
    errori = []
    with tempfile.TemporaryDirectory() as t:
        r = Path(t)
        git(r, "init", "-q")
        (r / "a.py").write_text("x = 1\n", encoding="utf-8")
        (r / "nota.md").write_text("prosa\n", encoding="utf-8")
        git(r, "add", "-A")
        git(r, "-c", "user.name=x", "-c", "user.email=prova@example.invalid", "commit", "-qm", "base")
        (r / "a.py").write_text("x = 2\n", encoding="utf-8")
        (r / "b.py").write_bytes(b"y = 1\r\n")
        (r / "nota.md").write_text("altra prosa\n", encoding="utf-8")
        if controlla(r, False) != 1:
            errori.append("codice cambiato senza registro non segnalato")
        registra(r, "prova", "autotest")
        if controlla(r, False) != 0:
            errori.append("dopo la registrazione il codice risulta ancora scoperto")
        git(r, "add", "-A")
        if controlla(r, True) != 0:
            errori.append("lo stage con fine riga convertiti non coincide con il registro")
        (r / "a.py").write_text("x = 3\n", encoding="utf-8")
        git(r, "add", "a.py")
        if controlla(r, True) != 1:
            errori.append("un file cambiato dopo la revisione non e' segnalato")
        git(r, "reset", "-q")
        (r / "a.py").write_text("x = 2\n", encoding="utf-8")
        (r / "b.py").unlink()
        (r / "nota.md").write_text("solo prosa\n", encoding="utf-8")
        git(r, "add", "nota.md")
        if controlla(r, True) != 0:
            errori.append("uno stage di sola prosa non dovrebbe chiedere revisione")
    for e in errori:
        print("autotest: " + e)
    if not errori:
        print("autotest: codice scoperto, registrazione, stage con CRLF, file cambiato dopo, sola prosa")
    return 1 if errori else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--radice", type=Path, default=Path("."))
    ap.add_argument("--autotest", action="store_true")
    sub = ap.add_subparsers(dest="comando")
    r = sub.add_parser("registra")
    r.add_argument("--esito", required=True)
    r.add_argument("--client", default="claude")
    c = sub.add_parser("controlla")
    c.add_argument("--stage", action="store_true")
    a = ap.parse_args()
    if a.autotest:
        return autotest()
    radice = Path(git(a.radice, "rev-parse", "--show-toplevel").decode().strip())
    if a.comando == "registra":
        return registra(radice, a.esito, a.client)
    if a.comando == "controlla":
        return controlla(radice, a.stage)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
