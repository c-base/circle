# TODO circle-app

Stand der Analyse: 2026-11-27. Der Code ist von Oktober 2014 (Python 2, Django 1.5) und in der jetzigen Form
nicht lauffähig. Vorhanden sind Datenmodell, Login und ein API-Stub; Front-end und fast alle Abläufe aus der README
fehlen noch.

Reihenfolge der Abschnitte = empfohlene Reihenfolge der Bearbeitung.

## 0. Entscheidungen

Entschieden (2026-11-27):

- Es gibt keine produktiven Daten: Migrationen werden gelöscht und neu erzeugt.
- Login über OpenID Connect am c-base-eigenen Provider statt direktem LDAP.
- TLS terminiert ein vorhandener Reverse-Proxy; im Stack läuft keiner.
- Kein eigenes HedgeDoc im Stack.

Noch offen:

- [ ] Protokoll: Einträge in der App (Abschnitt 5, Variante A) oder bestehende HedgeDoc-Instanz (Variante C)?
- [ ] Der Provider ist der c-base-eigene und spricht OpenID Connect. Offen: Liefert er die Gruppen (crew, circle,
      vorstand) als Claim im ID-Token oder Userinfo, und unter welchem Namen? Ohne Gruppen-Claim müssten die Rollen
      in der App gepflegt werden.
- [ ] Beim Provider einen Client für die circle-app anlegen (Redirect-URI, Client-ID/-Secret) und die
      Discovery-URL (`/.well-known/openid-configuration`) notieren.

## 1. Python 3 und Django aktualisieren

Erledigt im Branch `python3-django-upgrade`: Python 3.13+, Django 5.2 LTS, Abhängigkeiten in `pyproject.toml`
mit `uv.lock`. Smoke-Tests in `circleapp/tests.py`.

| Paket | jetzt | Ziel |
|---|---|---|
| Django | 1.5 | 5.2 LTS |
| South | 1.0 | entfernen (Migrationen sind seit Django 1.7 eingebaut) |
| djangorestframework | 2.4.3 | 3.x aktuell |
| django-auth-ldap | 1.2.2 | entfernt; bis OIDC eingebaut ist (Abschnitt 2), gibt es keinen funktionierenden Login |
| python-ldap | 2.4.17 | entfernen; damit muss im Image nichts mehr kompiliert werden |
| (neu) OIDC-Client | - | `mozilla-django-oidc` (ein Provider, wenig Code) oder `django-allauth` |
| django-bootstrap3 | 4.11.0 | vorerst 26.3; Wechsel auf django-bootstrap5 in Abschnitt 4 |
| django-json-rpc | 0.6.1 | entfernen (unmaintained, nur eine Methode `list_circles` in Benutzung) |

Python-2-Reste:

- [x] `print "..."` in `circle/settings.py`
- [x] implizite relative Importe: `from managers import`, `from models import`, `from forms import`,
      `from serializers import`, `from settings_local import`
- [x] Shebang `python2` in `manage.py`

Django-APIs, die es nicht mehr gibt:

- [x] `urls.py`: `patterns()`, Views als Strings, `url()` -> `path()`; `include(admin.site.urls)` -> `admin.site.urls`
- [x] `settings.py`: `MIDDLEWARE_CLASSES` -> `MIDDLEWARE`, `TEMPLATE_DIRS`/`TEMPLATE_LOADERS`/`TEMPLATE_DEBUG` ->
      `TEMPLATES`, `DEFAULT_AUTO_FIELD` setzen, `django.contrib.sites` raus (unbenutzt)
- [x] `views.py`: `render_to_response(..., context_instance=...)` -> `render()`, `request.REQUEST` -> `request.GET`
- [x] `forms.py`: `ugettext_lazy` -> `gettext_lazy`
- [x] `managers.py`: `get_query_set()` -> `get_queryset()`
- [x] `models.py`: alle `ForeignKey`/`OneToOneField` brauchen `on_delete`
- [x] `serializers.py`: `ModelSerializer.Meta` braucht `fields`
- [x] Templates: `{{ STATIC_URL }}` und hart kodiertes `/static/...` -> `{% static %}`; URLs per `{% url %}`
      (die Links auf nicht existierende Seiten und Dateien bleiben bis Abschnitt 4)
- [x] South-Migrationen in `circle/migrations` und `circleapp/migrations` löschen, mit `makemigrations` neu erzeugen

