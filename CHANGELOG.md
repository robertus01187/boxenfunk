# Changelog

Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionierung nach SemVer.

## [0.12.0] – 2026-12-23
### Geändert
- **Alle vier Styles überarbeitet und vervollständigt.** Sie heißen jetzt nach ihrem Aussehen:
  **Langstrecke** (design_1), **Türkis** (design_2), **Boxenfunk** (design_3, Standard) und
  **Stream** (design_4). Die gespeicherte Auswahl bleibt. Jeder Style legt nun alle Farben,
  Rundungen, Balken und Fahrerfarben fest; vorher blieben in Strategie, Circle of Doom, Reifen und
  Sprit-Rechner feste Farben stehen.
- Klassenfarben laufen weich in die Zeilen von Standings und Relative, die eigene Zeile hebt sich
  klarer ab, Ziffern sind gleich breit und springen beim Wechseln nicht mehr.
- Style-Auswahl in den Einstellungen mit **Bildern** statt einer Liste.
- Strategie: Fahrerfarben, Boxenfenster und Jetzt-Strich folgen dem Style, solange keine eigene
  Farbe gewählt ist.

### Behoben
- Relative zeigte in manchen Größen nur 5 statt 7 Autos und unten eine leere Fläche.
- Überlappende Texte in VE & Sprit und Sprit-Rechner, abgeschnittenes Lenkrad im Inputs-Widget,
  lange Fahrernamen im Relative laufen weich aus statt ins Logo.
- Kachel „Wetter“ im Startfenster hatte kein Vorschaubild.

## [0.11.0] – 2026-12-22
### Hinzugefügt
- **Renningenieur** (Knopf im Startfenster, nach dem Entwurf): wertet ein Rennen als Seite im
  Browser aus. Stints und Fahrer, Rundenzeiten im Verlauf, VE/Sprit je Stint, Zeit in der Box,
  Platz in der Klasse mit Stopps der direkten Gegner, Wetter, Varianten für den Rest des Rennens,
  automatische Hinweise und eigene Notizen. Aus jeder Aufnahme (LMU und iRacing) oder mit dem
  Stand des laufenden Rennens. Die Seite liegt nur auf dem eigenen PC und lädt nichts nach.
- Neues Widget **Strategie** (nach dem Entwurf): Zeitleiste mit gefahrenen und geplanten Stints,
  nächster Stopp als Rundenfenster, Standzeit mit Tanken/Reifen/Fahrer, Platz nach dem Stopp,
  Fahrzeiten je Fahrer, übrige Stopps mit Spar-Tipp. Erst aus, im Startfenster einschalten.
  Geprüft mit der 8h-Aufnahme: Stopps höchstens eine Runde neben den tatsächlichen.
- **Symbol neben der Uhr** (Fenster öffnen, Overlays ein/aus, Beenden). „Mit Windows starten“
  startet jetzt unsichtbar dorthin.
- Knöpfe „Widget-Positionen zurücksetzen“ und „Fehlerprotokoll öffnen“ in den Einstellungen.

### Behoben
- Das Fenster konnte einfrieren, solange kein Spiel lief (Abfrage von iRacing wartete zu lange).
- Boxenfunk läuft nur noch einmal; ein zweiter Start holt das offene Fenster nach vorn.
- Beschädigte Einstellungsdatei: die letzte gute Fassung wird geladen, statt alles zu verlieren.
- Widgets außerhalb des Bildschirms (z. B. zweiter Monitor abgesteckt) erscheinen wieder sichtbar.
- Ein Fehler in einem Widget hält die anderen nicht mehr an und steht im Fehlerprotokoll.
- VE: Klassen ohne VE zeigen kein falsches „0 %“ mehr. Relative: rot/blau (Runden vor/hinter dir)
  nur noch im Rennen, wie TinyPedal.

## [0.10.0] – 2026-12-05
### Hinzugefügt
- Neues Widget **Circle of Doom** (nach dem Entwurf): Wo komme ich raus, wenn ich jetzt an die
  Box fahre? Oben der Platz nach dem Stopp (Klasse und gesamt, „evtl.“ mit Bereich wegen
  Unsicherheit), darunter der Kreis (eine Runde der Strecke: weißer Punkt = du jetzt,
  gestrichelt = du nach dem Stopp, roter Bogen = Zeit, die der Stopp kostet, gelb = Unsicherheit)
  und/oder die Liste der Autos direkt davor und dahinter mit Abstand in Sekunden. Anzeige wählbar:
  **Kreis + Liste, nur Kreis, nur Liste**. Erst aus, im Startfenster einschalten.
