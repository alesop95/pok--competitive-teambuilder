#!/usr/bin/env python3
"""Memoria di sessione: punti fermi e file di ripresa iniettati, conservati e recuperabili.

Nato il 2026-12-18 da un progetto istanziato. Una decisione del proprietario presa tre giorni prima
stava solo nella cronologia del file di ripresa, sotto la prima linea orizzontale, e dopo una
compattazione la sessione l'ha contraddetta. La misura del giorno stesso ha trovato tre buchi,
tutti silenziosi:

1. l'iniezione dopo una compattazione esisteva solo in 5 progetti su 49, perché dipendeva da hook di
   progetto che quasi nessun progetto aveva attivato, e in nessun account;
2. dove esisteva, la testa del file di ripresa si tagliava a seimila caratteri senza dire che cosa
   restava fuori, e le decisioni nella cronologia non entravano mai;
3. ogni riscrittura del file di ripresa cancellava la precedente: `_notes/` non è versionata, quindi
   le versioni di N-1 sessioni erano perdute.

Questo strumento si registra a livello di account, per Claude Code e per Codex, così che valga in
ogni progetto senza attivazioni per progetto. Comandi:

    memoria-sessione.py hook                 # da hook: legge l'evento su stdin (Claude o Codex)
    memoria-sessione.py salva [--radice R]   # fotografa ora i file tenuti nello storico
    memoria-sessione.py recupera-trascrizioni [--radice R]   # versioni passate dalle trascrizioni
    memoria-sessione.py fuori-testa [--radice R]             # decisioni non iniettate e non scritte altrove
    memoria-sessione.py drift [--radice R]                   # giorni con commit senza voce nel work-log
    memoria-sessione.py --autotest

Il tetto c'è e resta: il client accetta circa diecimila caratteri di contesto da un hook. Ma non
taglia più in silenzio: ciò che non entra si elenca per titolo, con l'ordine di leggere il file
intero prima di qualunque altra azione, e `fuori-testa` dice quali decisioni stanno solo lì.
"""
import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

NOTE = ("_notes/punti-fermi.md", "_notes/RESUME-PROMPT.md", "_notes/RESUME_PROMPT.md")
PUNTI_FERMI = "_notes/punti-fermi.md"
RIPRESE = ("_notes/RESUME-PROMPT.md", "_notes/RESUME_PROMPT.md")
STORICO = "_notes/.storico"
TETTO_CONTESTO = 9500          # Claude Code accetta fino a 10.000 caratteri da un hook
TETTO_PUNTI_FERMI = 4500       # oltre, i punti fermi stessi vanno sfoltiti: si avvisa
MARCA = "memoria-sessione"     # chi la porta nel proprio hook di progetto inietta già da sé


# ---------------------------------------------------------------- radice e lettura

def radice_da(percorso):
    p = Path(percorso or ".").resolve()
    for c in [p] + list(p.parents):
        if (c / ".git").exists():
            return c
    for c in [p] + list(p.parents):
        if (c / "_notes").is_dir():
            return c
    return None