## 2. Konfiguration und Sicherheit

- [x] **`SECRET_KEY` steht im Repo**: kommt jetzt nur noch aus `DJANGO_SECRET_KEY`. Der alte Key bleibt in der
      Git-Historie und darf nirgends mehr benutzt werden
- [x] **REST-API ist ohne Authentifizierung schreibbar**: jetzt nur noch für eingeloggte Benutzer (mit Test)
- [x] `/rpc/` gibt ebenfalls ohne Login Daten heraus (entfernt)
- [ ] **Open Redirect** im Login/Logout über den `next`-Parameter; die eigenen Login-Views, `LoginForm` und
      `login.django` entfallen mit OAuth2 komplett (Logout per POST)
- [ ] OAuth2-Login einbauen: Authorization-Code-Flow, Client-ID/-Secret und Endpunkte per Umgebungsvariable,
      Redirect-URI beim Provider eintragen, Gruppen-Claim auf die Rollen abbilden (siehe 6.)
- [x] Die gesamte LDAP-Konfiguration aus `settings.py` entfernen (lief unverschlüsselt über `ldap://`)
- [x] `DEBUG = True`, `ALLOWED_HOSTS = []`, `XFrameOptionsMiddleware` und `SecurityMiddleware` fehlen
- [x] Betrieb hinter dem Reverse-Proxy: `SECURE_PROXY_SSL_HEADER`, `CSRF_TRUSTED_ORIGINS`, Secure-Cookies,
      gunicorn `FORWARDED_ALLOW_IPS`
