"""La CLI distingue una norma documentata da un pacchetto con file mancanti."""

import json
import subprocess
import sys
from pathlib import Path

import pytest


TOOLS = Path(__file__).resolve().parents[1]


@pytest.fixture
def ambiente(tmp_path):
    template = tmp_path / "template"
    project = tmp_path / "progetto"
    bundle = template / ".claude/templates"
    bundle.mkdir(parents=True)
    (project / ".claude/memory").mkdir(parents=True)
    (bundle / "PACKAGES.md").write_text(
        "| `norma-esempio` | Una norma | Quando serve | Decisione |\n",
        encoding="utf-8",
    )
    recipes = {
        "versione": 1,
        "comuni": [],
        "ricette": {"norma-esempio": {"tipo": "normativo", "file": []}},
    }
    entry = {
        "stato": "adottato",
        "data": "2026-12-16",
        "riscontro_normativo": {
            "percorso": ".claude/memory/decisions.md",
            "titolo": "ADR-001",
        },
    }
    document = project / ".claude/memory/decisions.md"
    document.write_text(
        "# Decisioni\n\n## ADR-001 - Norma adottata\n\nStato: accettata.\n",
        encoding="utf-8",
    )

    def run():
        (bundle / "pacchetti-istanza.json").write_text(
            json.dumps(recipes), encoding="utf-8"
        )
        (project / ".claude/pacchetti.json").write_text(
            json.dumps({"versione": 1, "pacchetti": {"norma-esempio": entry}}),
            encoding="utf-8",
        )
        report = tmp_path / "report.json"
        report.unlink(missing_ok=True)
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                str(TOOLS / "verifica-pacchetti.py"),
                "--progetto",
                str(project),
                "--template",
                str(template),
                "--json",
                str(report),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        rows = json.loads(report.read_text(encoding="utf-8")) if report.exists() else []
        return result, rows

    return recipes, entry, document, run


def test_norma_documentata_non_richiede_file_fittizi(ambiente):
    _, _, _, run = ambiente
    result, rows = run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert rows[0]["istanza"] == "normativa-documentata"
    assert rows[0]["richiesti"] == []


def test_norma_senza_riferimento_resta_da_documentare(ambiente):
    _, entry, _, run = ambiente
    del entry["riscontro_normativo"]
    result, rows = run()
    assert result.returncode == 1
    assert rows[0]["istanza"] == "normativa-da-documentare"


def test_norma_con_documento_assente_non_passa(ambiente):
    _, _, document, run = ambiente
    document.unlink()
    result, rows = run()
    assert result.returncode == 1
    assert rows[0]["istanza"] == "normativa-da-documentare"


def test_il_riferimento_deve_trovare_il_titolo_della_decisione(ambiente):
    _, _, document, run = ambiente
    result, _ = run()
    assert result.returncode == 0
    document.write_text("# Decisioni\n\n## ADR-002 - Altra norma\n", encoding="utf-8")
    result, rows = run()
    assert result.returncode == 1
    assert rows[0]["istanza"] == "normativa-da-documentare"


def test_un_titolo_citato_soltanto_nella_prosa_non_basta(ambiente):
    _, _, document, run = ambiente
    document.write_text("# Decisioni\n\nIl riferimento ADR-001 resta da decidere.\n", encoding="utf-8")
    result, rows = run()
    assert result.returncode == 1
    assert rows[0]["istanza"] == "normativa-da-documentare"


def test_un_pacchetto_ordinario_vuoto_non_diventa_una_norma(ambiente):
    recipes, entry, _, run = ambiente
    del recipes["ricette"]["norma-esempio"]["tipo"]
    entry["tipo"] = "normativo"
    result, rows = run()
    assert result.returncode == 1
    assert rows[0]["istanza"] == "non-verificabile"


def test_i_file_richiesti_non_si_aggirano_con_un_riferimento(ambiente):
    recipes, _, _, run = ambiente
    recipes["ricette"]["norma-esempio"]["file"] = [
        {"origine": ".claude/templates/esempio/tool.py", "destinazione": "tools/tool.py"}
    ]
    result, rows = run()
    assert result.returncode == 1
    assert rows[0]["istanza"] == "non-istanziato"


def test_il_riferimento_normativo_non_esce_dal_progetto(ambiente):
    _, entry, document, run = ambiente
    outside = document.parents[3] / "fuori.md"
    outside.write_text("## ADR-001 - Esterna\n", encoding="utf-8")
    entry["riscontro_normativo"]["percorso"] = str(outside)
    result, _ = run()
    assert result.returncode == 2
    assert "percorso" in result.stderr


def test_una_lista_vuota_non_elude_i_file_previsti_dalla_ricetta(ambiente):
    recipes, entry, _, run = ambiente
    recipes["ricette"]["norma-esempio"]["file"] = [
        {"origine": ".claude/templates/esempio/tool.py", "destinazione": "tools/tool.py"}
    ]
    entry["file"] = []
    result, _ = run()
    assert result.returncode == 1