def leggi(p):
    try:
        with io.open(p, encoding="utf-8-sig", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def ripresa(radice):
    for r in RIPRESE:
        p = radice / r
        if p.is_file():
            return p
    return None


def testa_e_coda(testo):
    m = re.search(r"(?m)^(---|\*\*\*|___)[ \t]*$", testo)
    if not m:
        return testo.strip(), ""
    return testo[:m.start()].strip(), testo[m.end():].strip()


def titoli(testo, massimo=25):
    t = [r.strip() for r in testo.splitlines() if re.match(r"^#{1,4} \S", r)]
    if len(t) > massimo:
        t = t[:massimo] + ["... e altri %d titoli" % (len(t) - massimo)]
    return t


# ---------------------------------------------------------------- storico

def salva(radice, origine="hook", quando=None, contenuto=None, nome_file=None):
    """Fotografa i file tenuti nello storico se il contenuto è nuovo. Ritorna i file scritti.

    Con `contenuto` e `nome_file` salva una versione recuperata altrove (per esempio da una
    trascrizione), datata `quando`. L'impronta è nel nome: la stessa versione non si salva due volte."""
    scritti = []
    coppie = []
    if contenuto is not None:
        coppie.append((nome_file, contenuto))
    else:
        for n in NOTE:
            t = leggi(radice / n)
            if t is not None:
                coppie.append((Path(n).name, t))
    for nome, testo in coppie:
        sha = hashlib.sha256(testo.encode("utf-8")).hexdigest()[:12]
        cartella = radice / STORICO / nome
        try:
            cartella.mkdir(parents=True, exist_ok=True)
        except OSError:
            continue
        if any(cartella.glob("*-%s*" % sha)):
            continue
        stamp = (quando or dt.datetime.now()).strftime("%Y%m%d-%H%M%S")
        dest = cartella / ("%s-%s-%s.md.gz" % (stamp, sha, re.sub(r"[^a-z0-9]", "", origine.lower())[:12]))
        try:
            with gzip.open(dest, "wt", encoding="utf-8") as f:
                f.write(testo)
            scritti.append(dest)
        except OSError:
            pass
    return scritti


def versioni(radice, nome):
    cartella = radice / STORICO / nome
    return sorted(cartella.glob("*.md.gz")) if cartella.is_dir() else []


# ---------------------------------------------------------------- iniezione

def impostazioni_progetto(radice):
    return "".join(leggi(radice / ".claude" / n) or "" for n in ("settings.json", "settings.local.json"))


def progetto_ha_aggancio(radice):
    """Vero se il progetto registra questo strumento nei propri hook: allora l'aggancio viaggia
    con il repository e vale per qualunque account e macchina, e quello di account tace."""
    return MARCA + ".py" in impostazioni_progetto(radice)


def progetto_inietta_da_se(radice):
    """Vero se il progetto ha un hook che già inietta testa e punti fermi con questa versione.

    Dal 2026-12-21 il caso ordinario è l'aggancio di progetto (`progetto_ha_aggancio`). Resta il
    caso precedente: i progetti che chiamano `verifica-ripresa.py --dopo-azzeramento` dal proprio
    hook stampano la testa, e se la loro copia porta la marca di questo strumento stampano anche
    i punti fermi; l'hook di account tace per non iniettare due volte lo stesso testo."""
    if progetto_ha_aggancio(radice):
        return True
    impostazioni = impostazioni_progetto(radice)
    if "verifica-ripresa" not in impostazioni and "apertura-sessione" not in impostazioni:
        return False
    for c in (radice / "tools/verifica-ripresa.py", radice / ".claude/templates/tools/verifica-ripresa.py"):
        if c.is_file() and MARCA in (leggi(c) or ""):
            return True
    return False


# L'aggancio di progetto, che l'allineamento fonde nel .claude/settings.json di ogni progetto.
# Vive nel repository e non nell'account: un altro abbonamento Claude, un'altra macchina o Codex
# (che lo riceve da codex-parita.py attraverso il ponte) lo trovano nel clone.
COMANDO_PROGETTO = ("if python3 -c '' >/dev/null 2>&1; then PY=python3; else PY=python; fi; "
                    "\"$PY\" \"$CLAUDE_PROJECT_DIR/.claude/templates/tools/memoria-sessione.py\" hook --livello progetto || true")
AGGANCI_PROGETTO = (("SessionStart", None, 20), ("PostToolUse", "Write|Edit|MultiEdit|NotebookEdit", 10), ("Stop", None, 10))


def fondi_agganci(testo):
    """Restituisce il settings.json del progetto con l'aggancio di questo strumento, o None se è
    già com'è. Idempotente: un gruppo che chiama già questo strumento si sostituisce, gli altri
    agganci del progetto restano come sono."""
    dati = json.loads(testo) if (testo or "").strip() else {}
    if not isinstance(dati, dict):
        raise ValueError("settings.json non è un oggetto JSON")
    prima = json.dumps(dati, sort_keys=True)
    hooks = dati.setdefault("hooks", {})
    for evento, matcher, timeout in AGGANCI_PROGETTO:
        gruppi = [g for g in hooks.get(evento, []) if not any(MARCA + ".py" in str(h.get("command", ""))
                                                              for h in (g.get("hooks") or []))]
        gruppo = {"hooks": [{"type": "command", "command": COMANDO_PROGETTO, "timeout": timeout}]}
        if matcher:
            gruppo = {"matcher": matcher, **gruppo}
        hooks[evento] = gruppi + [gruppo]
    if json.dumps(dati, sort_keys=True) == prima:
        return None
    return json.dumps(dati, indent=2, ensure_ascii=False) + "\n"


def plugin_mancanti(radice):
    """Plugin che il progetto dichiara attivi e che il client di questa sessione non ha installati.

    Dal 2026-12-22 i plugin del filone qualita' del codice sono del progetto: Claude Code li legge da
    .claude/settings.json, Codex da .codex/config.toml, e su un account nuovo vanno installati una
    volta. Sotto Codex (CODEX_PONTE) si guarda la cache dei plugin di CODEX_HOME, altrimenti il
    registro dei plugin di Claude Code nella cartella dell'account."""
    try:
        dati = json.loads((radice / ".claude/settings.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return [], ""
    voluti = [k for k, v in (dati.get("enabledPlugins") or {}).items() if v is True and "@" in k]
    if not voluti:
        return [], ""
    if os.environ.get("CODEX_PONTE"):
        casa = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        mancanti = [k for k in voluti if not (casa / "plugins/cache" / k.split("@", 1)[1] / k.split("@", 1)[0]).is_dir()]
        return mancanti, ("li installa `codex plugin marketplace upgrade`, lanciato una volta dalla cartella del "
                          "progetto con l'account di questa sessione (CODEX_HOME)")
    casa = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        installati = set((json.loads((casa / "plugins/installed_plugins.json").read_text(encoding="utf-8"))
                          .get("plugins") or {}).keys())
    except (OSError, ValueError):
        installati = set()
    return ([k for k in voluti if k not in installati],
            "in Claude Code si installano con `/plugin install <nome>` per ciascuno, oppure accettando la "
            "proposta che Claude Code fa all'apertura di un progetto fidato, poi `/reload-plugins`")


def contesto(radice, sorgente, budget=TETTO_CONTESTO):
    """Il testo da iniettare: punti fermi per intero, poi la testa del file di ripresa.

    Mai un taglio silenzioso: ciò che supera il tetto si elenca per titolo con l'ordine di leggere
    il file intero, e la cronologia sotto la linea si dichiara con la sua misura."""
    parti = []
    avvisi = []
    pf = leggi(radice / PUNTI_FERMI)
    if pf and pf.strip():
        pf = pf.strip()
        if len(pf) > TETTO_PUNTI_FERMI:
            avvisi.append("I punti fermi superano %d caratteri (%d): vanno sfoltiti, una riga per decisione "
                          "con il file di dettaglio." % (TETTO_PUNTI_FERMI, len(pf)))
        parti.append("=== Punti fermi del proprietario (%s) ===\n%s\n"
                     "ISTRUZIONE PER L'AGENTE: sono decisioni del proprietario. Prima di scrivere su uno di "
                     "questi temi rileggi la voce e il file che indica, e cerca il tema nella memoria del "
                     "progetto; non contraddirle senza una sua nuova decisione, e quando ne prende una "
                     "aggiorna la voce nello stesso giro." % (PUNTI_FERMI, pf))
    rp = ripresa(radice)
    if rp:
        testo = leggi(rp) or ""
        testa, coda = testa_e_coda(testo)
        rel = rp.relative_to(radice).as_posix()
        if sorgente in ("clear", "compact"):
            intro = ("=== Ripresa dopo %s ===\nISTRUZIONE PER L'AGENTE: la conversazione nasce da %s dentro "
                     "una sessione già aperta. Lo stato del lavoro è qui sotto, dalla testa di %s: riprendi "
                     "da lì senza chiedere all'utente di ripeterlo." %
                     ("un /clear" if sorgente == "clear" else "una compattazione",
                      "un /clear" if sorgente == "clear" else "una compattazione", rel))
        else:
            intro = ("=== Stato dal file di ripresa (%s) ===\nISTRUZIONE PER L'AGENTE: è lo stato scritto "
                     "dall'ultima sessione; prima di eseguirne il prossimo passo verificane l'attualità con "
                     "la skill riprendi." % rel)
        usato = sum(len(p) for p in parti) + len(intro) + 600
        spazio = max(1500, budget - usato)
        if len(testa) > spazio:
            dentro = testa[:spazio].rsplit("\n", 1)[0]
            fuori = testa[len(dentro):]
            elenco = titoli(fuori, 12)
            avvisi.append("La testa di %s è di %d caratteri e ne entrano %d: ne restano fuori %d.%s "
                          "ISTRUZIONE PER L'AGENTE: prima di qualunque altra azione leggi %s per intero con lo "
                          "strumento di lettura." % (rel, len(testa), len(dentro), len(fuori),
                                                     (" Sezioni fuori: " + "; ".join(elenco) + ".") if elenco else "",
                                                     rel))
            testa = dentro
        if coda:
            avvisi.append("Sotto la prima linea di %s ci sono %d caratteri di cronologia che non si iniettano. "
                          "Le decisioni che stanno solo lì si elencano con `python .claude/templates/tools/"
                          "memoria-sessione.py fuori-testa`: vanno portate nei punti fermi o nella memoria." %
                          (rel, len(coda)))
        parti.append(intro + "\n\n" + testa)
    if sorgente not in ("clear", "compact"):
        try:
            giorni = drift(radice)
        except Exception:  # noqa: BLE001 - un avviso in meno non ferma l'apertura
            giorni = None
        if giorni:
            avvisi.append("%d giorni con commit e senza voce nel work-log (ultimi: %s): il lavoro di quei giorni "
                          "esiste solo nei commit e si ricostruisce con `git show`; elenco completo con "
                          "`python .claude/templates/tools/memoria-sessione.py drift`." %
                          (len(giorni), ", ".join(giorni[-5:])))
    if sorgente not in ("clear", "compact"):
        try:
            mancanti, come = plugin_mancanti(radice)
        except Exception:  # noqa: BLE001 - un avviso in meno non ferma l'apertura
            mancanti, come = [], ""
        if mancanti:
            avvisi.append("Il progetto dichiara plugin che questo account non ha installati: %s. %s. "
                          "ISTRUZIONE PER L'AGENTE: dillo all'utente nella prima risposta, con il comando; "
                          "la regola revisione-del-codice.md ne prescrive l'uso." % (", ".join(mancanti), come))
    if (sorgente not in ("clear", "compact") and not pf and not rp
            and (radice / ".claude/memory/progress.md").is_file()):
        avvisi.append("In _notes/ di questa macchina non ci sono né punti fermi né file di ripresa. Se il "
                      "progetto è stato lavorato su un'altra macchina o è un clone nuovo, il livello privato "
                      "(_notes/) non viaggia con git: trasferiscilo prima di lavorare, come descrive "
                      ".claude/skills/riprendi/CONSEGNE.md. Le decisioni versionate stanno in "
                      ".claude/memory/decisions.md e progress.md: leggile prima di affermare qualcosa.")
    if not parti and not avvisi:
        return ""
    if avvisi:
        parti.append("=== Avvisi della memoria di sessione ===\n" + "\n".join("- " + a for a in avvisi))
    testo = "\n\n".join(parti)
    # il tetto vale per tutto ciò che si inietta, avvisi compresi: se si sfora si accorcia la testa
    if len(testo) > TETTO_CONTESTO and budget > 3000:
        return contesto(radice, sorgente, budget - (len(testo) - TETTO_CONTESTO) - 100)
    return testo


def hook(livello="account"):
    try:
        dati = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", "replace") or "{}")
    except (ValueError, OSError):
        dati = {}
    if not isinstance(dati, dict):
        dati = {}
    evento = str(dati.get("hook_event_name") or dati.get("hookEventName") or "")
    radice = radice_da(dati.get("cwd") or os.getcwd())
    if radice is None:
        return 0
    # L'aggancio di account è la rete di sicurezza per i progetti non ancora allineati: dove il
    # progetto porta il proprio, quello fa tutto e questo non ripete né lo storico né l'iniezione.
    if livello == "account" and progetto_ha_aggancio(radice):
        return 0
    try:
        salva(radice, origine=evento or "hook")
    except Exception as e:  # noqa: BLE001 - lo storico non deve mai fermare una sessione
        print("memoria-sessione: storico non scritto: %s" % e, file=sys.stderr)
    if evento != "SessionStart" or (livello == "account" and progetto_inietta_da_se(radice)):
        return 0
    testo = contesto(radice, str(dati.get("source") or ""))
    if testo:
        # JSON in solo ASCII: su Windows l'uscita di un hook passa dalla codifica della console
        # (cp1252) e un carattere come la freccia faceva cadere l'hook senza iniettare niente.
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                            "additionalContext": testo}}, ensure_ascii=True))
    return 0


