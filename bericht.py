"""Erzeugt einen interaktiven Offline-Explorer für eine Messdatei."""
import argparse
import csv
import io
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile, is_zipfile
import pandas as pd

from importplaene import TANK, PUMPE
from messdaten import einlesen

BASIS = Path(__file__).resolve().parent
VORLAGE = BASIS / 'Messdaten-Explorer' / 'Messdaten-Explorer.html'


def erstelle_bericht(datei, ausgabe, plan):
    einlesen(datei, plan)
    text = datei.read_text(encoding=plan['encoding'])
    if plan.get('datumsspalten'):
        # Für den Browser Datum und Uhrzeit in einer Zeitspalte zusammenführen.
        rows = list(csv.reader(io.StringIO(text, newline=''), delimiter=plan['delimiter']))
        header = [name.strip() for name in rows[plan['column_names'] - 1]]
        start = plan['measurement'] - 1
        rows = rows[:start] + [row for row in rows[start:] if [value.strip() for value in row] != header]
        for zeit, datum in plan['datumsspalten'].items():
            zi, di = header.index(zeit), header.index(datum)
            zeilen = [row for row in rows[plan['measurement'] - 1:] if len(row) > max(zi, di) and row[zi].strip() and row[di].strip()]
            zeitpunkte = pd.to_datetime([row[di] + ' ' + row[zi] for row in zeilen], dayfirst=True, errors='raise')
            for zeile, zeitpunkt in zip(zeilen, zeitpunkte):
                zeile[zi] = zeitpunkt.isoformat(sep=' ')
        ausgabe_text = io.StringIO(newline='')
        csv.writer(ausgabe_text, delimiter=plan['delimiter'], lineterminator='\n').writerows(rows)
        text = ausgabe_text.getvalue()
    vorlage = VORLAGE.read_text(encoding='utf-8')
    daten = {
        'name': datei.name, 'text': text, 'size': datei.stat().st_size,
        'options': {'delimiter': plan['delimiter'], 'decimal': plan['decimal'],
                    'header': plan['column_names'],
                    'unit': plan['units'] if plan.get('units') and plan['units'] != plan['column_names'] else None,
                    'start': plan['measurement']},
        'kanaele': plan['kanaele'], 'gruppen': plan['plot_gruppen'],
        'hinweise': plan.get('hinweise', []),
    }
    # Auch ein schließendes Script-Tag in der Quelldatei bleibt ungefährlich.
    payload = json.dumps(daten, ensure_ascii=True).replace('<', '\\u003c')
    start = r'''const bericht = PAYLOAD;
const dataset = buildDataset({name: bericht.name, size: bericht.size, text: bericht.text});
dataset.options = bericht.options;
try {
  let parsed = parseMeasurement(dataset.text, dataset.options);
  const indexOf = name => {
    const column = parsed.columns.find(item => item.name === name);
    if (column) return column.index;
    const header = parsed.records.find(row => row.line === parsed.structure.header);
    const index = header.fields.findIndex(field => field.trim() === name);
    return index < 0 ? undefined : index;
  };
  for (const [zeit, kanaele] of Object.entries(bericht.kanaele)) {
    const achse = indexOf(zeit);
    if (achse === undefined) throw new Error('Zeitspalte fehlt: ' + zeit);
    for (const kanal of kanaele) {
      const index = indexOf(kanal);
      if (index === undefined) throw new Error('Kanal fehlt: ' + kanal);
      dataset.mapping[index] = achse;
    }
  }
  dataset.data = parseMeasurement(dataset.text, dataset.options, dataset.mapping);
  // Nur im geprüften Plan vorgesehene Messkanäle zeichnen; übrige Rohspalten bleiben in der Vorschau.
  const allowed = new Set(Object.keys(dataset.mapping).map(Number));
  dataset.allowed = allowed;
  dataset.data.channels = dataset.data.channels.filter(channel => allowed.has(channel.index));
  dataset.manual = {};
  Object.values(bericht.gruppen).forEach((gruppe, slot) => {
    for (const name of gruppe.kanaele) {
      const index = indexOf(name);
      if (index !== undefined) dataset.manual[index] = slot + 1;
    }
  });
  dataset.error = null;
} catch (error) {
  dataset.data = null;
  dataset.error = error.message;
}
files.push(dataset);
setDataset(dataset);
if (bericht.hinweise.length) fileAlert('Bitte prüfen: ' + bericht.hinweise.join('; '));
if (!dataset.data) activateTab('preview');'''.replace('PAYLOAD', payload)
    marker = 'loadExample(sampleFiles[0]);'
    if vorlage.count(marker) != 1:
        raise ValueError('Die Explorer-Vorlage hat ein unerwartetes Format.')
    # Beim manuellen Wechsel der Zeitachse die geprüfte Kanalauswahl beibehalten.
    vorlage = vorlage.replace(
        'current.data = parseMeasurement(current.text, current.options, current.mapping);',
        'current.data = parseMeasurement(current.text, current.options, current.mapping);\n'
        '      if (current.allowed) current.data.channels = current.data.channels.filter(c => current.allowed.has(c.index));',
    )
    ausgabe.parent.mkdir(parents=True, exist_ok=True)
    ausgabe.write_text(vorlage.replace(marker, start), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description='Interaktiven Messdaten-Explorer erzeugen')
    parser.add_argument('beispiel', nargs='?', choices=['tank', 'pumpe'], default='tank')
    parser.add_argument('--datei', type=Path, help='Andere Datei mit demselben Aufbau')
    parser.add_argument('--ausgabe', type=Path, help='Pfad für die HTML-Datei')
    parser.add_argument('--plan', type=Path, help='Geprüfter Importplan als JSON')
    parser.add_argument('--eintrag', help='Exakter Dateiname innerhalb eines ZIP-Archivs')
    args = parser.parse_args()
    plan, name = (TANK, 'Tankbefuellung_A-017.csv') if args.beispiel == 'tank' else (PUMPE, 'Pumpenkennlinie_H-04.tsv')
    datei = args.datei or BASIS / 'data' / name
    ausgabe = args.ausgabe or BASIS / 'ausgabe' / ((Path(args.eintrag).stem if args.eintrag else datei.stem) + '.html')
    try:
        if args.plan:
            if not args.datei:
                raise ValueError('Bei --plan muss auch --datei angegeben werden.')
            plan = json.loads(args.plan.read_text(encoding='utf-8-sig'))
        if is_zipfile(datei):
            if not args.eintrag:
                raise ValueError('Bei ZIP-Dateien muss --eintrag angegeben werden.')
            with ZipFile(datei) as archiv:
                info = archiv.getinfo(args.eintrag)
                if info.is_dir() or info.file_size > 100_000_000:
                    raise ValueError('ZIP-Eintrag ist ein Ordner oder größer als 100 MB.')
                with tempfile.TemporaryDirectory() as ordner:
                    einzeldatei = Path(ordner) / Path(args.eintrag.replace('\\', '/')).name
                    with archiv.open(info) as quelle, einzeldatei.open('wb') as ziel:
                        import shutil
                        shutil.copyfileobj(quelle, ziel)
                    erstelle_bericht(einzeldatei, ausgabe, plan)
        else:
            if args.eintrag:
                raise ValueError('--eintrag setzt eine ZIP-Datei voraus.')
            erstelle_bericht(datei, ausgabe, plan)
        print(f'Explorer erstellt: {ausgabe.resolve()}')
    except (OSError, ValueError, KeyError) as fehler:
        parser.exit(1, f'Fehler: {fehler}\n')


if __name__ == '__main__':
    main()