- Einstellfenster wie im Entwurf mit den Reitern „Allgemein“ (Anzeige, Nachbarn, andere Klassen,
  Größe, Breite, Deckkraft) und „Rechnung“ (Boxenverlust gelernt oder eigener Wert, Tanken bis,
  Aus Boxenmenü übernehmen, Reifen- und Fahrerwechsel mit grünem „auto“, Unsicherheit).
- Boxenverlust wird bei jedem eigenen Stopp gelernt (Durchfahrt der Boxengasse, Zeit für einen
  vollen Tank, Reifenwechsel), je Strecke in `boxenverlust.json` neben den Einstellungen. Rechenweg
  nach TinyPedal (Boxenausfahrt-Vorhersage der Streckenkarte). Geprüft mit der 8h-Aufnahme aus
  Bahrain: Standzeit 40,8 s, Durchfahrt 21,9 s gemessen; vorhergesagt P14, tatsächlich P14.
- LMU: Standzeit aus dem Boxenmenü über die Schnittstelle des Spiels (wie TinyPedal
  `/rest/strategy/pitstop-estimate`). iRacing: Tankmenge und Reifenwechsel aus dem Boxenmenü
  (`PitSvFuel`, `PitSvFlags`); den Fahrerwechsel verrät iRacing nicht.

## [0.9.0] – 2026-11-29
### Hinzugefügt
- Neuer Style **design_4** nach Roberts Stream-Bild: fast schwarze, leicht durchsichtige Zeilen,
  helle Platz-Spalte links, eigene Zeile hellgrau, weiße fette Schrift (Inter), graue Nummern.
- Inputs: **Schaltblitze** (Reiter „Schaltblitze“, an/aus). LED-Reihe über den Inputs, füllt
  sich mit der Drehzahl von grün über gelb und orange nach rot, Farben und Abstufung wie im
  Stream-Bild. Von außen zur Mitte (beide Seiten) oder von links nach rechts, 6/8/10/12 LEDs,
  Blinken am Schaltpunkt (nicht im höchsten Gang) und beim Boxen-Tempobegrenzer. Rechenweg wie
  TinyPedal „RPM LED“ (84 % bis 96 % der Höchstdrehzahl); in iRacing auf Wunsch genau wie die
  Schaltlichter des Autos. LMU und iRacing.
- Neues Widget **Wetter**: Himmel (klar … Gewitter), Grip, Luft- und Streckentemperatur, Nässe,
  dazu nur in iRacing Luftfeuchte und Wind mit Kompass. Erst aus, im Startfenster einschalten.
- Standings: zweite Kopfzeile, Ausrichtung „über die ganze Breite verteilt“, neue Bausteine
  Klasse, SoF, Runde x/y, Feuchte, Grip, Wind, Himmel, Uhrzeit; Incidents „2x/17“ in iRacing;
  neue Spalte „Lizenz“ (Kästchen mit Lizenz und iRating, nur iRacing).
- Relative: Kopfzeile über die ganze Breite verteilt, Lizenz + iRating, dieselben neuen Bausteine.
- Einstellungen: Knopf **„Stream-Look übernehmen“**. Ein Klick richtet alles wie im Stream-Bild
  ein: Style design_4, Kopfzeilen und Spalten von Standings und Relative, Lizenz, Schaltblitze
  und Wetter an und angeordnet wie im Bild. Für LMU und iRacing, alle Situationen außer
  Garage; andere Einstellungen bleiben.

## [0.8.5] – 2026-11-29
### Hinzugefügt
- Schriften Rajdhani, Titillium und Barlow Cond. für jedes Widget wählbar, dazu „Schmal“
  (Buchstaben enger zusammen), wie im Standings-Muster.
- Flaggen: Im Einstellfenster unter der Vorschau „Simulation“ mit einem Knopf je Flagge zum An- und
  Ausschalten und „▶ Ablauf“, der eine Runde mit Grün, Gelb, Blau, Box, letzter Runde und Ziel
  durchspielt.
