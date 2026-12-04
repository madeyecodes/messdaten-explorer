"""Lokalen Ollama-Plan für die Tankdatei vorschlagen und vergleichen."""
import argparse
import csv
import json
import re
from itertools import islice
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from importplaene import TANK, PUMPE
from messdaten import einlesen

BASIS = Path(__file__).resolve().parent
MODELL = 'qwen3:4b'

# Ein JSON-Schema begrenzt die Form der Modellantwort. Inhaltlich prüfen wir sie separat.
SCHEMA = {
    'type': 'object',
    'properties': {
        'delimiter': {'type': 'string', 'enum': [';', ',', '\t']},
        'decimal': {'type': 'string', 'enum': [',', '.']},
        'encoding': {'type': 'string'},
        'title_row': {'type': 'integer', 'minimum': 0},
        'metadata_start': {'type': 'integer', 'minimum': 0},
        'metadata_end': {'type': 'integer', 'minimum': 0},
        'metadata_del': {'type': 'string', 'enum': [';', ',', '\t', ':', '=']},
        'column_names': {'type': 'integer', 'minimum': 1},
        'units': {'type': 'integer', 'minimum': 0},
        'measurement': {'type': 'integer', 'minimum': 1},
        'kanaele': {'type': 'object', 'additionalProperties': {
            'type': 'array', 'items': {'type': 'string'}}},
        'plot_gruppen': {'type': 'object', 'additionalProperties': {
            'type': 'object', 'properties': {
                'zeitspalte': {'type': 'string'},
                'kanaele': {'type': 'array', 'items': {'type': 'string'}}},
            'required': ['zeitspalte', 'kanaele']}},
    },
    'required': list(TANK),
}


def dateiausschnitt(datei, max_zeilen, max_zeichen):
    """Liest ganze Zeilen; meldet, wenn eine Grenze erreicht wurde."""
    teile = []
    zeichen = 0
    begrenzt = False
    with datei.open(encoding='utf-8-sig') as quelle:
        for nr, zeile in enumerate(islice(quelle, max_zeilen + 1), start=1):
            # Tabulatoren werden für das Modell sichtbar gemacht; die Datei bleibt unverändert.
            eintrag = f'{nr}: {zeile.replace(chr(9), "[TAB]")}'
            if nr > max_zeilen or zeichen + len(eintrag) > max_zeichen:
                begrenzt = True
                break
            teile.append(eintrag if eintrag.endswith('\n') else eintrag + '\n')
            zeichen += len(eintrag)
    if not teile:
        raise ValueError('Keine vollständige Zeile im Ausschnitt; erhöhe --zeichen oder prüfe die Datei.')
    return ''.join(teile), len(teile), begrenzt