# ---------------------------------------------------------------- recupero dalle trascrizioni

def radici_trascrizioni():
    casa = Path(os.environ.get("USERPROFILE") or os.path.expanduser("~"))
    out = []
    for c in sorted(casa.glob(".claude*")):
        if (c / "projects").is_dir():
            out.append(("claude", c / "projects"))
    for c in sorted(casa.glob(".codex*")):
        if (c / "sessions").is_dir():
            out.append(("codex", c / "sessions"))
    return out


def _norm(p):
    return str(p).replace("\\", "/").lower()


def recupera_trascrizioni(radice, altre=()):
    """Ricostruisce dalle trascrizioni le versioni passate dei file tenuti nello storico.

    Claude Code: ogni Write porta il contenuto intero; gli Edit successivi nella stessa trascrizione
    si riapplicano sulla versione ricostruita quando il testo da sostituire si trova una volta sola.
    Codex: si recuperano i file aggiunti per intero da apply_patch; gli aggiornamenti parziali di
    Codex non si riapplicano, e lo si dichiara nel riepilogo."""
    radici = [radice] + [x for x in altre if x != radice]
    bersagli = {_norm(r / n): (r, Path(n).name) for r in radici for n in NOTE}
    trovate, scartati = 0, 0
    modifiche_viste = {}
    for tipo, base in radici_trascrizioni():
        for f in base.rglob("*.jsonl"):
            try:
                righe = f.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            stato = {}
            for riga in righe:
                if "RESUME" not in riga and "punti-fermi" not in riga:
                    continue
                try:
                    d = json.loads(riga)
                except ValueError:
                    continue
                quando = None
                ts = d.get("timestamp")
                if isinstance(ts, str):
                    try:
                        quando = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
                    except ValueError:
                        quando = None
                for dove, nome, testo in _risultati(d, bersagli):
                    if salva(dove, "trascrizione", quando, testo, nome):
                        trovate += 1
                for uso in _usi(d, tipo):
                    nome_t, ingresso = uso
                    fp = ingresso.get("file_path") or ingresso.get("path") or ""
                    rn = bersagli.get(_norm(fp))
                    dove, nome = rn if rn else (None, None)
                    if tipo == "codex" and nome_t == "apply_patch":
                        for (dove2, nome2), testo in _patch_aggiunte(ingresso, bersagli):
                            if salva(dove2, "codex", quando, testo, nome2):
                                trovate += 1
                        continue
                    if not nome:
                        continue
                    chiave = (str(dove), nome)
                    if nome_t in ("Edit", "MultiEdit") and quando:
                        for m in ingresso.get("edits") or [ingresso]:
                            if m.get("old_string") is not None and m.get("new_string"):
                                modifiche_viste.setdefault((dove, nome), []).append(
                                    (quando, m["old_string"], m["new_string"]))
                    if nome_t == "Write" and isinstance(ingresso.get("content"), str):
                        stato[chiave] = ingresso["content"]
                    elif nome_t in ("Edit", "MultiEdit") and chiave in stato:
                        modifiche = ingresso.get("edits") or [ingresso]
                        testo = stato[chiave]
                        for m in modifiche:
                            vecchio, nuovo = m.get("old_string", ""), m.get("new_string", "")
                            if vecchio and testo.count(vecchio) == 1:
                                testo = testo.replace(vecchio, nuovo)
                            elif vecchio and m.get("replace_all") and vecchio in testo:
                                testo = testo.replace(vecchio, nuovo)
                            else:
                                testo = None
                                break
                        if testo is None:
                            stato.pop(chiave, None)
                            scartati += 1
                            continue
                        stato[chiave] = testo
                    else:
                        continue
                    if salva(dove, "trascrizione", quando, stato[chiave], nome):
                        trovate += 1
    # A ritroso: dalla versione attuale si disfano le modifiche registrate, dalla più recente, finché
    # il testo nuovo di ciascuna si trova una volta sola. Una catena si ferma dove una scrittura da
    # script, che la trascrizione non registra, ha cambiato il file in mezzo.
    for (dove, nome), elenco in modifiche_viste.items():
        cur = leggi(dove / "_notes" / nome)
        if cur is None:
            continue
        for quando, vecchio, nuovo in sorted(set(elenco), key=lambda x: x[0], reverse=True):
            if cur.count(nuovo) != 1:
                scartati += 1
                break
            cur = cur.replace(nuovo, vecchio)
            if salva(dove, "aritroso", quando - dt.timedelta(seconds=1), cur, nome):
                trovate += 1
    return trovate, scartati