- Standings: „Live-Positionen“ (Reiter Allgemein). Im Rennen tauschen zwei Autos sofort, wenn das
  hintere auf der Strecke vorbei ist, statt erst am nächsten Messpunkt des Spiels.
- Delta: Vergleich mit „Beste im Feld“ (schnellste Runde deiner Klasse, seit Boxenfunk läuft) und
  „Optimale Runde“ (deine besten Sektoren zusammengesetzt, wie TinyPedal). Neu „Sektoren“: drei
  Striche zeigen, in welchem Sektor der laufenden Runde du schneller (grün) oder langsamer (rot)
  warst. Sektorgrenzen kommen in LMU vom Spiel, in iRacing sind es Drittel der Strecke.
- Inputs: LED-Leisten wie im Entwurf links (linke Räder) und rechts (rechte Räder), oben vorne,
  unten hinten. Rot = Rad blockiert, lila = Rad dreht durch (Rechenweg wie TinyPedal, aus der
  Raddrehzahl), mit Empfindlichkeit, jede Anzeige einzeln abschaltbar. ABS lässt alle LEDs gelb
  flackern, TC blau. Nur LMU: iRacing meldet keine Raddrehzahlen.
- LMU-Recorder nimmt die Raddrehzahl des eigenen Autos mit auf.
### Behoben
- iRacing: Delta sprang nach der Ziellinie für einige Sekunden auf große Werte, weil iRacing die
  Runde etwas früher weiterzählt, als die Rundenzeit neu beginnt.
- Einstellfenster: Reiter mit vielen Einstellungen werden nicht mehr rechts abgeschnitten.

## [0.8.4] – 2026-11-29
### Geändert
- Sprit-Rechner passt jetzt optisch zu den anderen Widgets und folgt den drei Styles:
  Hintergrund und Zeilen in den Farben des Styles (wie VE & Sprit und Standings), Tankbalken
  orange wie „Sprit“ im Widget VE & Sprit, Zahlen und Einheiten in derselben Art. Zeilen-
  Kennzeichen wie die Klassen-Köpfe der Standings: design_1 kleines Quadrat, design_2 Name in
  Farbe, design_3 Streifen. Die Farbe für „Nachtanken“ kommt aus dem Style, solange in den
  Einstellungen keine eigene gewählt ist.

## [0.8.3] – 2026-11-29
### Hinzugefügt
- iRacing: Die Overlays laufen jetzt auch mit iRacing (Spiel wird automatisch erkannt, auch
  Aufnahmen aus dem iRacing-Recorder lassen sich abspielen). Was iRacing nicht liefert (VE,
  „Box angefordert“, Reifentemperaturen während der Fahrt, TC), bleibt dort weg.
- Einstellfenster genau nach den gemeinsamen Entwürfen: oben „Voreinstellung für LMU | iRacing“
  und die Spielsituation (Training, Quali, Rennen, Wiederholung, Garage, Zuschauen) mit
  „In dieser Situation zeigen“, darunter die Reiter als Knopfleiste, die Einstellungen in einem
  Kasten in Spalten (Knopfleisten wie XS S M L, Kästchen, Regler) und unten die große Vorschau
  (Standings und Relative mit Quali | Rennen | Animation). Was es im gewählten Spiel nicht gibt,
  ist durchgestrichen. Größe (XS–L) und Breite jetzt auch im Fenster einstellbar.
- Einstellungen je Spiel und Situation: Jede Kombination hat eigene Einstellungen, eigene
  Anordnung und eigenes an/aus. „Für alle Situationen“ übernimmt die Einstellungen eines Widgets in
  alle Situationen des Spiels. Bisherige Einstellungen gelten als Start für alle Situationen,
  iRacing startet als Kopie von LMU, in der Garage ist am Anfang alles aus (wie im Entwurf).
- Neue Situationen Wiederholung und Garage (LMU: wie TinyPedal „nicht aktiv“ = nicht in Echtzeit
  und Zündung aus; iRacing: IsReplayPlaying / IsInGarage). Buchstaben W und G auf den Kacheln.
- Seitenleiste: LMU | iRacing umschaltbar.