- [ ] HTTP->HTTPS-Weiterleitung und HSTS im Reverse-Proxy einrichten (die App macht beides bewusst nicht selbst)
- [x] Settings aus Umgebungsvariablen statt `settings_local.py`: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`,
      `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DATABASE_URL`
- [x] SMTP und Mailingliste als Umgebungsvariablen (`EMAIL_*`, `DEFAULT_FROM_EMAIL`, `CIRCLE_MAILING_LIST`)
- [ ] Noch als Umgebungsvariablen offen: OIDC-Client
- [x] `DATABASES`, `TEMPLATE_DIRS`, `STATICFILES_DIRS` waren kaputt bzw. hart verdrahtet (mit Abschnitt 1 behoben;
      ohne `DATABASE_URL` wird SQLite in `circle_app/circle.sq3` benutzt)
- [x] `TIME_ZONE = 'America/Chicago'` -> `Europe/Berlin`, `LANGUAGE_CODE` -> `de`
- [x] `check --deploy` läuft in der CI; die beiden Warnungen zu HSTS und HTTPS-Weiterleitung sind bewusst
      stummgeschaltet, weil das der Reverse-Proxy übernimmt

## 3. Container und Compose

Erledigt im Branch `container-compose`, aber **ungetestet gebaut**: Auf diesem Rechner ist weder docker noch podman
installiert. Lokal geprüft sind gunicorn im Produktionsmodus, WhiteNoise, Entrypoint, Healthcheck und die Existenz
der Image-Tags; nicht geprüft sind der Image-Build und der Betrieb gegen PostgreSQL.

- [ ] **Einmal `docker compose up --build` auf einem Rechner mit Docker laufen lassen**
- [x] `Dockerfile`: `python:3.14-slim`, Abhängigkeiten per `uv sync --locked`, läuft nicht als root
- [x] gunicorn als Applikationsserver; statische Dateien per WhiteNoise + `collectstatic` im Build
- [x] Entrypoint: `migrate` vor dem Start; Healthcheck-Endpunkt `/healthz`
- [x] `compose.yaml` mit `app` und `db` (PostgreSQL 18, Volume, Healthcheck); der App-Port ist nur an `127.0.0.1`
      veröffentlicht
- [x] `.env.example` und `.dockerignore`
- [x] `compose.dev.yaml` für die Entwicklung (Debug, Auto-Reload, Quellcode eingehängt). Bewusst nicht
      `compose.override.yaml`, weil das auch in Produktion automatisch geladen würde
- [x] Datenbank-Backup: `pg_dump`-Befehle stehen in der README
- [ ] Der Build braucht das Submodul `c-base-bootstrap` (`git submodule update --init`), sonst bricht er mit einer
      Meldung ab. In der CI berücksichtigen
- [ ] Der OIDC-Provider muss aus dem Container erreichbar sein (Token- und Userinfo-Endpunkt)
- [x] Lokaler Login für die Entwicklung ohne Provider: `manage.py createsuperuser`, dann Login mit crew-name und
      Passwort (im Container: `docker compose exec app python manage.py createsuperuser`)
- [ ] Backup automatisieren (Cron/Timer auf dem Host)

## 4. Front-end

Erledigt im Branch `frontend`. Die Oberfläche besteht jetzt aus Django-Templates mit Bootstrap 5 und htmx, ohne
Build-Schritt. Geprüft mit Tests und Screenshots (Desktop und mobil); die Live-Suche per htmx ist nur serverseitig
getestet, nicht im Browser durchgeklickt, weil es noch keinen Login gibt.

- [x] AngularJS, bower, die eingecheckten `bower_components`, jQuery und `angular-django-rest-resource` entfernt
- [x] htmx 2.0.11 liegt als einzelne Datei in `static/vendor/` (aus dem npm-Paket, Prüfsumme verifiziert)
- [x] Bootstrap 3 -> 5: Submodul `c-base-bootstrap` zeigt auf den Branch `bootstrap5` (Commit `1cffb4d`),
      `django-bootstrap3` -> `django-bootstrap5`
- [x] `base.django` und `navbar.django` neu geschrieben; alle referenzierten Dateien existieren (Test dafür vorhanden)
- [x] Tote Links entfernt: `/profile`, `/doc`, `/topic/<id>` und die vier Platzhalter in der Seitenleiste
      (moderieren, protokollieren, circle starten/schliessen); sie kommen mit den Funktionen aus Abschnitt 7 zurück
- [x] Mockup `current_circle.django` ersetzt durch `circle_detail.django` mit echten Daten: Status, Moderator,
      Protokollanten, Member, Aliens, Topics. Dieselbe Ansicht zeigt auch vergangene Circle (`/circle/<datum>`)
- [x] Suche im Topic-Archiv funktioniert (Headline, live per htmx, ohne JavaScript als normales Formular)
- [x] Liste der angemeldeten Benutzer kommt über einen Context-Processor auf jede Seite
- [ ] `c-base-bootstrap`: der Branch `bootstrap5` ist upstream noch nicht nach `master` gemergt
- [ ] htmx-Updates von Hand (Datei in `static/vendor/` ersetzen, Dateiname in `base.django` anpassen)
- [ ] Optional: die Amber-Farbvariante des Themes anbieten (`c-base-amber.css` + Umschalter)

## 5. Gemeinsames Protokollieren des laufenden Topics

Anforderung: Der gerade besprochene Topic wird von einer oder mehreren Personen gleichzeitig protokolliert.

In jedem Fall:

- [ ] `ETHERPAD_BASE_URL` (hart in `models.py`) und `Topic.etherpad_link` entfernen
- [ ] README: "should behave like an etherpad text-area" aktualisieren

### Variante A: Protokoll als Liste von Einträgen in der App

Das Protokoll eines Topics ist kein einzelner Text, sondern eine geordnete Liste kurzer Einträge (Absatz,
Wortmeldung, Beschluss). Jeder Protokollant hängt Einträge an oder bearbeitet einen einzelnen Eintrag; alle anderen
sehen Änderungen nach ein bis zwei Sekunden. Weil nie zwei Leute dasselbe Textfeld gleichzeitig bearbeiten, braucht
es keinen Merge-Algorithmus, keine WebSockets und kein JavaScript-Build.

- [ ] Modell `ProtocolEntry`: Topic, Position, Text (Markdown), Autor, erstellt/geändert, Versionszähler
- [ ] Ansicht mit HTMX: Eintrag anhängen, bearbeiten, verschieben, löschen; Liste per Polling aktualisieren
      (`hx-trigger="every 2s"`, nur geänderte Einträge ausliefern)
- [ ] Konflikte: Beim Öffnen eines Eintrags zum Bearbeiten eine kurze Sperre mit Namen anzeigen ("uk schreibt");
      beim Speichern Versionszähler prüfen und bei Abweichung nichts überschreiben
- [ ] Schreibrecht nur für die Protokollanten des Circles (Rolle `writer` existiert schon), alle anderen lesen live mit
- [ ] Nach dem Schließen des Circles sind die Einträge gesperrt; die E-Mail wird direkt aus den Einträgen erzeugt
- [ ] An- und Abmeldungen von Teilnehmern als eigene Eintragsart in dieselbe Chronologie schreiben; das erfüllt
      die README-Forderung, Anwesenheitswechsel zwischen den Topics sichtbar zu machen

Grenze: Zwei Leute können nicht zeichenweise im selben Absatz tippen.

### Variante B (verworfen): zeichengenaues gemeinsames Editieren selbst bauen

Yjs mit CodeMirror im Browser, synchronisiert über WebSockets (Django Channels + `pycrdt-websocket`). Fühlt sich an
wie ein Pad, kostet aber ASGI-Server, WebSocket-Weiterleitung im Reverse-Proxy, ein JavaScript-Bundle und die
Persistenz des CRDT-Zustands. Das ist nicht leichtgewichtig und nur sinnvoll, wenn Variante A im Alltag nicht reicht.

### Variante C (wieder offen): bestehende HedgeDoc-Instanz

Stand 2026-11-27: FreeURL ist auf der Instanz aktiv, Login läuft über denselben OIDC-Provider. Anforderung: Pads
dürfen ohne Login nicht lesbar sein. Das geht mit HedgeDoc 1.x (geprüft an Doku und Quelltext, nicht an der
c-base-Instanz):

- Die Note-Berechtigung `limited` bedeutet: lesen und schreiben nur für eingeloggte Benutzer, Gäste bekommen
  "forbidden". Das gilt auch für `/download` und die veröffentlichte Ansicht `/s/...`; die Slide-Ansicht `/p/...`
  habe ich nicht verifiziert.
- Die Berechtigung lässt sich beim Anlegen per API **nicht** mitgeben. Eine Note mit Besitzer bekommt
  `CMD_DEFAULT_PERMISSION` der Instanz (Standard `editable` = für alle lesbar), eine anonym angelegte immer `freely`.
  Ändern kann sie danach nur der Besitzer, im Editor.
- HedgeDoc 1.x hat keine API-Tokens. Als Benutzer handeln kann ein Skript nur mit Session-Cookie; das bekommt es
  über den lokalen E-Mail/Passwort-Login (`POST /login`), nicht über OIDC.

Daraus folgen zwei Wege:

1. **Die App legt die Pads an** (mit Vorlage, und holt den Text beim Schließen zurück). Braucht auf der Instanz:
   - [ ] `CMD_DEFAULT_PERMISSION=limited`. Das wirkt instanzweit: alle neuen Notes aller Benutzer sind dann
         standardmäßig nur noch mit Login lesbar (jeder kann seine eigenen weiterhin umstellen)
   - [ ] lokalen Login aktivieren (`CMD_EMAIL=true`, `CMD_ALLOW_EMAIL_REGISTER=false`) und einen Service-Benutzer
         mit `bin/manage_users` anlegen; Zugangsdaten als Umgebungsvariablen in die App
   - [ ] `CMD_REQUIRE_FREEURL_AUTHENTICATION=true`, damit niemand anonym Notes unter den Circle-Aliasen anlegt
   - Vorteil: Besitzer ist der Service-Benutzer, also kann niemand sonst ein Pad öffentlich schalten oder löschen
2. **Die App verlinkt nur** auf `https://<hedgedoc>/circle-topic-<uuid>`; der erste eingeloggte Benutzer, der den
   Link öffnet, legt die Note an. Braucht ebenfalls `CMD_DEFAULT_PERMISSION=limited` und
   `CMD_REQUIRE_FREEURL_AUTHENTICATION=true`, aber keinen Service-Benutzer. Nachteile: keine Vorlage, der erste
   Öffner ist Besitzer und kann das Pad öffentlich schalten, und die App kann den Text nicht selbst zurückholen
   (das Protokoll bliebe nur im HedgeDoc oder müsste von Hand übernommen werden).

