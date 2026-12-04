"""Wiederholbare Prüfungen für Messdaten und die vorbereiteten Dateiformate."""
import json
import shutil
import subprocess
import tempfile
import unittest
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'archiv' / 'alternative_auswertung'))

from importplaene import TANK, PUMPE
from messdaten import einlesen
from bericht import erstelle_bericht

try:
    from vorbereiten import stern_umwandeln
    from timetraces import vorbereiten
except ModuleNotFoundError as fehler:
    if fehler.name not in {'vorbereiten', 'timetraces'}:
        raise
    stern_umwandeln = vorbereiten = None

class MessdatenTests(unittest.TestCase):
    def test_graphtec_einlesen(self):
        plan = json.loads((ROOT / 'ausgabe' / 'mein_plan.json').read_text(encoding='utf-8'))
        _, units, daten, _ = einlesen(ROOT / 'data' / '220104-140954_Converted.csv', plan)
        self.assertEqual(len(plan['kanaele']['Date&Time']), 14)
        self.assertEqual(units['CH1'], 'degC')
        self.assertAlmostEqual(daten['Date&Time']['CH1'].iloc[0], 2.75)

    def test_tank_und_pumpe(self):
        if not (ROOT / 'data' / 'Tankbefuellung_A-017.csv').exists() or not (ROOT / 'data' / 'Pumpenkennlinie_H-04.tsv').exists():
            self.skipTest('Lokale Tank- oder Pumpendatei fehlt')
        for name, plan, counts in [
            ('Tankbefuellung_A-017.csv', TANK, {'Tank A': 1.0, 'Tankdruck': 10.0}),
            ('Pumpenkennlinie_H-04.tsv', PUMPE, {'Volumenstrom': 1.0, 'Druck Einlass': 4.0}),
        ]:
            with self.subTest(datei=name):
                _, _, _, raten = einlesen(ROOT / 'data' / name, plan)
                for kanal, rate in counts.items():
                    self.assertAlmostEqual(raten[kanal]['hz'], rate, places=5)

    def test_wiederholter_tabellenkopf_und_datumswechsel(self):
        text = ('Date;Time;Wert\n31.12.2024;23:59:55;1\n'
                'Date;Time;Wert\n01.01.2025;00:00:05;2\n')
        plan = {'encoding': 'utf-8', 'delimiter': ';', 'decimal': '.',
                'column_names': 1, 'measurement': 2, 'units': 0,
                'datumsspalten': {'Time': 'Date'}, 'kanaele': {'Time': ['Wert']}}
        with tempfile.TemporaryDirectory() as tmp:
            datei = Path(tmp) / 'test.csv'
            datei.write_text(text, encoding='utf-8')
            _, units, daten, raten = einlesen(datei, plan)
            self.assertEqual(daten['Time']['Time'].tolist(), [0.0, 10.0])
            self.assertEqual(units['Time'], 's')
            self.assertAlmostEqual(raten['Wert']['hz'], .1)

    def test_stern_erhaelt_metadaten_und_fehlwerte(self):
        if stern_umwandeln is None: self.skipTest('Archivierte Vorbereitung nicht vorhanden')
        archiv = ROOT / 'data' / '2019-021_Stern-et-al_RawFiles.zip'
        if not archiv.exists(): self.skipTest('Beispielarchiv fehlt')
        with ZipFile(archiv) as z, tempfile.TemporaryDirectory() as tmp:
            name = '2019-021_Stern-et-al_RawFiles/WE7241-20180816-103439.csv'
            ziel = Path(tmp) / 'stern.csv'
            stern_umwandeln(z.read(name).decode('utf-8-sig'), ziel)
            text = ziel.read_text(encoding='utf-8')
            self.assertIn('TraceName', text)
            self.assertNotIn('1.#QNAN', text)
            self.assertIn('t_zeit;Autoclave_temp;Autoclave_pres', text)

    def test_timetraces_zeiten_und_hinweise(self):
        if vorbereiten is None: self.skipTest('Archivierte Vorbereitung nicht vorhanden')
        archiv = ROOT / 'data' / 'TimeTraces.zip'
        if not archiv.exists(): self.skipTest('Beispielarchiv fehlt')
        with ZipFile(archiv) as z, tempfile.TemporaryDirectory() as tmp:
            name = 'TimeTraces/LAICA_LN2_Test09_Final.csv'
            ziel, planpfad = Path(tmp) / 'daten.csv', Path(tmp) / 'plan.json'
            gruppen, hinweise = vorbereiten(z.read(name).decode('utf-8-sig'), ziel, planpfad)
            self.assertIn('Input 1', gruppen['t_block_1_s'])
            self.assertIn('Upstream PT (PSIG)', gruppen['t_block_2_s'])
            self.assertIn('External Heating (W)', gruppen['t_block_2_s'])
            plan = json.loads(planpfad.read_text(encoding='utf-8'))
            _, _, daten, _ = einlesen(ziel, plan)
            self.assertAlmostEqual(daten['t_block_1_s']['t_block_1_s'].iloc[1], 1.009, places=5)
            self.assertAlmostEqual(daten['t_block_2_s']['t_block_2_s'].iloc[0], 2.605, places=5)

    def test_pumpe_python_und_explorer_messpunkte(self):
        if not (ROOT / 'data' / 'Pumpenkennlinie_H-04.tsv').exists():
            self.skipTest('Lokale Pumpendatei fehlt')
        if not (ROOT / 'Messdaten-Explorer' / 'quellcode' / 'data.mjs').exists():
            self.skipTest('Explorer-Quellcode ist nicht Teil des schlanken Projekts')
        node = shutil.which('node')
        if not node:
            self.skipTest('Node.js für den Browser-Datenparser fehlt')
        with tempfile.TemporaryDirectory() as tmp:
            html = Path(tmp) / 'bericht.html'
            erstelle_bericht(ROOT / 'data' / 'Pumpenkennlinie_H-04.tsv', html, PUMPE)
            module = (ROOT / 'Messdaten-Explorer' / 'quellcode' / 'data.mjs').as_uri()
            script = '''
import fs from 'fs';
import {parseMeasurement} from MODULE;
const html=fs.readFileSync(process.argv[1], 'utf8');
const start=html.indexOf('const bericht = ')+16;
const end=html.slice(start).search(/;\\r?\\nconst dataset/)+start;
const data=JSON.parse(html.slice(start,end));
let parsed=parseMeasurement(data.text,data.options);
const mapping={};
for(const [time,channels] of Object.entries(data.kanaele)) {
  const axis=parsed.columns.find(c=>c.name===time).index;
  for(const name of channels) mapping[parsed.columns.find(c=>c.name===name).index]=axis;
}
parsed=parseMeasurement(data.text,data.options,mapping);
const result={};
for(const c of parsed.channels) if(mapping[c.index] !== undefined) {
  result[c.name]={count:c.points.length, first:c.points[0]?.y,
    delta:c.points.length>1 ? c.points[1].x-c.points[0].x : null};
}
console.log(JSON.stringify(result));
'''.replace('MODULE', json.dumps(module))
            result = subprocess.run([node, '--input-type=module', '-e', script, str(html)],
                                    capture_output=True, text=True, encoding='utf-8', check=True, timeout=60)
            browser = json.loads(result.stdout)
            _, _, groups, _ = einlesen(ROOT / 'data' / 'Pumpenkennlinie_H-04.tsv', PUMPE)
            for zeit, kanaele in PUMPE['kanaele'].items():
                for kanal in kanaele:
                    werte = groups[zeit].dropna(subset=[kanal])
                    self.assertEqual(browser[kanal]['count'], len(werte))
                    self.assertAlmostEqual(browser[kanal]['first'], werte[kanal].iloc[0])
                    self.assertAlmostEqual(browser[kanal]['delta'], werte[zeit].iloc[1] - werte[zeit].iloc[0], places=6)


if __name__ == '__main__':
    unittest.main()