def _risultati(d, bersagli):
    """Il contenuto intero che Claude Code registra nei risultati: Read completo, Edit e Write.

    Un Read dall'inizio alla fine porta il file com'era; un Edit porta `originalFile`, cioè il file
    prima della modifica, e la modifica applicata dà quello dopo. È la fonte che rende recuperabili
    anche le versioni scritte da script, perché la sessione successiva le ha lette."""
    r = d.get("toolUseResult")
    if not isinstance(r, dict):
        return
    f = r.get("file") if isinstance(r.get("file"), dict) else None
    if f and isinstance(f.get("content"), str):
        rn = bersagli.get(_norm(f.get("filePath", "")))
        if rn and (f.get("startLine") in (None, 1)) and f.get("numLines") == f.get("totalLines"):
            yield rn[0], rn[1], f["content"]
    rn = bersagli.get(_norm(r.get("filePath", "")))
    if not rn:
        return
    orig = r.get("originalFile")
    if isinstance(orig, str) and orig:
        yield rn[0], rn[1], orig
        vecchio, nuovo = r.get("oldString"), r.get("newString")
        if isinstance(vecchio, str) and isinstance(nuovo, str) and vecchio:
            if r.get("replaceAll") and vecchio in orig:
                yield rn[0], rn[1], orig.replace(vecchio, nuovo)
            elif orig.count(vecchio) == 1:
                yield rn[0], rn[1], orig.replace(vecchio, nuovo)
    if r.get("type") in ("create", "update") and isinstance(r.get("content"), str):
        yield rn[0], rn[1], r["content"]