#### Zugriff im HedgeDoc beschränken

Gilt für HedgeDoc 1.x. Die Optionen stehen als Umgebungsvariable (`CMD_...`) oder in `config.json` (Name in
Klammern). Nach einer Änderung muss HedgeDoc neu gestartet werden.

1. **Neue Notes nur mit Login lesbar machen:** `CMD_DEFAULT_PERMISSION=limited` (`defaultPermission`).
   Die sechs Berechtigungen einer Note:

   | Berechtigung | Gast liest | Eingeloggte lesen | Eingeloggte schreiben |
   |---|---|---|---|
   | `freely` | ja | ja | ja (Gäste auch) |
   | `editable` (Standard ab Werk) | ja | ja | ja |
   | `locked` | ja | ja | nur Besitzer |
   | `limited` | **nein** | ja | ja |
   | `protected` | **nein** | ja | nur Besitzer |
   | `private` | **nein** | nur Besitzer | nur Besitzer |

   Der Standard gilt nur für Notes, die ein eingeloggter Benutzer anlegt, und nur für neue: **bestehende Notes
   bleiben, wie sie sind.**
2. **Anonym angelegte Notes verhindern**, denn die sind immer `freely`, egal was der Standard ist:
   - `CMD_REQUIRE_FREEURL_AUTHENTICATION=true` (`requireFreeURLAuthentication`): Notes unter einer frei gewählten
     Adresse (FreeURL) darf nur anlegen, wer eingeloggt ist. Das schützt die Circle-Adressen.
   - `CMD_ALLOW_ANONYMOUS=false` (`allowAnonymous`): Gäste dürfen gar keine Notes mehr anlegen. Strenger, betrifft
     die ganze Instanz. `CMD_ALLOW_ANONYMOUS_EDITS` muss dabei `false` bleiben (Standard), sonst können Benutzer
     einzelne Notes wieder auf `freely` stellen.
