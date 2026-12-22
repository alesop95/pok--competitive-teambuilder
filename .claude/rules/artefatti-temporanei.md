# Destinazione e pulizia degli artefatti

Prima di generare un artefatto per l'utente chiedi in quale cartella salvarlo, a meno che l'utente abbia già indicato la destinazione per quella consegna. La regola vale anche per immagini, screenshot elaborati ed esportazioni. Per un intervento su un file già individuato nel progetto la richiesta stessa fornisce il percorso.

Se lo strumento impone una copia intermedia, consegna il risultato nel percorso concordato e verifica la copia prima di rimuovere il file intermedio. Rimuovi anche le prove e le varianti generate per quella consegna una volta finito il lavoro. Usa soltanto i percorsi identificati come temporanei di quella attività e togli le cartelle dedicate rimaste vuote. Se la rimozione è bloccata, indica dove si trova il residuo.

Lo stesso vale per lo scratchpad che il client assegna alla sessione: script, uscite intermedie, cloni e radici di prova si tolgono appena il lavoro che li ha prodotti è finito, non a fine sessione. La rimozione passa da `python .claude/templates/tools/pulisci-scratchpad.py <percorso>`, che accetta soltanto percorsi dentro una cartella `scratchpad` sotto la radice temporanea del client e ha un permesso dichiarato, mentre `rm -rf` resta negato; si passano solo percorsi dello scratchpad della propria sessione. Il wipe di fine sessione del pacchetto `agenti-terminale` resta la rete di sicurezza per gli store degli account e per ciò che una sessione caduta ha lasciato, non il modo ordinario di pulire.

## Ingombro prima della destinazione per una copia

Per archivi e copie di dati, misura prima il perimetro dai metadati e comunica il peso dei sorgenti e lo spazio per copia, verifica e recupero. Distingui dimensione misurata e stima della compressione. Chiedi poi la destinazione con questi elementi; una prova sullo stesso volume conserva distinto il deposito su un supporto separato.

## File temporanei ReadOnly su Windows

Il pulitore può togliere il solo attributo ReadOnly da file regolari con un unico collegamento, nel target già validato. Gli oggetti condivisi tramite hard link restano un errore, per non cambiare gli attributi di altre copie. ACL e altri errori di accesso non si aggirano. Il modo a vuoto conserva file e attributi; l'elenco completo dei target viene validato prima di qualsiasi modifica. La prova della pulizia viene eseguita per entrambi i client, oltre alla verifica di assegnazione e permessi dello scratchpad.
