"""I plugin del filone qualita' del codice si fondono nel settings.json del progetto (passo 8c).

Decisione del proprietario del 2026-12-22: dichiarati nel progetto, non nell'account, cosi' arrivano
su ogni macchina e account. La fusione aggiunge, non spegne una scelta del progetto, convive con
l'aggancio della memoria di sessione (passo 8b) ed e' idempotente.
"""

import json
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
TEMPLATE = TOOLS.parents[2]
STRUMENTO = TOOLS / "allinea-dal-template.py"


def git(root, *args):
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def test_plugin_fusi_rispettando_il_progetto_e_idempotenti(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude/settings.json").write_text('{"enabledPlugins": {"ponytail@ponytail": false}}\n', encoding="utf-8")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "-c", "user.name=x", "-c", "user.email=prova@example.invalid", "commit", "-qm", "base")
    subprocess.run([sys.executable, str(STRUMENTO), "--template", str(TEMPLATE), "--progetto", str(tmp_path), "--applica"],
                   capture_output=True)
    dati = json.loads((tmp_path / ".claude/settings.json").read_text(encoding="utf-8"))
    voluti = json.loads((TEMPLATE / ".claude/templates/plugin-progetto.json").read_text(encoding="utf-8"))
    for plugin in voluti["enabledPlugins"]:
        assert plugin in dati["enabledPlugins"]
    assert dati["enabledPlugins"]["ponytail@ponytail"] is False
    assert set(voluti["extraKnownMarketplaces"]) <= set(dati["extraKnownMarketplaces"])
    assert any("memoria-sessione" in json.dumps(g) for gruppi in dati["hooks"].values() for g in gruppi)
    rapporto = tmp_path / "seconda.json"
    subprocess.run([sys.executable, str(STRUMENTO), "--template", str(TEMPLATE), "--progetto", str(tmp_path),
                    "--json", str(rapporto)], capture_output=True)
    voci = json.loads(rapporto.read_text(encoding="utf-8"))
    voci = voci if isinstance(voci, list) else next(v for v in voci.values() if isinstance(v, list))
    assert not [v for v in voci if v["file"] == ".claude/settings.json"]


def test_blocco_codex_conserva_il_progetto_e_non_duplica_tabelle(tmp_path):
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex/config.toml").write_text(
        '[mcp_servers.prova]\ncommand = "x"\n\n[plugins."ponytail@ponytail"]\nenabled = false\n', encoding="utf-8")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "-c", "user.name=x", "-c", "user.email=prova@example.invalid", "commit", "-qm", "base")
    comando = [sys.executable, str(STRUMENTO), "--template", str(TEMPLATE), "--progetto", str(tmp_path), "--applica"]
    subprocess.run(comando, capture_output=True)
    prima = (tmp_path / ".codex/config.toml").read_text(encoding="utf-8")
    assert "[mcp_servers.prova]" in prima
    assert prima.count('[plugins."ponytail@ponytail"]') == 1
    assert '[plugins."code-simplifier@claude-plugins-official"]' in prima
    assert "[marketplaces.ponytail]" in prima
    import tomllib
    tomllib.loads(prima)
    subprocess.run(comando, capture_output=True)
    assert (tmp_path / ".codex/config.toml").read_text(encoding="utf-8") == prima