3. **Einzelne Note umstellen** (z. B. alte Circle-Protokolle): als Besitzer die Note öffnen und oben rechts im
   Editor die Berechtigung wählen. Das kann nur der Besitzer; eine API dafür gibt es nicht.
4. **Service-Benutzer für die circle-app** (nur für Weg 1 unten): lokalen Login einschalten, Registrierung aus:
   `CMD_EMAIL=true` (`email`), `CMD_ALLOW_EMAIL_REGISTER=false` (`allowEmailRegister`). Benutzer auf dem
   HedgeDoc-Server anlegen mit `NODE_ENV=production bin/manage_users --add circle-app@c-base.org` (fragt nach dem
   Passwort; genaue Optionen mit `bin/manage_users --help` prüfen, die habe ich nicht verifiziert). Auf der
   Login-Seite erscheint dadurch zusätzlich ein E-Mail/Passwort-Formular.
5. **Prüfen:** in einem privaten Browserfenster (nicht eingeloggt) eine Circle-Note, deren `/download` und deren
   veröffentlichte Ansicht (`/s/...`) aufrufen: alle drei müssen "forbidden" liefern. Die Slide-Ansicht (`/p/...`)
   ebenfalls testen, die habe ich im Quelltext nicht nachvollzogen. Außerdem nicht eingeloggt eine neue
   Circle-Adresse aufrufen: es darf keine Note entstehen.

Grenzen in beiden Fällen:

- "Eingeloggt" heißt: jeder mit einem Konto am Provider, nicht nur Circle-Mitglieder oder Protokollanten.
  Feinere Rechte pro Note kennt HedgeDoc 1.x nicht.
- Das Protokoll ist ein unstrukturierter Text; Anwesenheitswechsel und Abstimmungen stehen nur darin, wenn sie
  jemand hineinschreibt.

- [ ] Auf der Instanz nachsehen: aktueller Wert von `CMD_DEFAULT_PERMISSION`, `CMD_ALLOW_ANONYMOUS`,
      `CMD_REQUIRE_FREEURL_AUTHENTICATION`, und ob eine instanzweite Änderung des Standards vertretbar ist
- [ ] Entscheidung Variante A oder C

## 6. Fehler im vorhandenen Code

Erledigt im Branch `model-fixes`, mit Tests für jeden Punkt (29 Tests, auch gegen PostgreSQL 16 gelaufen).

Modelle:

- [x] `Member` hat jetzt `PermissionsMixin`, `is_staff`, `is_active` und einen `MemberManager`: `createsuperuser`,
      der Admin und der lokale Passwort-Login funktionieren. Alle Modelle sind im Admin registriert
- [x] Rollen-Felder `is_member`, `is_circle_member`, `is_board_member` auf `Member` angelegt
- [ ] Rollen bei jedem Login aus dem Gruppen-Claim des OIDC-Providers setzen (mit dem OIDC-Login, Abschnitt 2);
      bis dahin im Admin pflegen
