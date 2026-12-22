# Compatibilità dei report durante l’allineamento

Il generatore e l’estrattore del pacchetto costituiscono il percorso documentale esistente. La disponibilità di un trascrittore comune, di un motore locale o di un adattatore GPU non comporta la sostituzione di questi strumenti né un cambiamento del formato dei report.

## Prima di intervenire

Riconoscere se il progetto usa gli strumenti canonici sotto `.claude/templates/analisi-codice/tools/` oppure copie personalizzate in `tools/`. Queste ultime hanno la precedenza prevista da `ricerca.py`: conservarle e confrontarle, senza sovrascriverle con una copia generica durante un intervento su fonti audio o modelli. Un eventuale sottoprogetto mantiene la propria radice di esecuzione.

Separare contenuto della ricerca, presentazione derivata ed export consegnato. Il Markdown della ricerca rimane la fonte; un adattamento al formato del generatore si produce in un derivato privato. Verificare che un export esistente non contenga revisioni umane prima di rigenerarlo: preservarlo o usare una nuova destinazione quando non si può dimostrare che sia sacrificabile.

## Verifica pertinente alla modifica

Quando il lavoro può influire sulla pipeline dei report, registrare le impronte degli strumenti interessati e di un export esistente. Eseguire `documento-genera.py --autotest`, `documento-estrai.py --autotest` e `documento-genera.py <contenuto> --giro` con gli strumenti effettivamente usati dal progetto. I comandi vanno eseguiti per percorso dalla radice pertinente; il giro controlla il contenuto senza rigenerare l’export.

Gli autotest usano contenuti sintetici. Il contenuto reale e i log di errore rimangono nel livello privato del progetto; alla sessione remota, quando il corpus deve restare locale, si restituiscono esiti e riferimenti invece dei testi. Se la modifica non deve toccare strumenti o report, verificare che le loro impronte siano rimaste identiche.

Un giro testuale riuscito prova la conservazione del contenuto supportato, non la leggibilità del disegno. Quando si modifica la resa, il design system o un costrutto visuale, aggiungere l’ispezione del risultato con il design system installato del progetto e un browser di automazione consentito. Una nuova trascrizione o un nuovo adattatore non richiede da solo una modifica della resa.

## Consegna al template

Trasferire regole generiche e prove sintetiche, conservando dati, percorsi macchina, configurazioni reali, contenuti dei report e loro log nel livello privato. Dichiarare quali verifiche sono state eseguite e quali limiti rimangono. Commit e distribuzione ai progetti seguono la procedura manuale del template; il passaggio di una regola non autorizza la rigenerazione degli export dei destinatari.