## [0.8.2] – 2026-11-28
### Geändert
- Bausteine im Einstellfenster jetzt wie im Entwurf geplant per Ziehen und Ablegen: oben die
  gestrichelte Ablage (ausgeblendet), darunter die Reihe „Im Widget“. Bausteine mit der Maus
  umsortieren, in die Ablage ziehen = ausblenden, zurückziehen = einblenden, Doppelklick schaltet
  ein/aus. Gilt für Standings (Kopfzeile, Spalten), Relative (Kopf- und Fußzeile), VE & Sprit,
  Sprit-Rechner (Zeilen) und Flaggen. Vorher war es eine Liste mit Haken.
### Behoben
- Startfenster: die Situations-Buchstaben T/Q/R/Z hatten im ausgeschalteten Zustand eine falsche
  (gelbliche) Farbe.

## [0.8.1] – 2026-11-28
### Hinzugefügt
- Alle Einstellungen aus den Entwürfen, die LMU hergibt, für jedes Widget unter „Bearbeiten“:
  Reiter links, Schalter, Auswahlfelder, Zahlen, Schieberegler, Farben (mit „wie Style“) und
  Bausteinlisten zum An-/Abhaken und Verschieben. Rechts eine Live-Vorschau mit einem
  Beispielrennen, damit man jede Änderung sofort sieht, auch ohne laufendes Spiel. Gespeichert wird
  nur, was vom Standard abweicht; „Alles zurücksetzen“ je Widget. Vorbild TinyPedal
  (`setting/default_widget.py`: show_*-Schalter, Farben, display_order_*).
- Standings: Klassen, Kopfzeile mit Bausteinen, Anzahl Top/um mich/andere Klassen, Abstand,
  Namen, Spalten (neu: Strafen), Box-Anzeige mit Farben, VE-Farben und Grenzen, Zeilenhelligkeit.
- Relative: Anzahl Autos, Autos in der Box, Kopf- und Fußzeile mit Bausteinen, Farben.
- Delta: Vergleich mit Bestzeit, letzter Runde oder Bestzeit im Stint (eigene Aufzeichnung wie
  TinyPedal module_delta), Skala, Richtung, Zahl/Pfeil/Balken, Vergleichszeit, geschätzte Runde.
- Inputs: Zeitfenster, Linien je Pedal, Balken, Gang, Lenkrad (einfach/rund/F1/GT), km/h oder
  mph, Farben, ABS/TC markieren, Drehzahl-LEDs.
- VE & Sprit: Basis, Ziel +1/+2, Schnitt, Bausteine in eigener Reihenfolge, Nachtank-Tabelle,
  Farben und Warnung. Sprit-Rechner: Reserve, Schnitt, Zeilen, BOX-Zeile, Farben.
- Flaggen: Richtung, Aussehen, Einblenden, welche Flaggen, Gelb vor/hinter, nur im Rennen,
  Sprit-Warnung, Dauer der grünen Flagge. Neu: weiße Flagge (letzte Runde).
- Reifen: neue kompakte Ansicht mit Wasser/Öl, Temperatur Lauffläche oder Kern, °C/kPa oder
  °F/psi, Inhalte einzeln, Farben nach Mischung oder eigenen Grenzen.
- Daten: Wasser- und Öltemperatur und Bremsbalance aus LMU.

## [0.8.0] – 2026-11-28
### Hinzugefügt
- Styles zum Ausprobieren: Im Startfenster unter „Einstellungen“ lässt sich der
  Style aller Overlays umschalten, sofort sichtbar und gespeichert. design_1 = schwarz mit
  kräftigen Klassenfarben (Platzfeld in Klassenfarbe, Klassen-Streifen im Relative, eigene Zeile
  mit hellem Rahmen, Schrift Roboto), design_2 = durchsichtig mit Grün-Türkis (Platz in
  Klassenfarbe, Schrift Inter), design_3 = bisheriges Aussehen (Standard). Vorlage sind die
  Entwürfe aus dem Design-Thread. Vorbild TinyPedal: dort gibt es Farbwerte je Widget,
  Klassenfarben in einer eigenen Datei und eine Schrift für alle Widgets; ein Style bündelt das.
