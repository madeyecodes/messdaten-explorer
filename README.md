# KI-gestützte Messdatenauswertung

Dieses Kursprojekt untersucht, wie eine lokale KI beim Einlesen unterschiedlich aufgebauter Messdateien helfen kann. Ein Ollama-Modell schlägt einen Importplan vor; Python prüft ihn und erstellt daraus einen interaktiven HTML-Bericht.

**Projektstand:** Der Ablauf ist ein Prototyp. Die KI kann falsche oder unvollständige Pläne erzeugen. Eine erfolgreiche technische Prüfung bestätigt nicht, dass Zeitachsen und Messkanäle fachlich richtig zugeordnet sind. Der KI-Test und die Berichtserstellung sind derzeit zwei getrennte Schritte.

## Voraussetzungen

- Python 3.13 oder eine kompatible Version
- Die Python-Pakete aus `requirements.txt` (pandas, NumPy und Matplotlib)
- Für KI-Vorschläge: eine laufende Ollama-Installation und ein lokal heruntergeladenes Modell, z. B. `qwen3.5:9b`

Unter Windows im Projektordner eine virtuelle Umgebung einrichten:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Ollama installieren und das Modell laden. Für `qwen3.5:9b` sind ausreichend Arbeitsspeicher und mehrere GB Speicherplatz notwendig; auf einer CPU kann die Verarbeitung einige Minuten dauern.

```powershell
ollama pull qwen3.5:9b
ollama list
```

## KI-Importplan erstellen

Um einen Importplan für die mitgelieferte Messdatei von Ollama vorschlagen zu lassen:

```powershell
python .\ollama_plan_test.py --datei data/220104-140954_Converted.csv --modell qwen3.5:9b --zeilen 37 --ohne-beispiel --korrekturen 2 --kontext 8192 --speichern ausgabe/neuer_plan.json
```

Den Vorschlag und die Prüfausgabe kontrollieren. Danach kann er mit `bericht.py` verwendet werden. `--ohne-beispiel` ist wichtig, da das standardmäßige Tankbeispiel nicht Teil dieses Repositories ist. Der Test liest Dateiausschnitte derzeit als UTF-8. `--speichern` und `bericht.py` können vorhandene Dateien gleichen Namens überschreiben.

## Messdaten

Die Datei `data/220104-140954_Converted.csv` und der zugehörige Plan `ausgabe/mein_plan.json` sind als Beispiel vorgesehen. Der fertige Bericht `ausgabe/220104-140954_Converted.html` kann im Browser geöffnet werden. Mit dem Plan lässt sich ohne KI-Aufruf ein weiterer Bericht erstellen:

```powershell
python .\bericht.py --datei data/220104-140954_Converted.csv --plan ausgabe/mein_plan.json --ausgabe ausgabe/neuer_bericht.html
```

Der gespeicherte Plan konnte technisch eingelesen werden. Die Zeitzuordnung und insbesondere die Behandlung der zusätzlichen `ms`-Spalte müssen weiterhin fachlich geprüft werden. KI-Vorschläge können sich zwischen den Läufen unterscheiden.

Weitere eigene Dateien lokal im Ordner `data/` ablegen und den jeweiligen Pfad beim Aufruf angeben. Weitere Messdateien sowie neu erzeugte Berichte und Pläne werden durch `.gitignore` nicht automatisch in Git aufgenommen. Der mitgelieferte HTML-Bericht enthält die Messdaten und die Explorer-Vorlage eigene kleine Beispieldaten; diese Inhalte vor einer Veröffentlichung prüfen.

Der Ordner `ausgabe/` ist für erzeugte Berichte und Pläne vorgesehen. Modelle werden von Ollama separat verwaltet und gehören nicht in dieses Repository.

## Projektübersicht

| Datei oder Ordner | Aufgabe |
| --- | --- |
| `ollama_plan_test.py` | Vorschlag und technische Prüfung des KI-Importplans |
| `messdaten.py` | Messdaten einlesen und Zeitachsen verarbeiten |
| `importplaene.py` | Handpläne für lokale Tank- und Pumpenbeispiele |
| `bericht.py` | Interaktiven HTML-Bericht erstellen |
| `Messdaten-Explorer/Messdaten-Explorer.html` | Fertige HTML-Vorlage für den Explorer |
| `ausgabe/mein_plan.json` | Technisch geprüfter Importplan für die Messdatei |
| `ausgabe/220104-140954_Converted.html` | Fertiger Bericht für die Messdatei |
| `tests/` | Automatische Prüfungen |

Ältere Auswertungswege und lokale Messdaten können im Ordner `archiv/` beziehungsweise `data/` liegen; sie werden nicht automatisch veröffentlicht.

## Tests

```powershell
python -m unittest discover -s tests -v
```

Tests für optionale lokale Messdateien, archivierte Skripte und den Explorer-Quellcode werden übersprungen, wenn diese nicht vorhanden sind.