def _usi(d, tipo):
    msg = d.get("message") if isinstance(d.get("message"), dict) else {}
    for c in msg.get("content") or []:
        if isinstance(c, dict) and c.get("type") == "tool_use" and isinstance(c.get("input"), dict):
            yield c.get("name", ""), c["input"]
    pl = d.get("payload") if isinstance(d.get("payload"), dict) else {}
    if pl.get("type") in ("function_call", "custom_tool_call"):
        argomenti = pl.get("arguments") or pl.get("input") or ""
        if isinstance(argomenti, str):
            try:
                argomenti = json.loads(argomenti)
            except ValueError:
                argomenti = {"input": argomenti}
        if isinstance(argomenti, dict):
            yield pl.get("name", ""), argomenti


def _patch_aggiunte(ingresso, bersagli):
    testo = ingresso.get("input") or ingresso.get("patch") or ""
    if not isinstance(testo, str):
        return
    for m in re.finditer(r"\*\*\* Add File: (.+?)\n((?:\+.*\n?)*)", testo):
        rn = bersagli.get(_norm(m.group(1).strip()))
        if rn:
            yield rn, "".join(r[1:] + "\n" for r in m.group(2).splitlines())


# ---------------------------------------------------------------- decisioni fuori testa

MARCATORI = re.compile(
    r"(?i)\b(decis[oaie]|decisione|ha scelto|scelt[oa] del proprietario|punto fermo|da non riaprire|"
    r"il proprietario (vuole|chiede|preferisce|ha|non)|l'utente (vuole|chiede|preferisce|ha deciso)|"
    r"vincol[oi]|mai pi[uù]|d'ora in (poi|avanti)|non si (fa|usa|scrive|tocca)|resta escluso|"
    r"approvat[oa]|confermat[oa] dal|su richiesta del proprietario|regola)\b")
VUOTE = set("della delle dello degli nella nelle sono come anche dopo prima perché quando questo questa "
            "quello quella sulla sulle tutto tutti tutte ancora senza fra tra hanno essere stato stata "
            "viene vanno ogni dove cosa cosi".split())


def _parole(t):
    return {w for w in re.findall(r"[a-zà-ù0-9]{5,}", t.lower()) if w not in VUOTE}


def _frasi(testo):
    for blocco in re.split(r"\n\s*\n", testo):
        for f in re.split(r"(?<=[.;])\s+(?=[A-ZÀ-Ù«(])", " ".join(blocco.split())):
            if 40 <= len(f) <= 700:
                yield f


def corpus_progetto(radice):
    """I paragrafi della documentazione del progetto, cioè il posto dove una decisione deve stare."""
    file = [radice / PUNTI_FERMI, radice / "CLAUDE.md", radice / "AGENTS.md"]
    for sotto in (".claude/memory", ".claude/context", ".claude/rules"):
        d = radice / sotto
        if d.is_dir():
            file += sorted(d.glob("*.md"))
    paragrafi = []
    for f in file:
        t = leggi(f)
        if t:
            paragrafi += [p for p in re.split(r"\n\s*\n", t) if p.strip()]
    indice = {}
    for i, p in enumerate(paragrafi):
        for w in _parole(p):
            indice.setdefault(w, set()).add(i)
    return paragrafi, indice


def coperta(frase, indice, soglia=0.6):
    parole = _parole(frase)
    if len(parole) < 4:
        return True
    conta = {}
    for w in parole:
        for i in indice.get(w, ()):
            conta[i] = conta.get(i, 0) + 1
    return bool(conta) and max(conta.values()) / len(parole) >= soglia


def fuori_testa(radice, scrivi=True):
    """Le frasi con forma di decisione che non si iniettano e non stanno nella documentazione."""
    _, indice = corpus_progetto(radice)
    sorgenti = []
    rp = ripresa(radice)
    if rp:
        testa, coda = testa_e_coda(leggi(rp) or "")
        spazio = TETTO_CONTESTO - len(leggi(radice / PUNTI_FERMI) or "") - 1200
        if len(testa) > spazio:
            sorgenti.append(("testa oltre il tetto di " + rp.name, testa[max(spazio, 0):]))
        if coda:
            sorgenti.append(("cronologia di " + rp.name, coda))
    viste = set()
    for nome in ("RESUME-PROMPT.md", "RESUME_PROMPT.md"):
        for v in versioni(radice, nome):
            try:
                with gzip.open(v, "rt", encoding="utf-8") as f:
                    sorgenti.append(("versione " + v.name[:15], f.read()))
            except OSError:
                pass
    candidate = []
    for origine, testo in sorgenti:
        for f in _frasi(testo):
            if f in viste or not MARCATORI.search(f):
                continue
            viste.add(f)
            if not coperta(f, indice):
                candidate.append((origine, f))
    if scrivi and candidate:
        out = radice / "_notes" / "recupero-ripresa" / (dt.date.today().isoformat() + ".md")
        out.parent.mkdir(parents=True, exist_ok=True)
        righe = ["# Decisioni candidate fuori dalla documentazione, %s" % dt.date.today().isoformat(), "",
                 "Generato da `memoria-sessione.py fuori-testa`. Ogni riga è una frase con forma di decisione "
                 "che sta nel file di ripresa o nelle sue versioni, non si inietta all'apertura e non si "
                 "ritrova nella memoria del progetto né nei punti fermi. Va letta: se è una decisione ancora "
                 "valida si porta nei punti fermi o nel registro delle decisioni; se è superata si ignora.", ""]
        for origine, f in candidate:
            righe.append("- (%s) %s" % (origine, f))
        out.write_text("\n".join(righe) + "\n", encoding="utf-8", newline="\n")
        return candidate, out
    return candidate, None