- Schriften Roboto und Inter (OFL-Lizenz) mitgeliefert.
- Neues Startfenster nach dem abgenommenen Entwurf (Grundriss A): Seitenleiste mit Spiel
  (LMU; iRacing folgt mit den iRacing-Overlays), Bereichen Widgets / Voreinstellungen /
  Einstellungen, Spielstatus und „Overlay verschieben“. Widgets als Kacheln mit kleiner Vorschau
  im aktiven Style, Schalter an/aus, Situations-Buchstaben T/Q/R/Z (anklickbar) und „Bearbeiten“
  (Standings: Klassen, Namen, Spaltenbreiten, Animation; Relative: Animation; VE & Sprit:
  Nachtanken). Seite Voreinstellungen mit aktiver Situation und „Bearbeiten“. Seite Einstellungen
  mit Style, Zuschauen, Aufnahme, Updates, Logo-Ordner. Alle acht Widgets sind drin.
- Tasten im Spiel (Windows): F10 Overlays aus/ein, Strg+F10 Overlay verschieben.
- „Mit Windows starten“ (Autostart, startet verkleinert) und Schalter für die automatische
  Update-Suche beim Start.

## [0.7.2] – 2026-11-28
### Hinzugefügt
- Neues Widget „Sprit-Rechner“ nach Roberts Vorlage: Liter im Tank, Tankbalken, gefahrene und
  ungefähr gesamte Runden. Zeilen Ø (letzte 5 sauberen Runden), QUALI (schnellste Runde), LAST
  und -1 LAP mit Verbrauch pro Runde, Runden Rest, Nachtanken und Rest im Ziel. Unten die
  BOX-Menge (Bedarf auf ganze Liter aufgerundet) mit Haken, wenn sie in einen Stopp passt.
  Rechenweg wie TinyPedal module_fuel. Beim Zuschauen aus.

## [0.7.1] – 2026-11-28
### Hinzugefügt
- Standings: Spaltenbreiten mit der Maus einstellen. Im Verschiebe-Modus erscheint oben rechts ein
  Bleistift; damit werden die Spalten gestrichelt angezeigt und lassen sich an der Linie breiter
  oder schmaler ziehen. Jede Spalte hat eine Mindestbreite (der Inhalt passt immer noch ganz
  hinein) und eine Höchstbreite. Ohne laufendes Spiel zeigt das Widget Beispielzeilen. Die Breiten
  werden gespeichert („Spaltenbreiten zurücksetzen“ im Boxenfunk-Fenster stellt sie zurück).
  Vorbild TinyPedal: dort sind die Spaltenbreiten feste Zahlen in der Einstellungsdatei.
- Standings: zu lange Namen wahlweise mit abgekürztem Vornamen („M. Mustermann“, wie TinyPedals
  „driver_name_shorten“) oder weich ausgeblendet, bevor die nächste Spalte beginnt.

## [0.7.0] – 2026-11-28
### Hinzugefügt
- Animationen für Positionswechsel in Standings und Relative: Im Boxenfunk-Fenster gibt es
  jetzt den Reiter „Animation“. Je Widget wählbar: „Aus“ (sofort tauschen, wie TinyPedal),
  „Gleiten“ (die Zeilen gleiten an ihren neuen Platz), „Gleiten + Aufleuchten“ (zusätzlich
  kurz grün für gewonnen, rot für verloren) und „Überblenden“. Dazu das Tempo (schnell,
  normal, langsam). Eine kleine Vorschau direkt im Reiter zeigt die Auswahl sofort.
  TinyPedal selbst hat keine solche Animation; Boxenfunk behält dessen feste Zeilenplätze und
  bewegt nur die Anzeige dazwischen. Neue Einstellung „animation“ in prototyp.json.

## [0.6.1] – 2026-11-15
### Behoben
- Overlays erschienen beim Öffnen von Boxenfunk, obwohl LMU gar nicht lief: Boxenfunk las alte
  Reste aus dem Speicher. Jetzt erscheinen die Overlays erst, wenn die Spielzeit in LMU wirklich
  läuft, und verschwinden wieder, wenn sie länger als 10 Sekunden steht (Spiel zu, Pause, Menü).
