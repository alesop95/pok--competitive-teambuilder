"""Struttura condivisa dei report di analisi. Il renderer sceglie il tema."""
import re


SEZIONI = (
    ('risposta', 'Risposta'),
    ('impatto', 'Impatto operativo'),
    ('fonti', 'Fonti e perimetro'),
    ('partenza', 'Stato di partenza'),
    ('architettura', 'Architettura'),
    ('flussi', 'Flussi'),
    ('usi', 'Usi e mappa delle occorrenze'),
    ('difetti', 'Difetti e rischi'),
    ('storia', 'Storia dei commit'),
    ('arrivo', 'Stato atteso'),
    ('decisioni', 'Differenze e decisioni'),
    ('indicazioni', 'Indicazioni operative'),
    ('collaudo', 'Collaudo'),
)
LIVELLI = ('Dati', 'Logica', 'Sicurezza', 'Interfaccia')


def bordi(righe):
    inizio, fine = 0, len(righe)
    while inizio < fine and not righe[inizio].strip():
        inizio += 1
    while fine > inizio and not righe[fine - 1].strip():
        fine -= 1
    return righe[inizio:fine]


def seziona(righe, livello=2):
    """Restituisce il preambolo e i blocchi di quel livello, nell'ordine originale."""
    blocchi = []
    preambolo = []
    corpo = preambolo
    delimitatore = None
    for riga in righe:
        aperto = re.match(r'^\s*(`{3,}|~{3,})', riga)
        if aperto:
            marker = aperto[1]
            if delimitatore is None:
                delimitatore = marker
            elif marker.startswith(delimitatore) and not riga[aperto.end():].strip():
                delimitatore = None
            corpo.append(riga)
            continue
        titolo = re.match(r'^' + '#' * livello + r' (.+?)(?:\s+\{[^}]*\})?$', riga)
        if titolo and delimitatore is None:
            corpo = []
            blocchi.append((titolo[1], corpo))
        else:
            corpo.append(riga)
    return preambolo, blocchi


def componi(preambolo, sezioni, livelli, etichette=None, appendici=()):
    etichette = etichette or {}
    if set(livelli) != set(LIVELLI) or any(not any(r.strip() for r in livelli[n]) for n in LIVELLI):
        raise ValueError('Servono i quattro livelli con evidenze o verifiche da svolgere')
    architettura = ['Per ciascun livello sono riportati i riscontri o la verifica ancora necessaria.', '']
    for nome in LIVELLI:
        architettura.extend((f'### {nome}', '', *bordi(livelli[nome]), ''))
    blocchi = {**sezioni, 'architettura': architettura}
    if set(blocchi) != {chiave for chiave, _ in SEZIONI}:
        raise ValueError('Le sezioni del report devono corrispondere al formato universale')
    risultato = [*bordi(preambolo), '']
    for chiave, titolo in SEZIONI:
        contenuto = blocchi[chiave]
        if not any(r.strip() for r in contenuto):
            raise ValueError(f'Sezione da completare: {titolo}')
        attributo = ' {occhiello="Quattro livelli"}' if chiave == 'architettura' else ''
        risultato.extend((f'## {etichette.get(chiave, titolo)}{attributo}', '', *bordi(contenuto), ''))
    for titolo, contenuto in appendici:
        risultato.extend((f'## {titolo}', '', *bordi(contenuto), ''))
    verifica(risultato, etichette)
    return risultato


def verifica(righe, etichette=None):
    etichette = etichette or {}
    attese = [etichette.get(chiave, titolo) for chiave, titolo in SEZIONI]
    _, sezioni = seziona(righe)
    presenti = [titolo for titolo, _ in sezioni if titolo in attese]
    if presenti != attese:
        raise ValueError('Sezioni del report mancanti, ripetute o fuori ordine')
    if any(not any(r.strip() for r in corpo) for titolo, corpo in sezioni if titolo in attese):
        raise ValueError('Una sezione del report è vuota')
    _, livelli = seziona(dict(sezioni)['Architettura'], 3)
    if [titolo for titolo, _ in livelli] != list(LIVELLI) or any(not any(r.strip() for r in corpo) for _, corpo in livelli):
        raise ValueError('Architettura da completare nei quattro livelli')


def integra_mappa(testo, mappa):
    limite = re.search(r'^## Difetti e rischi(?: \{[^}]*\})?$', testo, re.M)
    if not limite:
        raise ValueError('Sezione Difetti e rischi assente dopo gli usi')
    blocco = re.sub(r'^## ', '### ', mappa.strip(), flags=re.M)
    return testo[:limite.start()].rstrip() + '\n\n' + blocco + '\n\n' + testo[limite.start():]