- [x] `Topic.create()` nimmt Member oder Alien als Antragsteller und setzt `email`
- [x] `TopicManager.over()` behoben
- [x] `Circle.close()` speichert
- [x] `Circle.name` ist bei einem kommenden Circle `None` statt einer Exception
- [x] `Voting.is_valid` zählt gegen `Circle.attending_circle_members` (Teilnehmer mit `is_circle_member`, die nicht
      ausgecheckt sind)
- [x] `Voting`: Stimmenzahlen haben den Standardwert 0
- [x] `Poll.outcome` ist ein `IntegerField` (leer, solange kein Ergebnis feststeht); `related_name='poll'`
- [x] `Topic.uuid` ist ein `UUIDField` mit Standardwert
- [x] Manager filtern in der Datenbank. Neu: `Circle.objects.collection_bin()` (legt den kommenden Circle bei Bedarf
      an) und `Circle.objects.current()` (laufender, sonst kommender Circle)
- [x] Datenbank-Constraints: genau ein kommender Circle, höchstens ein laufender Circle, höchstens ein offener
      Topic, kein "geschlossen" ohne "geöffnet"
- [x] Zustandswechsel werden geprüft und werfen `ValidationError`: nur ein kommender Circle lässt sich öffnen, nur
      ein laufender schließen und nur ohne offenen Topic; Topics lassen sich nur während ihres laufenden Circles öffnen
- [x] `check_in`/`check_out` sind `DateTimeField`
- [x] `Member` und `Alien` liegen in der neuen App `members`; `circle` ist nur noch Projekt-Konfiguration

Views, API, Templates:

- [x] `home`, `show_circle` usw. rendern mit Request-Kontext
- [x] Die leeren Stubs `begin_circle`/`end_circle` samt URLs entfernt; das Öffnen und Schließen kommt mit Abschnitt 7
- [x] `/api/v1/circles/current/` funktioniert (liefert den laufenden, sonst den kommenden Circle; kein `DELETE` mehr)
- [x] `services.js`, `list_topics.django`, `list_circles.django` (siehe Abschnitt 4)
- [x] Login-Formular stürzte bei leerem Passwort mit einem Serverfehler ab (beim Testen gefunden)
- [x] Aufräumen: `snippet_list`, ungenutzte Importe, auskommentierter Code
- [ ] `get_userlist()` dekodiert bei jedem Seitenaufruf alle Sessions. Bewusst so gelassen: bei ein paar Dutzend
      Benutzern unkritisch; die Alternative wäre ein `last_seen`-Feld mit Middleware

## 7. Funktionen aus der README, die noch fehlen

Erledigt im Branch `circle-workflow`: der komplette Ablauf eines Circles von der Sammlung bis zum versendeten
Protokoll. 40 Tests, darunter ein kompletter Circle über die Oberfläche; auch gegen PostgreSQL gelaufen.

- [x] Topic-Vorschlag (vorerst nur mit Login), mit Hinweistext und Deadline/"PAST-DEADLINE PROPOSAL"-Markierung
- [x] Kategorien für Topics (Pflege im Admin); Abo eingehender Vorschläge per @c-base.org-Adresse, filterbar nach
      Kategorie
- [x] Planung des kommenden Circles: geplantes Datum und Deadline für Topics
- [x] Circle eröffnen: Anwesenheitsliste (Member und Aliens), Moderator und Protokollanten, Topics
      annehmen/ablehnen/vertagen. Vertagte Topics werden als verknüpfte Kopie in den nächsten Sammel-Circle gelegt
- [x] Topic-Ablauf: eröffnen, Protokoll, schließen als Info-Topic / Abstimmung / Meinungsbild (Abstimmung und
      Meinungsbild schließen das Topic automatisch)
- [x] Abstimmung mit Plausibilitätsprüfung gegen die Circle-Mitglieder, die zum Zeitpunkt der Abstimmung anwesend
      waren; Abweichungen stehen sichtbar auf der Seite und im Protokoll
- [x] Spätes Kommen / frühes Gehen, im Protokoll zwischen den Topics vermerkt
- [x] Abschlussphase: Protokoll, Abstimmung und Meinungsbild bleiben korrigierbar, Test-Mail an sich selbst; nach dem
      Schließen des Circles lässt sich über die Oberfläche nichts mehr ändern
- [x] Protokoll-Ausgabe als E-Mail-Text (`/circle/<datum>/protocol`) und Versand an die Mailingliste
- [x] Abweichungen von den Regeln werden gesammelt ausgewiesen: kein Moderator/Protokollant, behandeltes
      Past-Deadline-Topic, Stimmenzahl passt nicht