- Teamauto beim Zuschauen funktionierte live nicht: Ohne eigenes Auto hat Boxenfunk gar nichts
  gelesen. Jetzt liest es auch beim Zuschauen weiter.

## [0.6.0] – 2026-11-15
### Hinzugefügt
- Teamauto beim Zuschauen (Wunsch W-48): Fährt ein Teamkollege, folgen Standings, Relative,
  VE und Flaggen eurem Auto. Boxenfunk merkt sich das Auto, in dem du zuletzt gesessen hast
  (auch über Training, Quali und Rennen und nach einem Neustart). Im Boxenfunk-Fenster lässt
  sich unter „Beim Zuschauen folgen“ auch jedes andere Auto wählen. Vorbild ist TinyPedal (bleibt
  beim zuletzt gefundenen Auto, Auswahl über die Slot-Nummer).
- Delta, Inputs und Reifen sind beim Zuschauen ausgeblendet: LMU liefert diese Werte dann nicht
  (geprüft mit der Aufnahme vom 8h-Rennen Bahrain). Sprit ebenso. VE kommt nur in Schritten von
  0,4 %, deshalb rechnet „Runden Rest“ beim Zuschauen mit dem Schnitt der letzten 5 Runden.
- Voreinstellungen je Situation: Training, Quali, Rennen und Zuschauen (Teamauto) haben jeweils
  eigene Widgets an/aus, Positionen, Größen und Formen. Boxenfunk wechselt automatisch passend zur
  Situation; im Boxenfunk-Fenster lässt sich jede Voreinstellung auch fest auswählen und
  bearbeiten.
- VE & Sprit: „Nachtanken bis zum Ende“ (Rechenweg wie TinyPedal): wie viel du jetzt nachtanken
  müsstest, um ins Ziel zu kommen, einmal genau und einmal mit Sicherheitsrunden (Standard +1).
  Reicht eine Füllung nicht, steht die Zahl der Stopps dabei. Restrunden im Zeitrennen aus der
  Restzeit und dem Schnitt deiner letzten 3 Runden. Einstellbar im Boxenfunk-Fenster
  (an/aus, Sicherheitsrunden 0–5).

## [0.5.0] – 2026-11-15
### Hinzugefügt
- Reifen-Widget (Datenquellen und Farben wie TinyPedal): je Rad Lauffläche links/Mitte/rechts,
  Mittelwert groß, innere Gummischicht, Abnutzung als Ring mit Mischung (S/M/H/W), Druck in kPa
  und Bremstemperatur. Farben je Mischung wie TinyPedal (weich ideal ab 80 °C, mittel ab 90 °C,
  hart ab 100 °C, nass ab 50 °C; blau = kalt, grün = passt, gelb/rot = heiß).
- Widgets strecken: im Verschiebe-Modus an einer Kante ziehen macht das Widget nur breiter oder
  höher, die Ecke unten rechts vergrößert weiter alles gleichmäßig. Jedes Widget hat eine
  Mindestgröße. Wird es eng, fällt zuerst Unwichtiges weg (Delta: geschätzte Runde, dann
  Bestzeit; Inputs: Lenkrad; VE & Sprit: untere Zeilen, dann der Kasten; Reifen: Druck/Bremse,
  dann Ring). Relative zeigt mehr Autos, wenn es höher ist. Der Input-Graph wird breiter/höher.
### Geändert
- Standings: Die kleine Zahl nach dem Boxenstatus heißt jetzt „STINT“ (Runden seit dem letzten
  Stopp). Vorher stand dort „PIT“, das sah aus, als wären alle Autos in der Box.

## [0.4.0] – 2026-11-14
Ab jetzt ist TinyPedal (GPLv3, github.com/TinyPedal/TinyPedal) die Vorlage für Rechenwege und
Funktionen (Roberts Vorgabe).
### Hinzugefügt
- Flaggen-Widget (Rechenweg wie TinyPedal): Gelb mit Abstand in Metern zum nächsten langsamen
  Auto (bis 500 m vor dir, 50 m hinter dir), Gelb für die ganze Strecke, Blau mit der Klasse des
  überrundenden Autos (HYPERCAR, LMP2, LMP3, GT3) und seinem Abstand in Sekunden, VE/Sprit knapp
  (höchstens 2 Runden), Box angefordert, Grün nach Start und Gelbphase, Zielflagge.
