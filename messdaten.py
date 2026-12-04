"""Messdateien anhand eines Importplans einlesen und vorbereiten."""
import csv
import io
import re
from pathlib import Path

import numpy as np
import pandas as pd


def einlesen(dateipfad, plan):
    """Liefert Metadaten, Einheiten, Daten je Zeitachse und Abtastraten."""
    with Path(dateipfad).open(encoding=plan['encoding'], newline='') as datei:
        zeilen = datei.readlines()

    def zeile(nummer):
        if not isinstance(nummer, int) or not 1 <= nummer <= len(zeilen):
            raise ValueError(f'Ungültige Zeilennummer: {nummer}')
        return zeilen[nummer - 1].rstrip('\r\n')

    kopf_nr = plan['column_names']
    mess_nr = plan['measurement']
    if mess_nr <= kopf_nr:
        raise ValueError('Die erste Messzeile muss nach dem Tabellenkopf liegen.')
    kopf = next(csv.reader([zeile(kopf_nr)], delimiter=plan['delimiter']))
    metadata = {}
    if plan.get('title_row'):
        metadata['Titel'] = zeile(plan['title_row']).lstrip('# ').strip()
    start, ende = plan.get('metadata_start', 0), plan.get('metadata_end', 0)
    if bool(start) != bool(ende) or (start and ende < start):
        raise ValueError('Der Metadatenbereich ist ungültig.')
    if start:
        for nummer in range(start, ende + 1):
            teile = zeile(nummer).split(plan['metadata_del'], 1)
            if len(teile) == 2:
                metadata[teile[0].strip()] = teile[1].strip()

    units = {}
    if plan.get('units') == kopf_nr:
        namen = []
        for eintrag in kopf:
            treffer = re.fullmatch(r'\s*(.*?)\s*\[([^\[\]]+)\]\s*', eintrag)
            name = treffer.group(1).strip() if treffer else eintrag.strip()
            namen.append(name)
            units[name] = treffer.group(2).strip() if treffer else ''
    else:
        namen = [name.strip() for name in kopf]
        if plan.get('units'):
            einheiten = next(csv.reader([zeile(plan['units'])], delimiter=plan['delimiter']))
            if len(einheiten) != len(namen):
                raise ValueError('Anzahl der Einheiten und Spalten stimmt nicht überein.')
            units = dict(zip(namen, (einheit.strip() for einheit in einheiten)))
    if len(set(namen)) != len(namen):
        raise ValueError('Spaltennamen müssen eindeutig sein.')
    zeile(mess_nr)
    df = pd.read_csv(io.StringIO(''.join(zeilen[mess_nr - 1:])), sep=plan['delimiter'],
                     decimal=plan['decimal'], names=namen, header=None, low_memory=False)
    # Manche Datenlogger hängen mehrere Aufzeichnungen samt Kopfzeile aneinander.
    kopfzeilen = pd.Series(True, index=df.index)
    for spalte in namen:
        kopfzeilen &= df[spalte].astype(str).str.strip().eq(spalte)
    if kopfzeilen.any():
        df = df.loc[~kopfzeilen].copy()
    benoetigt = {spalte for zeit, kanaele in plan['kanaele'].items()
                 for spalte in [zeit, *kanaele]}
    fehlend = benoetigt - set(df.columns)
    if fehlend:
        raise ValueError('Spalten fehlen: ' + ', '.join(sorted(fehlend)))
    for spalte in benoetigt:
        try:
            df[spalte] = pd.to_numeric(df[spalte], errors='raise')
        except (ValueError, TypeError):
            if spalte not in plan['kanaele']:
                raise ValueError(f'Messspalte {spalte!r} enthält nicht numerische Werte.')
            datumsspalte = plan.get('datumsspalten', {}).get(spalte)
            if datumsspalte:
                if datumsspalte not in df:
                    raise ValueError(f'Datumsspalte {datumsspalte!r} fehlt.')
                kombiniert = df[datumsspalte].astype('string') + ' ' + df[spalte].astype('string')
                zeitpunkte = pd.to_datetime(kombiniert, errors='raise', dayfirst=True)
                ursprung = zeitpunkte.dropna().iloc[0]
                df[spalte] = (zeitpunkte - ursprung).dt.total_seconds()
                units[spalte] = 's'
                continue
            werte = df[spalte].dropna().astype(str)
            if werte.empty or not werte.str.contains(r'\d{4}[-/.]|\d{1,2}\.\d{1,2}\.\d{4}').all():
                raise ValueError(f'Zeitspalte {spalte!r} enthält keine Zahlen oder vollständigen Datumszeitstempel; reine Uhrzeiten brauchen ein Datum.')
            iso = bool(re.match(r'^\d{4}-\d{2}-\d{2}', werte.iloc[0]))
            zeitpunkte = pd.to_datetime(df[spalte], errors='raise', format='ISO8601' if iso else 'mixed', dayfirst=not iso)
            ursprung = zeitpunkte.dropna().iloc[0]
            df[spalte] = (zeitpunkte - ursprung).dt.total_seconds()
            units[spalte] = 's'

    daten_pro_zeit = {}
    abtastraten = {}
    for zeitspalte, kanaele in plan['kanaele'].items():
        gruppe = df[[zeitspalte, *kanaele]].dropna(subset=[zeitspalte]).copy()
        zeiteinheit = units.get(zeitspalte, '').strip().lower()
        faktoren = {'s': 1, 'sec': 1, 'ms': .001, 'us': .000001,
                    'µs': .000001, 'ns': .000000001, 'min': 60, 'h': 3600}
        if zeiteinheit in faktoren:
            gruppe[zeitspalte] = gruppe[zeitspalte] * faktoren[zeiteinheit]
            units[zeitspalte] = 's'
        daten_pro_zeit[zeitspalte] = gruppe
        for kanal in kanaele:
            zeiten = gruppe.loc[gruppe[kanal].notna(), zeitspalte].to_numpy(dtype=float)
            abstaende = np.diff(zeiten)
            positiv = abstaende[np.isfinite(abstaende) & (abstaende > 0)]
            intervall = float(np.median(positiv)) if len(positiv) else None
            abtastraten[kanal] = {'intervall': intervall,
                                  'hz': 1 / intervall if intervall and units.get(zeitspalte) == 's' else None,
                                  'zeit_einheit': units.get(zeitspalte, '')}
    return metadata, units, daten_pro_zeit, abtastraten