- [x] Topic-Detailseite; Topic-Relationen anlegen und in beide Richtungen anzeigen
- [x] Zuschauer bekommen die Seite des laufenden Circles und des laufenden Topics alle 5 Sekunden aktualisiert (htmx)
- [x] Die REST-API ist nur noch lesend; alle Änderungen laufen über die Ansichten mit ihren Regeln

Festlegungen, die ich getroffen habe und die ihr prüfen solltet:

- [ ] **Wer darf den Circle leiten?** Circle-Mitglieder (`is_circle_member`), Superuser sowie Moderator und
      Protokollanten des jeweiligen Circles. Alle anderen eingeloggten Member dürfen vorschlagen und zusehen
- [ ] **Wann gilt ein Antrag als angenommen?** Mehr Pro- als Contra-Stimmen (`Voting.accepted`). Falls der Circle
      andere Mehrheiten kennt, dort anpassen
- [ ] **Hinweistext für Antragsteller** (`templates/proposal_hint.django`) ist von mir formuliert; die echte
      Regelung zu Video-/Audio-Aufzeichnungen fehlt darin noch
- [ ] Auf die Anwesenheitsliste können nur Member, die es in der App schon gibt (einmal eingeloggt oder im Admin
      angelegt). Aliens werden mit Namen direkt eingetragen
- [ ] Vor der Eröffnung muss über jedes Topic entschieden sein. Angenommene Topics, die beim Schließen nicht behandelt
      wurden, werden automatisch vertagt
- [ ] Der Admin (`/admin/`) kann auch geschlossene Circle ändern; "unveränderbar" gilt für die normale Oberfläche

Noch offen:

- [ ] Topic-Vorschlag ohne Login (bewusst zurückgestellt)
- [ ] Protokoll-Editor: zurzeit ein Textfeld pro Topic. Gleichzeitiges Speichern wird erkannt und nichts
      überschrieben, aber zusammenführen muss man von Hand. Die Entscheidung aus Abschnitt 5 (Einträge in der App
      oder HedgeDoc) ersetzt dieses Textfeld bzw. füllt `Topic.protocol`
- [ ] Zeitstempel (Beginn/Ende von Circle und Topics) lassen sich nur im Admin korrigieren
- [ ] Mailversand ist nur mit dem Test-Backend geprüft, nicht gegen einen echten SMTP-Server
- [ ] Die Live-Aktualisierung per htmx ist nicht im Browser durchgeklickt (kein Browser mit Login verfügbar)

## 8. Projekt-Hygiene

Erledigt im Branch `project-hygiene`. Die CI-Befehle sind lokal gelaufen (ruff, Tests, Migrations-Prüfung,
`check --deploy`); der Workflow selbst und Dependabot laufen erst nach einem Push auf GitHub.

- [x] Tests: 40 Stück für die Phasen-Logik, die Abläufe über die Oberfläche, Protokoll, Rechte und API
- [x] CI (`.github/workflows/ci.yml`): ruff, Tests gegen PostgreSQL 18, Migrations-Prüfung, `check --deploy`,
      Image-Build (inklusive Submodul)
- [x] ruff als Linter eingerichtet (`pyproject.toml`), Code ist sauber
- [x] README: Abschnitte "Running" und "Development"; die Notizen für Front-end-Entwickler aus dem Modul-Docstring
      stehen jetzt dort
- [x] Dependabot (`.github/dependabot.yml`): Python-Pakete, Images in Dockerfile und Compose, GitHub Actions und
      das Theme-Submodul, wöchentlich
- [ ] **Nach dem ersten Push prüfen:** läuft der Workflow durch (insbesondere der Image-Build, der hier nie
      gebaut werden konnte), und öffnet Dependabot Pull Requests?
- [ ] **Lizenz fehlt.** Das muss c-base entscheiden; ohne Lizenzdatei darf den Code formal niemand weiterverwenden
- [ ] Django-Versionen: `pyproject.toml` erlaubt nur 5.2.x (LTS, Support bis April 2028). Den Sprung auf die
      nächste LTS (6.2) muss jemand bewusst machen; Dependabot schlägt ihn als eigenen Pull Request vor
- [ ] htmx ist eine eingecheckte Datei und wird von Dependabot nicht erfasst