- Größe jedes Widgets einzeln: im Verschiebe-Modus an der gelben Ecke unten rechts ziehen.
  Alles im Widget wächst gleichmäßig mit. Die Knöpfe S/M/L/XL sind weg.
### Geändert
- VE & Sprit rechnen wie TinyPedal: Verbrauch der letzten gültigen Runde plus die Abweichung, die
  du in der laufenden Runde an derselben Stelle hast. Wer spart, sieht es sofort („Diese Runde
  (geschätzt)“). Runden Rest und Ziel (+1 Runde) daraus wie in TinyPedals Sprit-Sparhilfe.
  Zusätzlich steht der Schnitt der letzten 5 sauberen Runden im Widget.
- Standings im Rennen: Abstände wie TinyPedal aus der vom Spiel geschätzten Zeit seit
  Start/Ziel, „+1L“ erst ab mehr als einer Runde.

## [0.3.4] – 2026-11-14
### Behoben
- Nach „Nach Update suchen“ startete die neue Version nicht („Failed to load Python DLL“): Sie
  hat den entpackten Ordner der alten Version gesucht, den es nicht mehr gab. Der Neustart
  bekommt jetzt eine saubere Umgebung.
- Relative: Alle Abstände jetzt genau wie in LMU (aus der vom Spiel geschätzten Zeit seit
  Start/Ziel, so rechnen LMU und TinyPedal). Abgleich mit Roberts Aufnahme: Auto hinter mir vorher
  2,4 s daneben (Mitte), jetzt 0,00 s.

## [0.3.3] – 2026-11-14
### Behoben (nach Roberts zweitem Test in LMU)
- Relative: Autos fehlten (LMU meldet „Boxenstatus 5“ auch für Autos auf der Strecke, das wurde als
  Garage gewertet). Jetzt zählt nur, ob ein Auto wirklich in seiner Garage steht.
- Relative: Abstand zum Auto direkt vor und hinter mir kommt jetzt von LMU selbst.
- Relative: Fußzeile steht fest unten, eigene Zeile immer in der Mitte (3 davor, 3 dahinter).
- Input-Graph setzte sich alle 1–2 s zurück (zwei Datenwege mit leicht versetzten Zeiten).
- Delta bleibt ausgeblendet, bis es eine gültige Bestzeit gibt.
- Beim Beitritt wird die letzte Runde jedes Autos übernommen (mehr Verlauf liefert LMU nicht).
- Standings in Training/Quali: Abstand = Rückstand der Bestzeit statt Rundenrückstand („+35L“).
  Autos in der Garage stehen als ruhiges „GARAGE“ da statt gelbem „PIT“.
### Hinzugefügt
- Standings: jede Klasse mit farbiger Beschriftung (Hyper, LMP2, GT3 …) und Schalter
  „Alle Klassen / Nur meine Klasse“ im Boxenfunk-Fenster (wird gespeichert).

## [0.3.2] – 2026-11-14
### Hinzugefügt
- Recorder eingebaut: Knopf „Aufnahme starten/beenden“ im Boxenfunk-Fenster (gleiches Format und
  gleicher Ordner `Boxenfunk-Aufnahmen` wie der eigenständige LMU-Recorder) und Knopf
  „Aufnahmen-Ordner öffnen“. Läuft im Hintergrund, Anzeige der Messpunkte.

## [0.3.1] – 2026-11-14
### Behoben (nach Roberts erstem Test in LMU)
- Relative: Abstände werden jetzt gemessen (wann war das andere Auto an meiner Stelle) statt aus
  Streckenabstand × Rundenzeit geschätzt. Abgleich mit den Spielwerten (Bahrain-Aufnahme):
  Mitte 0,02 s, 9 von 10 Werten unter 0,15 s daneben (vorher bis 1 s und mehr).
- Input-Graph und Delta ruckelten (20 Bilder/s, ganze Datenkopie pro Bild): eigener schneller Weg,
  60-mal pro Sekunde nur die eigenen Eingaben direkt aus dem Spielspeicher.