# ---------------------------------------------------------------- drift registro-git

MANUTENZIONE = re.compile(r"(?i)^(allineament|allineato al template|strumenti di progetto aggiornati|"
                          r"passata (di allineamento|allinea)|merge (branch|pull request)|propagazione|"
                          r"aggiornato \.claude e tools|ancore delle schede|ripristinat\w* .*sanatura)")


SISTEMA = (".claude/templates/", ".claude/rules/", ".claude/skills/", ".claude/norme/", ".claude/agents/",
           ".claude/commands/", ".claude/hooks/", ".claude/PROJECT-SYSTEM.md", ".claude/settings.json",
           ".claude/ultimo-allineamento.md", ".claude/fonti-a-monte.json", ".claude/memory/lezioni-template.md",
           ".agents/", ".codex/", "AGENTS.md", ".githooks/")


def drift(radice):
    """Giorni con commit di lavoro e senza voce nel work-log: quel lavoro esiste solo nei commit.

    Tre esclusioni, ciascuna nata da un campione della prima misura del 2026-12-18, che segnalava 708
    giorni in 45 progetti: i commit di sola manutenzione del template, che non chiedono una voce; i
    commit che toccano soltanto gli strumenti di sistema, compresa la storia del template ereditata da
    un progetto nato come sua copia; e i giorni anteriori alla prima voce del work-log, quando il
    registro non esisteva. Senza work-log lo strumento non misura e lo dice (ritorna None)."""
    f = radice / ".claude/memory/progress.md"
    reg = leggi(f)
    if reg is None:
        return None
    giorni_reg = set()
    for titolo in re.findall(r"(?m)^#{2,3} .*$", reg):
        for a, m, g in re.findall(r"\b(\d{4})-(\d{2})-(\d{2})\b", titolo):
            giorni_reg.add("%s-%s-%s" % (a, m, g))
        for g, m, a in re.findall(r"\b(\d{2})/(\d{2})/(\d{4})\b", titolo):
            giorni_reg.add("%s-%s-%s" % (a, m, g))
    if not giorni_reg:
        return None
    inizio = min(giorni_reg)
    try:
        out = subprocess.run(["git", "-C", str(radice), "log", "--name-only", "--format=\x01%ad\t%s", "--date=short"],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    oggi = dt.date.today().isoformat()
    # le copie degli strumenti del template in tools/ sono sistema anche loro
    copie = {x.name for x in (radice / ".claude/templates").rglob("*") if x.is_file() and x.parent.name == "tools"} \
        if (radice / ".claude/templates").is_dir() else set()
    def sistema(x):
        return (x.startswith(SISTEMA) or x == ".claude/allineamento-template.json"
                or (x.startswith("tools/") and x.count("/") == 1 and x[6:] in copie))
    giorni_git = set()
    for blocco in out.split("\x01")[1:]:
        righe = blocco.strip("\n").split("\n")
        giorno, _, oggetto = righe[0].partition("\t")
        file = [r.strip() for r in righe[1:] if r.strip()]
        if giorno < inizio or MANUTENZIONE.search(oggetto):
            continue
        if file and all(sistema(x) for x in file):
            continue
        giorni_git.add(giorno)
    chiusi = set((leggi_json(radice / RICONCILIATI).get("giorni") or {}).keys())
    return sorted(g for g in giorni_git if g not in giorni_reg and g not in chiusi and g != oggi)


RICONCILIATI = ".claude/memory/drift-riconciliato.json"


def leggi_json(p):
    try:
        d = json.loads(leggi(p) or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def segna(radice, giorno, nota):
    """Chiude un giorno controllato a mano: la nota dice che cosa si è guardato. File versionato."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", giorno or "") or not (nota or "").strip():
        raise ValueError("serve un giorno AAAA-MM-GG e una nota non vuota")
    f = radice / RICONCILIATI
    d = leggi_json(f)
    d.setdefault("_leggimi", "Giorni con commit e senza voce nel work-log, controllati a mano: data e che cosa si e' "
                             "guardato. Li legge memoria-sessione.py drift, che non li segnala piu'.")
    d.setdefault("giorni", {})[giorno] = nota.strip()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------- autotest

def autotest():
    import tempfile
    esiti = []

    def caso(nome, ok):
        esiti.append(ok)
        print(("ok   " if ok else "FAIL ") + nome)

    with tempfile.TemporaryDirectory() as t:
        r = Path(t)
        (r / ".git").mkdir()
        (r / "_notes").mkdir()
        (r / ".claude/memory").mkdir(parents=True)
        (r / PUNTI_FERMI).write_text("# Punti fermi\n\n- Ruolo: Head of IT, deciso il 2026-12-15.\n", encoding="utf-8")
        testa = "# Stato\n\n" + "\n\n".join("## Sezione %d\n%s" % (i, "parola " * 300) for i in range(8))
        coda = ("Il proprietario ha deciso che la reperibilità notturna resta esclusa dal contratto attuale "
                "fino alla nomina formale del referente tecnico aziendale.")
        (r / "_notes/RESUME-PROMPT.md").write_text(testa + "\n\n---\n\n" + coda, encoding="utf-8")
        c = contesto(r, "compact")
        caso("i punti fermi entrano per intero", "Head of IT, deciso il 2026-12-15" in c)
        caso("il contesto resta sotto il tetto del client", len(c) <= 10000)
        caso("la testa oltre il tetto non si taglia in silenzio: avviso con le sezioni fuori",
             "ne restano fuori" in c and "Sezione 7" in c and "per intero" in c)
        caso("la cronologia sotto la linea si dichiara con la misura", "caratteri di cronologia" in c)
        caso("all'avvio ordinario rimanda alla verifica", "riprendi" in contesto(r, "startup"))
        s1 = salva(r)
        s2 = salva(r)
        caso("lo storico salva ogni file una volta", len(s1) == 2 and s2 == [])
        (r / "_notes/RESUME-PROMPT.md").write_text("# Stato nuovo\n", encoding="utf-8")
        caso("una versione nuova si aggiunge, la vecchia resta", len(salva(r)) == 1 and
             len(versioni(r, "RESUME-PROMPT.md")) == 2)
        cand, out = fuori_testa(r)
        caso("una decisione solo nella cronologia viene segnalata",
             any("reperibilità notturna" in f for _, f in cand) and out is not None and out.is_file())
        (r / ".claude/memory/decisions.md").write_text(
            "## ADR-1\n\nIl proprietario ha deciso che la reperibilità notturna resta esclusa dal contratto "
            "attuale fino alla nomina formale del referente tecnico.\n", encoding="utf-8")
        cand, _ = fuori_testa(r, scrivi=False)
        caso("la stessa decisione scritta nella memoria non si segnala più",
             not any("reperibilità notturna" in f for _, f in cand))
        # ricostruzione da una trascrizione finta
        casa = r / "casa"
        proj = casa / ".claude-account9" / "projects" / "x"
        proj.mkdir(parents=True)
        fp = str(r / "_notes/RESUME-PROMPT.md")
        righe = [
            {"timestamp": "2026-12-10T10:00:00Z", "message": {"content": [
                {"type": "tool_use", "name": "Write", "input": {"file_path": fp, "content": "# RESUME v1\nA\n"}}]}},
            {"timestamp": "2026-12-11T10:00:00Z", "message": {"content": [
                {"type": "tool_use", "name": "Edit", "input": {"file_path": fp, "old_string": "A", "new_string": "B"}}]}},
        ]
        (proj / "s.jsonl").write_text("\n".join(json.dumps(x) for x in righe), encoding="utf-8")
        vecchio = os.environ.get("USERPROFILE")
        os.environ["USERPROFILE"] = str(casa)
        try:
            n, _ = recupera_trascrizioni(r)
            n2, _ = recupera_trascrizioni(r)
        finally:
            if vecchio is None:
                os.environ.pop("USERPROFILE", None)
            else:
                os.environ["USERPROFILE"] = vecchio
        contenuti = []
        for v in versioni(r, "RESUME-PROMPT.md"):
            with gzip.open(v, "rt", encoding="utf-8") as f:
                contenuti.append(f.read())
        caso("dalle trascrizioni si recuperano Write ed Edit riapplicato",
             n == 2 and "# RESUME v1\nA\n" in contenuti and "# RESUME v1\nB\n" in contenuti)
        caso("il recupero è idempotente", n2 == 0)
        # hook: un progetto che inietta da sé non riceve il testo due volte
        (r / ".claude/settings.json").write_text('{"x": "verifica-ripresa"}', encoding="utf-8")
        (r / "tools").mkdir()
        (r / "tools/verifica-ripresa.py").write_text("# " + MARCA, encoding="utf-8")
        caso("un progetto che inietta già da sé non riceve il testo due volte", progetto_inietta_da_se(r))
        # come lo lancia il client: processo separato, stdin JSON, uscita da leggere come JSON
        (r / ".claude/settings.json").unlink()
        (r / "_notes/RESUME-PROMPT.md").write_text("# Stato → con caratteri fuori da cp1252: ☐ ✓\n", encoding="utf-8")
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
        p = subprocess.run([sys.executable, __file__, "hook"], capture_output=True, env=env,
                           input=json.dumps({"hook_event_name": "SessionStart", "source": "compact",
                                             "cwd": str(r)}).encode("utf-8"))
        try:
            ctx = json.loads(p.stdout.decode("ascii"))["hookSpecificOutput"]["additionalContext"]
        except (ValueError, KeyError, UnicodeDecodeError):
            ctx = ""
        caso("lanciato come processo, l'hook esce zero e inietta anche caratteri fuori da cp1252",
             p.returncode == 0 and "Stato → con" in ctx and "Head of IT" in ctx)
        p = subprocess.run([sys.executable, __file__, "hook"], capture_output=True, env=env,
                           input=json.dumps({"hook_event_name": "Stop", "cwd": str(r)}).encode("utf-8"))
        caso("a fine turno l'hook tace e salva la versione nuova",
             p.returncode == 0 and not p.stdout.strip() and len(versioni(r, "RESUME-PROMPT.md")) >= 3)
        # aggancio di progetto: viaggia con il repository, vale per ogni account e macchina
        proprio = {"hooks": {"SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "echo mio"}]}]},
                   "permissions": {"deny": ["Bash(rm -rf:*)"]}}
        f1 = fondi_agganci(json.dumps(proprio))
        d1 = json.loads(f1)
        caso("la fusione aggiunge l'aggancio su apertura, modifica e fine turno e conserva gli agganci propri",
             all(any(MARCA + ".py" in h["command"] for g_ in d1["hooks"][e] for h in g_["hooks"])
                 for e in ("SessionStart", "PostToolUse", "Stop"))
             and "echo mio" in f1 and d1["permissions"] == proprio["permissions"])
        caso("la fusione è idempotente: la seconda volta non cambia niente", fondi_agganci(f1) is None)
        (r / ".claude/settings.json").write_text(f1, encoding="utf-8")
        caso("con l'aggancio nel progetto, quello di account tace del tutto", progetto_ha_aggancio(r))
        n_prima = len(versioni(r, "RESUME-PROMPT.md"))
        (r / "_notes/RESUME-PROMPT.md").write_text("# Stato ancora nuovo\n", encoding="utf-8")
        ingresso = json.dumps({"hook_event_name": "SessionStart", "source": "startup", "cwd": str(r)}).encode("utf-8")
        pa = subprocess.run([sys.executable, __file__, "hook"], capture_output=True, env=env, input=ingresso)
        caso("l'aggancio di account non inietta né salva dove il progetto ha il proprio",
             pa.returncode == 0 and not pa.stdout.strip() and len(versioni(r, "RESUME-PROMPT.md")) == n_prima)
        pp = subprocess.run([sys.executable, __file__, "hook", "--livello", "progetto"], capture_output=True, env=env, input=ingresso)
        caso("l'aggancio di progetto inietta punti fermi e stato e salva la versione",
             pp.returncode == 0 and b"Head of IT" in pp.stdout and len(versioni(r, "RESUME-PROMPT.md")) == n_prima + 1)
    with tempfile.TemporaryDirectory() as t:
        r = Path(t)
        (r / ".git").mkdir()
        (r / ".claude/memory").mkdir(parents=True)
        (r / ".claude/memory/progress.md").write_text("# Work-log\n", encoding="utf-8")
        caso("un clone senza livello privato lo dichiara invece di partire come se non ci fosse niente",
             "non viaggia con git" in contesto(r, "startup"))
    with tempfile.TemporaryDirectory() as t:
        r = Path(t)
        def g(*a):
            return subprocess.run(["git", "-C", str(r)] + list(a), capture_output=True, text=True)
        g("init", "-q")
        (r / ".claude/memory").mkdir(parents=True)
        (r / ".claude/memory/progress.md").write_text("# Work-log\n\n## 2026-01-02 - voce\n", encoding="utf-8")
        for giorno, msg in (("2026-01-02", "lavoro con voce"), ("2026-01-03", "lavoro senza voce"),
                            ("2026-01-04", "Allineamento dal template al commit abc1234")):
            (r / "f.txt").write_text(msg, encoding="utf-8")
            g("add", "-A")
            subprocess.run(["git", "-C", str(r), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", msg],
                           env=dict(os.environ, GIT_AUTHOR_DATE=giorno + "T10:00:00", GIT_COMMITTER_DATE=giorno + "T10:00:00"),
                           capture_output=True)
        caso("drift: un giorno di lavoro senza voce si segnala, l'allineamento dal template no",
             drift(r) == ["2026-01-03"])
        segna(r, "2026-01-03", "solo una prova, controllato")
        caso("drift: un giorno chiuso con nota non si segnala più", drift(r) == [])
    print("%d/%d" % (sum(esiti), len(esiti)))
    return 0 if all(esiti) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("comando", nargs="?", choices=("hook", "salva", "recupera-trascrizioni", "fuori-testa", "drift"))
    ap.add_argument("--radice", default=".")
    ap.add_argument("--livello", choices=("account", "progetto"), default="account",
                    help="con hook: progetto quando lo chiama il .claude/settings.json del progetto")
    ap.add_argument("--segna", metavar="AAAA-MM-GG", help="con drift: chiude un giorno controllato a mano")
    ap.add_argument("--nota", default="", help="con --segna: che cosa si e' guardato")
    ap.add_argument("--progetti-in", default="", help="con recupera-trascrizioni: cartelle separate da virgola i cui progetti si recuperano in una passata sola")
    ap.add_argument("--autotest", action="store_true")
    a = ap.parse_args(argv)
    if a.autotest:
        return autotest()
    if a.comando == "hook":
        return hook(a.livello)
    radice = radice_da(a.radice)
    if radice is None:
        print("memoria-sessione: nessun progetto in %s" % a.radice)
        return 2
    if a.comando == "salva":
        print("versioni nuove nello storico: %d" % len(salva(radice, "manuale")))
    elif a.comando == "recupera-trascrizioni":
        altre = []
        for base in filter(None, a.progetti_in.split(",")):
            b = Path(base)
            if b.is_dir():
                altre += [c for c in sorted(b.iterdir()) if (c / "_notes").is_dir()]
        n, s = recupera_trascrizioni(radice, altre)
        print("versioni recuperate dalle trascrizioni: %d; catene di Edit non riapplicabili: %d" % (n, s))
    elif a.comando == "fuori-testa":
        cand, out = fuori_testa(radice)
        print("decisioni candidate non iniettate e non scritte nella documentazione: %d%s" %
              (len(cand), (" -> " + str(out)) if out else ""))
        return 1 if cand else 0
    elif a.comando == "drift":
        if a.segna:
            segna(radice, a.segna, a.nota)
            print("chiuso %s in %s" % (a.segna, RICONCILIATI))
        g = drift(radice)
        if g is None:
            print("drift: non misurabile (manca il work-log .claude/memory/progress.md con voci datate, o la storia git)")
            return 2
        print("giorni con commit e senza voce nel work-log: %d%s" % (len(g), (": " + ", ".join(g[-30:])) if g else ""))
        return 1 if g else 0
    else:
        ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
