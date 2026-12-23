# Anleitung: Overlay-Prototyp in Le Mans Ultimate ausprobieren

Ab Version 0.3.0 zeigt `Boxenfunk.exe` die ersten Overlays live über LMU:
**Standings, Relative, Delta, Inputs, VE & Sprit, Sprit-Rechner und Flaggen**. Inzwischen gibt es
mehr Widgets, eigene Einstellungen je Widget und Unterstützung für iRacing (siehe unten).

## Einmalig vorbereiten

1. Auf der [Release-Seite](https://github.com/robertus01187/boxenfunk/releases/latest) die Datei
   **`Boxenfunk.exe`** herunterladen und in deinen Boxenfunk-Ordner legen (z. B. `C:\Boxenfunk\`).
2. Herstellerlogos (optional): den Ordner **`Boxenfunk-Logos`** (bekommst du im Projekt-Chat als ZIP)
   direkt neben die exe legen. Ohne Logos stehen dort Kürzel wie „POR“ oder „BMW“.
3. In LMU muss **„Enable Plugins“** an sein (wie beim Recorder, siehe `anleitung-aufnahme.md`).
4. In LMU unter **Einstellungen → Grafik → Anzeigemodus** „**Rahmenloses Fenster**“ (Borderless)
   wählen. Im echten Vollbild liegen die Overlays hinter dem Spiel.

## Ausprobieren

1. `Boxenfunk.exe` starten (Windows-Warnung: „Weitere Informationen“ → „Trotzdem ausführen“).
   Es öffnet sich das Startfenster (ab 0.8.0): links die Seitenleiste mit den Bereichen
   **Widgets**, **Voreinstellungen** und **Einstellungen**, unten der Spielstatus und der Knopf
   **„Overlay verschieben“**.
2. LMU starten und auf die Strecke fahren. Sobald du im Auto sitzt, erscheinen die Overlays und
   links unten steht „LMU läuft“.
3. **Verschieben:** **„Overlay verschieben“** klicken oder im Spiel **Strg+F10** drücken. Die
   Overlays bekommen einen gelben gestrichelten Rahmen und lassen sich mit der Maus ziehen. Danach
   **„Fertig – Positionen festsetzen“** klicken oder nochmal Strg+F10. Die Positionen werden gespeichert.
   **F10** blendet alle Overlays aus und wieder ein.
4. **Größe:** Im Verschiebe-Modus an der gelben Ecke unten rechts eines Widgets ziehen: alles wird gleichmäßig größer. An einer Kante (links, rechts, oben, unten) ziehen macht das Widget nur breiter oder höher; wird es zu eng, blendet es Teile aus. Jedes Widget merkt sich Größe und Form.
5. **Widgets:** Jedes Widget hat eine Kachel mit kleiner Vorschau. Der grüne Schalter macht es in der
   gerade aktiven Voreinstellung an oder aus. Die Buchstaben **T Q R Z** (Training, Quali, Rennen,
   Zuschauen) zeigen, in welchen Situationen das Widget sichtbar ist; ein Klick schaltet um.
   **„Bearbeiten“** öffnet die Einstellungen des Widgets.
6. **Voreinstellungen:** Training, Quali, Rennen und Zuschauen haben je eigene Widgets, Positionen
   und Größen. „Automatisch“ nimmt die passende. Zum Einrichten auf der Seite „Voreinstellungen“ bei
   einer Situation **„Bearbeiten“** drücken (oder oben auf der Seite Widgets auswählen), dann
   verschieben und an/aus schalten; danach **„Wieder automatisch wählen“**.
7. **Bearbeiten (ab 0.8.3):** Oben links wählst du, für welches Spiel (LMU oder iRacing) du
   einstellst, darunter die Spielsituation (Training, Quali, Rennen, Wiederholung, Garage,
   Zuschauen). Jede Kombination hat eigene Einstellungen; „In dieser Situation zeigen“ blendet das
   Widget dort ganz aus. „Für alle Situationen“ übernimmt die Einstellungen in alle Situationen
   des Spiels, „↺“ stellt sie zurück. In der Mitte die Reiter (Allgemein, Kopfzeile, …), darunter
   die Einstellungen und unten eine Vorschau mit Beispieldaten. Bausteine: mit der Maus in die
   Reihe „Im Widget“ ziehen oder zurück in die Ablage, Doppelklick schaltet ein/aus. Durchgestrichen
   = gibt es im gewählten Spiel nicht.
   **Spaltenbreiten der Standings:** „Overlay verschieben“ drücken, dann oben rechts am
   Standings-Widget auf den Bleistift klicken. Jede Spalte bekommt eine gestrichelte Linie am
   rechten Rand; die Linie mit gedrückter Maustaste ziehen. Schmaler als der Inhalt geht nicht (die
   Linie wird dann rot). „Spaltenbreiten zurücksetzen“ steht unter Bearbeiten.
8. **Einstellungen:** **Style** für alle Overlays, Auswahl per Klick auf
   das Bild (Langstrecke, Türkis, Boxenfunk = Standard, Stream), **Beim Zuschauen folgen** (welchem Auto die Overlays folgen, wenn ein Teamkollege
   fährt), **Aufnahme**, **Nach Update suchen**, **Logo-Ordner**, automatische Update-Suche und
   **Mit Windows starten** (Boxenfunk startet dann unsichtbar, nur
   als Symbol neben der Uhr; Klick darauf öffnet das Fenster).
9. **Zuschauen:** Fährt ein Teamkollege, folgen Standings, Relative, VE und Flaggen automatisch dem Auto, in dem du zuletzt gesessen hast. Delta, Inputs, Sprit-Rechner und Reifen sind dann aus, weil LMU diese Werte beim Zuschauen nicht liefert.
10. **Beenden:** Startfenster schließen.

## Renningenieur (ab 0.11.0)

Im Startfenster unten links auf **„Renningenieur“** klicken, ein Rennen auswählen und **„Seite
öffnen“** drücken. Eine lange Aufnahme (8 Stunden) braucht ungefähr eine Minute, dann öffnet sich die
Seite im Browser. Sie zeigt Stints und Fahrer, Rundenzeiten, Verbrauch, Boxenstopps, Platz im
Rennverlauf und Varianten für den Rest. Sie wird neben der Aufnahme gespeichert. Mit „Andere
Aufnahme …“ geht auch die Aufnahme eines Teamkollegen. Läuft gerade ein Rennen, steht es ganz oben
in der Liste; die Seite zeigt dann den Stand von eben.

## Wenn etwas nicht stimmt (ab 0.11.0)

- Widget verschwunden: Einstellungen → **„Widget-Positionen zurücksetzen“**.
- Etwas geht nicht: Einstellungen → **„Fehlerprotokoll öffnen“** und mir die Datei schicken.

## Neue Version holen

Ab Version 0.3.1 gibt es im Boxenfunk-Fenster den Knopf **„Nach Update suchen“**. Er lädt die
neueste Boxenfunk.exe, tauscht sie aus und startet Boxenfunk neu. Deine Einstellungen (Positionen,
Größe, Auswahl) bleiben erhalten. Gibt es eine neue Version, steht das schon beim Start auf dem Knopf.

## Beim Testen mitschreiben lassen

Drück beim Testen im Boxenfunk-Fenster auf **„● Aufnahme starten“** (ab Version 0.3.2; vorher den
Boxenfunk-LMU-Recorder zusätzlich starten) und danach auf **„■ Aufnahme beenden“**. Mit
**„Aufnahmen-Ordner öffnen“** kommst du direkt zu den Dateien; schick mir alle Dateien der Aufnahme.
Ich kann dann genau nachspielen, was die Overlays gezeigt haben, und automatisch mit den Werten des
Spiels vergleichen. Siehst du etwas Falsches, merk dir grob die Uhrzeit oder mach ein Bildschirmfoto.

## Was die Widgets zeigen

- **Standings:** je Klasse die Spitze, in deiner Klasse zusätzlich die Autos um dich herum.
  Spalten: Klassenplatz, gewonnene/verlorene Plätze seit dem Start, Startnummer, Fahrer, Marke,
  Abstand zur Klassenspitze (GAP), zum Auto davor (INT), letzte Runde (lila Strich = schnellste der
  Klasse, grün = eigene Bestzeit), Reifen, VE in %, Box-Status (BOX = Stopp angefordert, PIT = in der
  Box, sonst Runden seit dem letzten Stopp), Anzahl Stopps, Trend: Rundenzeit-Unterschied der letzten
  3 Runden zu dir (grün = du warst schneller, nur deine Klasse). Mit „Live-Positionen“ tauschen die
  Plätze im Rennen sofort, wenn ein Auto auf der Strecke vorbei ist.
- **Relative:** die 3 Autos vor und hinter dir auf der Strecke, Abstand in Sekunden. Rot = liegt
  Runden vor dir, blau = liegt Runden hinter dir (überrundet), weiß = gleiche Runde.
- **Delta:** Abstand zu deiner Vergleichsrunde (eigene Bestzeit, letzte Runde, Stint, Beste im Feld
  oder optimale Runde aus deinen besten Sektoren), Pfeil = gewinnst/verlierst du gerade, drei Striche
  = Sektoren der laufenden Runde (grün schneller, rot langsamer), darunter die geschätzte Rundenzeit.
- **Inputs:** Gas (grün) und Bremse (rot, gelb wenn ABS eingreift) der letzten 8 Sekunden, Balken,
  Gang, Tempo, Lenkrad. LED-Leisten links (linke Räder) und rechts (rechte Räder), oben vorne,
  unten hinten: rot = Rad blockiert, lila = Rad dreht durch (nur LMU). ABS lässt alle LEDs gelb
  flackern, TC blau. **Schaltblitze** (Bearbeiten → Reiter „Schaltblitze“ → „Schaltblitze zeigen“):
  LED-Reihe oben, grün → gelb → rot mit der Drehzahl, blinkt am Schaltpunkt, blau beim
  Tempobegrenzer.
- **Wetter** (ab 0.9.0, erst aus): Himmel, Grip, Luft- und Streckentemperatur, Nässe; in iRacing
  dazu Luftfeuchte und Wind mit Kompass.
- **Circle of Doom** (ab 0.10.0, erst aus): Platz nach einem Boxenstopp genau jetzt. Kreis = eine
  Runde der Strecke, weißer Punkt = du, gestrichelt = du nach dem Stopp. Anzeige „Kreis + Liste“,
  „Nur Kreis“ oder „Nur Liste“. Den Boxenverlust lernt Boxenfunk bei deinen Stopps (bis dahin
  steht unten „Startwert“), oder du trägst unter „Rechnung“ einen eigenen Wert ein.
- **Strategie** (ab 0.11.0, erst aus): Zeitleiste aller Stints (gestreift = geplant), nächster Stopp
  als Rundenfenster, Standzeit mit Tanken/Reifen/Fahrer, Platz nach dem Stopp, Fahrzeit je Fahrer
  und übrige Stopps. Lernt die Zeiten aus euren Stopps und braucht ein paar Runden.
- **Stream-Look:** Einstellungen → „Stream-Look übernehmen“. Ein Klick stellt alles wie im
  Stream-Bild ein (Style „Stream“, Kopfzeilen, Lizenz, Schaltblitze, Wetter, Anordnung).
  Einzeln geht es auch: Style „Stream“, Standings → Bearbeiten → Kopfzeile 2 usw.
- **VE & Sprit:** Stand und Restrunden (Durchschnitt der letzten 5 sauberen Runden), der knappere
  Wert gelb markiert. Kasten „+1 Runde“: wie viel du pro Runde verbrauchen darfst, um eine Runde
  länger zu fahren, und wie viel du dafür sparen musst.
- **Sprit-Rechner:** Oben Liter im Tank, Tankbalken (weißer Strich = so viel bräuchtest du ab jetzt
  bis ins Ziel) und gefahrene / ungefähr gesamte Runden. Darunter vier Zeilen mit je einem
  Verbrauch: **Ø** (Schnitt der letzten 5 sauberen Runden), **QUALI** (Verbrauch deiner schnellsten
  Runde = volles Tempo), **LAST** (letzte Runde) und **-1 LAP** (Ø, aber eine Runde weniger bis ins
  Ziel). Je Zeile: Verbrauch pro Runde, Runden, die der Tank noch reicht, wie viel du nachtanken
  musst und was im Ziel übrig bleibt, wenn du die BOX-Menge tankst (rot = fehlt). **BOX** = Ø-Bedarf
  auf ganze Liter aufgerundet; Haken = passt in einen Stopp, rotes Ausrufezeichen = Tank zu klein.
  Beim Zuschauen aus (LMU liefert dann keinen Sprit).

## iRacing (ab 0.8.3)

Boxenfunk erkennt selbst, ob LMU oder iRacing läuft, und zeigt die Overlays für das Spiel, das
gerade läuft. Du musst nichts umstellen. Im Startfenster steht oben „iRacing läuft“ bzw.
„LMU läuft“.

1. In iRacing unter **Optionen → Grafik** „**Rahmenloses Fenster**“ (Windowed Fullscreen /
   Borderless) wählen, sonst liegen die Overlays hinter dem Spiel.
2. `Boxenfunk.exe` starten, dann iRacing. Die Overlays erscheinen, sobald du in einer Session bist.
3. Der Knopf „Aufnahme starten“ nimmt das Spiel auf, das gerade läuft (iRacing-Aufnahmen landen im
   Ordner `Boxenfunk-Aufnahmen-iRacing`).

Was in iRacing geht (mit deinen Aufnahmen aus Long Beach geprüft):

- **Standings, Relative, Delta, Inputs, Flaggen:** wie in LMU. Abstände im Relative rechnet
  Boxenfunk so wie iRacing selbst (geschätzte Zeit jedes Autos seit Start/Ziel).
- **Sprit, Sprit-Rechner:** Verbrauch pro Runde, Runden bis leer, Sprit am Ende. Geprüft im Rennen
  ohne Boxenstopp (≈ 1,96 l pro Runde im Porsche Cup).
- **Noch ungetestet (kein Boxenstopp in den Aufnahmen):** Boxenstopps zählen, „Nachtanken bis zum
  Ende“, Stint-Runden nach einem Stopp, Teamrennen mit Fahrerwechsel (Zuschauen beim Teamauto).
  Bitte bei einem Rennen mit Stopp einmal die Aufnahme mitlaufen lassen.

Was iRacing nicht liefert und deshalb fehlt: **VE** (gibt es nur in LMU), **Reifen** (iRacing
misst Temperatur und Abnutzung nur beim Boxenstopp, nicht während der Fahrt, das Reifen-Widget
bleibt deshalb leer), Bremsen-Temperatur, „Box angefordert“, Traktionskontrolle aktiv.

## Was ich wissen möchte

- Erscheinen die Overlays über LMU und bleibt das Spiel flüssig?
- Klickt man im Rennen durch die Overlays hindurch (Maus ins Spiel)?
- Stimmen Plätze und Abstände ungefähr mit der Anzeige im Spiel oder TinyPedal überein?
- Was stört am Aussehen oder fehlt dir zuerst?

## Für die Entwicklung (nicht nötig zum Ausprobieren)

Ohne Spiel lässt sich eine Aufnahme abspielen:
`Boxenfunk.exe --abspielen <Aufnahme-Ordner> --ab-rennen --tempo 4`