- Standings: Platz-Spalte breiter (rutschte in die Platzgewinne), gewonnene Plätze ab dem echten
  Startplatz in der Klasse (auch wenn Boxenfunk erst im Rennen gestartet wird), grüne Bestzeit-Linie
  nicht mehr in Runde 1, Trend-Spalten wachsen von links (1, 2, dann 3 Runden), „–“ für Runden ohne
  gültige Zeit.

### Hinzugefügt
- Knopf „Nach Update suchen“: lädt die neueste Boxenfunk.exe von GitHub, tauscht sie aus und
  startet neu; Einstellungen bleiben. Beim Start wird leise nach einer neuen Version gesucht.
- Abgleich-Werkzeug `python -m boxenfunk.core.abgleich <Aufnahme>`: vergleicht Relative- und
  Standings-Abstände mit den Werten, die LMU selbst berechnet.

## [0.3.0] – 2026-11-14
### Hinzugefügt
- Overlay-Prototyp für Le Mans Ultimate in `Boxenfunk.exe`: Standings, Relative, Delta, Inputs,
  VE & Sprit live über dem Spiel (durchsichtig, im Rennen klickt man hindurch). Startfenster mit
  Widgets an/aus, Größe S–XL, „Overlays verschieben“ (Positionen werden gespeichert), Logo-Ordner.
- Datenschicht (Teil von T2): gemeinsames Datenmodell `RaceState`, LMU-Übersetzer (live und aus
  Aufnahme gleich), Verlauf `SessionTracker` (Runden, Trend, Startplätze, VE-/Sprit-Verbrauch),
  Wiedergabe von Aufnahmen (`--abspielen`, `--tempo`, `--ab-rennen`).
- Schrift Exo 2 (SIL Open Font License) im Programm enthalten.
- Anleitung `docs/anleitung-prototyp.md`.

## [0.2.1] – 2026-11-13
### Geändert
- LMU-Recorder heißt jetzt `Boxenfunk-LMU-Recorder.exe` (vorher `Boxenfunk-Recorder.exe`), damit er
  neben dem iRacing-Recorder eindeutig ist. Funktion unverändert; Aufnahmen landen weiter in
  `Boxenfunk-Aufnahmen`.

## [0.2.0] – 2026-11-13
### Hinzugefügt
- `Boxenfunk-iRacing-Recorder.exe`: zeichnet iRacing-Daten (iRacing SDK über `pyirsdk`, nur lesend) auf:
  alle Autos mit Position, Abstand, Rundenzeiten, Box-Status, Klasse, Auto/Marke, dazu Session-Infos,
  Wetter und eigenes Auto. Gleiches Dateiformat wie der LMU-Recorder, eigener Ordner
  `Boxenfunk-Aufnahmen-iRacing`.
- Auswertung einer iRacing-Aufnahme (`pruefen` oder Datei auf die exe ziehen): Endstand je Klasse,
  Rundenzeiten aller Autos, Boxenbesuche, eigene Runden mit Sprit.
- Anleitung `docs/anleitung-iracing.md`.

### Unverändert
- LMU-Recorder (`Boxenfunk-Recorder.exe`): kein Code geändert.

## [0.1.0] – 2026-11-12
### Hinzugefügt
- `Boxenfunk-Recorder.exe`: zeichnet Le-Mans-Ultimate-Daten (Shared Memory, nur lesend) für spätere
  Auswertung auf; Statusanzeige, stündliche Dateien, absturzsicher.
- Auswertung einer Aufnahme (`pruefen` oder Datei auf die exe ziehen): Endstand, Runden, VE, Boxenstopps.
- ADR-002 (Aufnahmeformat), Anleitung `docs/anleitung-aufnahme.md`.

### Geändert
- exe enthält jetzt die Versionsnummer korrekt (Metadaten werden mitgepackt).

## [0.0.1] – 2026-11-12
### Hinzugefügt
- Projektgerüst (Python 3.12, PySide6), Ordnerstruktur für Adapter, Modell, Kern, Strategie, Overlays, Recorder.
- Leere App mit Statusfenster, `--version` und `--quit-after`.
- CI: ruff + pytest auf Ubuntu und Windows.
- Release-Workflow: Windows-`.exe` per PyInstaller, Release wird bei neuer Versionsnummer automatisch angelegt.
- ADR-001 (Architektur), STATUS.md, GPLv3-Lizenz.
