# Revisione del codice prima di chiudere

> Regola modulare, da caricare sempre, per Claude Code e per Codex. Nasce da una decisione del proprietario del 2026-12-22: il filone qualità del codice del catalogo non veniva usato dagli agenti, perché nessun progetto lo dichiarava e nessuna regola lo prescriveva.

## Gli strumenti sono del progetto

Il progetto dichiara nel proprio `.claude/settings.json` i plugin del filone qualità del codice, elencati in `.claude/templates/plugin-progetto.json`: `ponytail`, che porta la disciplina del minimo che funziona, `andrej-karpathy-skills`, contro le assunzioni silenziose e le modifiche fuori tema, `code-simplifier`, che semplifica senza cambiare comportamento, e `superpowers`. L'allineamento li fonde da sé e non spegne un plugin che il progetto ha messo a false. Chi apre il progetto su un'altra macchina o con un altro account se li vede proporre e li installa; un agente che trova un plugin dichiarato e non attivo lo dice nella prima risposta invece di proseguire senza.

## Prima di proporre chiudi

Una milestone che tocca codice, cioè file diversi da prosa, memoria e dati, si fa revisionare prima di proporre `chiudi`: in Claude Code con `/code-review` sul diff, e con `/simplify` o con l'agente di `code-simplifier` quando il diff è ampio; in Codex con `/review`. I rilievi confermati si correggono nello stesso giro, quelli rimandati diventano pendenze, e la proposta di `chiudi` li riporta in una riga. Poi si registra la revisione:

```
python .claude/templates/tools/revisione-registro.py registra --esito "rilievi e che cosa se ne è fatto"
```

Il passo `revisione` del pre-commit confronta i file di codice in stage con quel registro e avvisa per quelli che nessuna revisione ha visto o che sono cambiati dopo. Avvisa e non blocca, perché la revisione la giudica una persona; un avviso ignorato si dichiara nella proposta, non si tace.

## Il codice scritto prima

Il codice entrato nei progetti prima di questa regola si revisiona a lotti, per area, attraverso la consegna di revisione retroattiva depositata nel registro di ogni progetto: un lotto per giro, con `/code-review` e `code-simplifier` sulla sola area, rilievi in pendenza e voce di work-log. Non si apre una revisione dell'intero repository in una volta, che costa molto e produce rilievi che nessuno legge.

## Una sessione già aperta

Un agente che riceve questa regola a sessione aperta, per messaggio nella cassetta o dopo una compattazione, la applica dalla milestone successiva, e in Claude Code ricarica i plugin con `/reload-plugins` o chiede di riaprire la sessione.