def vorschlagen(datei, modell, max_zeilen=200, max_zeichen=30000,
                mit_beispiel=True, prompt_datei=None, korrekturen=0, kontext=None):
    # UTF-8 ist für diesen ersten Versuch mit der Tankdatei bekannt.
    ausschnitt, anzahl, begrenzt = dateiausschnitt(datei, max_zeilen, max_zeichen)
    print(f'An Ollama: Zeilen 1 bis {anzahl}' + (' (Ausschnitt begrenzt).' if begrenzt else ' (gesamte Datei).'), flush=True)
    if begrenzt:
        print('Prüfe, ob Tabellenkopf und Messwerte im Ausschnitt liegen; sonst --zeilen oder --zeichen erhöhen.', flush=True)
    beispielblock = ''
    if mit_beispiel:
        beispiel = (BASIS / 'data' / 'Tankbefuellung_A-017.csv').read_text(encoding='utf-8').splitlines()[:12]
        beispieltext = '\n'.join(f'{nr}: {zeile.replace(chr(9), "[TAB]")}' for nr, zeile in enumerate(beispiel, 1))
        beispielblock = f'''Dies ist ein BEISPIEL; übertrage keine Namen oder Zeilennummern ungeprüft auf die ZIELDATEI.
Beispieldatei:
{beispieltext}
Passender Beispielplan:
{json.dumps(TANK, ensure_ascii=False)}
'''
    prompt = f'''Erstelle einen Importplan für die ZIELDATEI als JSON nach dem Schema.
{beispielblock}
[TAB] im Ausschnitt steht jeweils für ein Tabulatorzeichen in der Originaldatei,
nicht für die Zeichenfolge [TAB]. Bei Tabulator als Trennzeichen verwende im JSON
das echte Tabulatorzeichen als JSON-Escape "\\t", nicht "[TAB]".

Die Zeilennummern beginnen bei 1. 0 bedeutet: Zeile oder Bereich nicht vorhanden.
Der Titel steht häufig allein in der ersten Zeile und hat oft kein Trennzeichen.
Er kann auch im Vorspann als Metadatum mit einem Schlüssel wie "Titel" oder
"Title" und einem durch metadata_del getrennten Wert stehen. In diesem Fall ist
er Teil des Metadatenbereichs; wähle title_row nur für eine eigenständige
Titelzeile. Ein Tabellenkopf mit Spaltennamen ist kein Titel, auch wenn dort
lesbare Bezeichnungen stehen. Falls kein eigenständiger Titel erkennbar ist,
setze title_row auf 0. Das sind Hinweise, keine festen Regeln.
Metadaten stehen häufig im Vorspann als zwei Felder: Schlüssel und Wert,
getrennt durch metadata_del. Werte können selbst weitere Trennzeichen enthalten.
Setze metadata_start und metadata_end auf die erste und letzte Metadatenzeile;
gibt es keine, setze beide auf 0. Zähle Titel und Tabellenkopf nicht dazu.
Einheiten wie s, ms, °C oder bar können in einer eigenen Zeile stehen oder direkt
bei den Spaltennamen, zum Beispiel in eckigen Klammern ("Druck [bar]"), in
runden Klammern ("Druck (bar)") oder anders gekennzeichnet ("Druck / bar").
Beurteile anhand des Zusammenhangs, ob es sich wirklich um eine Einheit handelt;
nicht jeder Klammerinhalt ist eine Einheit. Eine eigene Einheitenzeile ist
kein Tabellenkopf. Setze units auf ihre Zeilennummer oder auf column_names,
wenn die Einheiten im Spaltenkopf stehen; fehlen Einheiten, setze units auf 0.
Die Namen der Kanäle und Zeitspalten müssen im Tabellenkopf stehen; Einheiten
sind keine Spaltennamen. Einheiten sind ein Hinweis, kein sicherer Beweis.
Prüfe Trennzeichen und Dezimalzeichen der ZIELDATEI unabhängig vom Beispiel.
Häufige Feldtrennzeichen sind Komma (,), Semikolon (;) und Tabulator ([TAB]
im angezeigten Ausschnitt). Das Trennzeichen steht zwischen den einzelnen
Feldern einer Zeile: "Zeit,Temperatur,Druck" verwendet Kommas, während
"Zeit;Temperatur;Druck" Semikolons verwendet. Vergleiche Tabellenkopf,
Einheitenzeile und mehrere Messzeilen: Ein plausibles Feldtrennzeichen sollte
diese Zeilen passend in mehrere Felder aufteilen. Unterscheide Feldtrennzeichen
von Dezimalzeichen innerhalb von Zahlen, etwa dem Komma in "21,4".
Das Trennzeichen der Metadaten ist häufig dasselbe wie das der Tabelle;
prüfe dennoch den Vorspann, denn in Ausnahmefällen kann metadata_del abweichen.
Benutze bei Einheiten im Spaltenkopf dieselbe Zeilennummer für units und column_names;
entferne in diesem Fall die erkannte Einheitenangabe samt Kennzeichnung aus den
Spaltennamen in kanaele und plot_gruppen, z. B. "Drehzahl [rpm]" und
"Drehzahl (rpm)" werden jeweils "Drehzahl". Entferne keine Bestandteile, die
zur Unterscheidung von Spaltennamen gehören und keine Einheit sind.
Das gilt für jeden Schlüssel und jeden Listeneintrag in kanaele sowie für
zeitspalte und jeden Kanaleintrag in plot_gruppen. Beispiel: Aus dem Tabellenkopf
"Zeit [s]", "Temperatur [°C]" wird im Plan
"kanaele": {{"Zeit": ["Temperatur"]}} und eine Plotgruppe mit
"zeitspalte": "Zeit" und "kanaele": ["Temperatur"]. Schreibe dort weder
die Klammern noch die Einheiten; plot_gruppen und kanaele müssen dieselben
bereinigten Namen verwenden.
kanaele ist ein Dictionary: Jeder Schlüssel ist der Name einer Zeitspalte; der
zugehörige Wert ist eine Liste der Messgrößen, die über diese Zeitachse gemessen
werden. Beispiel für die Struktur: {{"Zeit A": ["Temperatur", "Druck"],
"Zeit B": ["Volumenstrom"]}}. Verwende statt dieser Beispielnamen ausschließlich
die tatsächlichen Spaltennamen der ZIELDATEI, bei Einheiten im Kopf ohne die
abschließenden Einheiten. Trage keine Messgröße als Schlüssel
ein und verwende keine leeren Listen für erkannte Messgrößen. Eine Zeitspalte
ist kein eigener Messkanal; trage sie nicht als Messkanal ein. Hinweise auf
Zeitspalten sind Namen wie Zeit, Time, t oder t_flow sowie Zeiteinheiten wie s,
ms, µs oder min. Eine Zeiteinheit allein beweist aber nicht, dass eine Spalte
eine Zeitachse ist. Auch eine Spalte mit vollständigen Datums- und Zeitangaben
kann eine Zeitachse sein. Verwende für jede erkannte Zeitspalte ihren tatsächlichen
Namen aus dem Tabellenkopf nach der oben beschriebenen Einheitenentfernung:
Übersetze oder erfinde keinen Namen. Heißt die Spalte beispielsweise
"Date&Time", verwende "Date&Time" als Schlüssel in kanaele und als zeitspalte
in plot_gruppen, nicht "Zeit". Genauso müssen Messkanäle ihre tatsächlichen
Spaltennamen behalten. Erfinde keine Zeitspalte, wenn keine erkennbar ist.
Es kann mehrere Zeitspalten geben. Nutze Namen wie t_flow
und Volumenstrom als möglichen Hinweis auf ihre Zusammengehörigkeit sowie
gemeinsam vorhandene Werte und unterschiedliche Messraten. Auch die Reihenfolge
der Spalten kann ein Hinweis sein: Messspalten nach einer Zeitspalte und vor der
nächsten können zur ersten gehören; Ausnahmen sind möglich. Prüfe alle Hinweise
gemeinsam und ordne jeden Messkanal genau einer zugehörigen Zeitspalte zu.
plot_gruppen enthält Gruppen kompatibler Kanäle mit zeitspalte und kanaele.
Verwende die Spaltennamen der Datei nach der oben beschriebenen Einheitenentfernung.
Zeilen mit leeren Werten können Messungen mit unterschiedlichen Raten enthalten.
Rate keine weiteren Kanäle. Gib nur den JSON-Plan aus.
Die Nummerierung vor jeder Zeile gehört nicht zur Datei.

JSON-Schema: {json.dumps(SCHEMA, ensure_ascii=False)}

ZIELDATEI:
{ausschnitt}'''
    print(f'Prompt: {len(prompt)} Zeichen; Tankbeispiel: {"ja" if mit_beispiel else "nein"}.', flush=True)
    if prompt_datei:
        prompt_datei.write_text(prompt, encoding='utf-8')
        print(f'Prompt gespeichert: {prompt_datei}', flush=True)
    print('Hinweis: Zeichen sind keine Tokens; daraus lässt sich die Kontextgröße nicht exakt bestimmen.', flush=True)
    anfrage = {'model': modell, 'stream': False, 'think': False, 'format': SCHEMA,
               'messages': [{'role': 'user', 'content': prompt}],
               'options': {'temperature': 0}}
    if kontext is not None:
        anfrage['options']['num_ctx'] = kontext
    print('Ollama erstellt den Importplan. Das kann auf der CPU einige Minuten dauern.', flush=True)
    for runde in range(korrekturen + 1):
        request = Request('http://127.0.0.1:11434/api/chat',
                          data=json.dumps(anfrage).encode('utf-8'),
                          headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with urlopen(request, timeout=600) as antwort:
                ergebnis = json.load(antwort)
        except HTTPError as fehler:
            details = fehler.read().decode('utf-8', errors='replace')
            raise RuntimeError(f'Ollama meldet HTTP {fehler.code}: {details}') from fehler
        except (URLError, TimeoutError) as fehler:
            raise RuntimeError('Ollama ist nicht erreichbar. Ist Ollama installiert und gestartet?') from fehler
        try:
            inhalt = ergebnis['message']['content']
            plan = json.loads(inhalt)
        except (KeyError, json.JSONDecodeError) as fehler:
            raise ValueError('Ollama hat keinen gültigen JSON-Plan geliefert.') from fehler
        probleme = pruefe_plan(datei, plan)
        try:
            einlesen(datei, plan)
        except (ValueError, KeyError, TypeError, OSError) as fehler:
            probleme.append(f'Einlesen fehlgeschlagen: {fehler}')
        if not probleme or runde == korrekturen:
            return plan
        print(f'Prüfung fand {len(probleme)} Probleme; Ollama korrigiert den Vorschlag (Runde {runde + 1}).', flush=True)
        feedback = '\n'.join(f'- {problem}' for problem in probleme)
        anfrage['messages'].extend([
            {'role': 'assistant', 'content': inhalt},
            {'role': 'user', 'content': 'Korrigiere den vollständigen JSON-Importplan anhand dieser Prüfhinweise und der ZIELDATEI:\n' + feedback},
        ])


def pruefe_plan(datei, plan):
    """Sammelt unabhängig erkennbare Probleme, ohne eine Auswertung zu starten."""
    fehler = []
    try:
        zeilen = datei.read_text(encoding=plan.get('encoding', 'utf-8-sig')).splitlines()
        kopf = plan['column_names']
        if not isinstance(kopf, int) or not 1 <= kopf <= len(zeilen):
            return ['Tabellenkopf liegt außerhalb der Datei.']
        spalten = next(csv.reader([zeilen[kopf - 1]], delimiter=plan['delimiter']))
        spalten = [re.sub(r'\s*\[[^\[\]]+\]\s*$', '', spalte).strip() for spalte in spalten]
        einheiten = plan.get('units', 0)
        if einheiten and einheiten != kopf:
            if not isinstance(einheiten, int) or not 1 <= einheiten <= len(zeilen):
                fehler.append('Einheitenzeile liegt außerhalb der Datei.')
            else:
                felder = next(csv.reader([zeilen[einheiten - 1]], delimiter=plan['delimiter']))
                if len(felder) != len(spalten):
                    fehler.append(f'Einheitenzeile hat {len(felder)} Felder, Tabellenkopf hat {len(spalten)}.')
                if not kopf < einheiten < plan['measurement']:
                    fehler.append('Einheitenzeile liegt nicht zwischen Tabellenkopf und Messbeginn.')
        for zeit, kanaele in plan['kanaele'].items():
            if zeit not in spalten:
                fehler.append(f'Zeitspalte fehlt im Tabellenkopf: {zeit}')
            for kanal in kanaele:
                if kanal not in spalten:
                    fehler.append(f'Messspalte fehlt im Tabellenkopf: {kanal}')
                if kanal == zeit:
                    fehler.append(f'Zeitspalte ist zugleich Messkanal: {zeit}')
        for titel, gruppe in plan['plot_gruppen'].items():
            zeit = gruppe['zeitspalte']
            if zeit not in plan['kanaele']:
                fehler.append(f'Plot {titel}: Zeitspalte {zeit} ist nicht zugeordnet.')
            for kanal in gruppe['kanaele']:
                if kanal not in plan['kanaele'].get(zeit, []):
                    fehler.append(f'Plot {titel}: Kanal {kanal} gehört nicht zu {zeit}.')
    except (OSError, UnicodeError, KeyError, TypeError, ValueError, csv.Error) as problem:
        fehler.append(f'Plan konnte nicht vollständig geprüft werden: {problem}')
    return fehler


def main():
    parser = argparse.ArgumentParser(description='Ollama-Importplan mit dem Tank-Handplan vergleichen')
    parser.add_argument('--modell', default=MODELL, help=f'Ollama-Modell (Standard: {MODELL})')
    parser.add_argument('--datei', type=Path, default=BASIS / 'data' / 'Tankbefuellung_A-017.csv')
    parser.add_argument('--speichern', type=Path, help='Vorschlag als JSON-Datei speichern')
    parser.add_argument('--zeilen', type=int, default=200, help='Maximale Zeilenzahl (Standard: 200)')
    parser.add_argument('--zeichen', type=int, default=30000, help='Maximale Zeichenzahl (Standard: 30000)')
    parser.add_argument('--ohne-beispiel', action='store_true', help='Tankbeispiel im Prompt weglassen')
    parser.add_argument('--prompt-speichern', type=Path, help='Gesendeten Prompt als Textdatei speichern')
    parser.add_argument('--korrekturen', type=int, default=0, help='Anzahl automatischer Korrekturrunden (Standard: 0)')
    parser.add_argument('--kontext', type=int, help='Ollama-Kontextfenster in Tokens, z. B. 8192')
    args = parser.parse_args()
    if args.zeilen < 1 or args.zeichen < 1 or args.korrekturen < 0 or (args.kontext is not None and args.kontext < 1):
        parser.error('--zeilen, --zeichen und --kontext müssen größer als 0 sein; --korrekturen darf nicht negativ sein')
    try:
        plan = vorschlagen(args.datei, args.modell, args.zeilen, args.zeichen,
                           not args.ohne_beispiel, args.prompt_speichern, args.korrekturen, args.kontext)
        print('\nVorgeschlagener Importplan:')
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        vergleich = {'Tankbefuellung_A-017.csv': TANK, 'Pumpenkennlinie_H-04.tsv': PUMPE}.get(args.datei.name)
        print('\nVergleich mit dem Handplan:' if vergleich else '\nKein Handplan für diese Datei hinterlegt.')
        for key in vergleich or {}:
            status = 'gleich' if plan.get(key) == vergleich[key] else 'abweichend'
            print(f'  {key}: {status}')
            if status == 'abweichend':
                print(f'    Handplan: {vergleich[key]!r}')
                print(f'    Vorschlag: {plan.get(key)!r}')
        probleme = pruefe_plan(args.datei, plan)
        print('\nPrüfung der Zuordnungen:')
        for problem in probleme:
            print(f'  - {problem}')
        if not probleme:
            print('  Keine der geprüften Auffälligkeiten gefunden.')
        try:
            einlesen(args.datei, plan)
            print('\nTechnische Prüfung: Datei konnte mit dem Vorschlag eingelesen werden.')
            print('Bitte Zeitzuordnungen und Plot-Gruppen trotzdem fachlich prüfen.')
        except (ValueError, KeyError, TypeError, OSError) as fehler:
            print(f'\nTechnische Prüfung fehlgeschlagen: {fehler}')
        if args.speichern:
            args.speichern.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(f'Vorschlag gespeichert: {args.speichern}')
    except (OSError, RuntimeError, ValueError) as fehler:
        parser.exit(1, f'Fehler: {fehler}\n')


if __name__ == '__main__':
    main()
