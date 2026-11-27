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
- Protokoll als Liste von Einträgen in der App (Abschnitt 5, Variante A); kein HedgeDoc.

Noch offen:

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

- [ ] **`SECRET_KEY` steht im Repo** (öffentlich auf GitHub): neuen Key erzeugen, nur noch per Umgebungsvariable
- [ ] **REST-API ist ohne Authentifizierung schreibbar**: es sind keine DRF-Permissions gesetzt, `PUT`/`DELETE` auf
      `/api/v1/circles/` gehen anonym. `DEFAULT_PERMISSION_CLASSES` setzen
- [ ] `/rpc/` gibt ebenfalls ohne Login Daten heraus (entfällt mit django-json-rpc)
- [ ] **Open Redirect** im Login/Logout über den `next`-Parameter; die eigenen Login-Views, `LoginForm` und
      `login.django` entfallen mit OAuth2 komplett (Logout per POST)
- [ ] OAuth2-Login einbauen: Authorization-Code-Flow, Client-ID/-Secret und Endpunkte per Umgebungsvariable,
      Redirect-URI beim Provider eintragen, Gruppen-Claim auf die Rollen abbilden (siehe 6.)
- [ ] Die gesamte LDAP-Konfiguration aus `settings.py` entfernen (lief unverschlüsselt über `ldap://`)
- [ ] `DEBUG = True`, `ALLOWED_HOSTS = []`, `XFrameOptionsMiddleware` und `SecurityMiddleware` fehlen
- [ ] Betrieb hinter dem Reverse-Proxy: `SECURE_PROXY_SSL_HEADER`, `CSRF_TRUSTED_ORIGINS`, Secure-Cookies,
      gunicorn `--forwarded-allow-ips`
- [ ] Settings komplett aus Umgebungsvariablen lesen statt `settings_local.py`: `SECRET_KEY`, `DEBUG`,
      `ALLOWED_HOSTS`, `DATABASE_URL`, OAuth2-Client, SMTP
- [x] `DATABASES`, `TEMPLATE_DIRS`, `STATICFILES_DIRS` waren kaputt bzw. hart verdrahtet (mit Abschnitt 1 behoben;
      Standard ist jetzt SQLite in `circle_app/circle.sq3`, PostgreSQL per `DATABASE_URL` folgt)
- [ ] `TIME_ZONE = 'America/Chicago'` -> `Europe/Berlin`, `LANGUAGE_CODE` -> `de`
- [ ] `check --deploy` in die CI

## 3. Container und Compose

Auf diesem Rechner ist weder docker noch podman installiert; das muss zum Testen vorhanden sein.

- [ ] `Dockerfile`: `python:3.13-slim`, nicht als root laufen. Ohne python-ldap sind alle Abhängigkeiten als Wheel
      verfügbar, ein Build-Stage mit Compiler ist nicht nötig
- [ ] gunicorn als Applikationsserver; statische Dateien per WhiteNoise + `collectstatic` im Build
      (`STATIC_ROOT` ist bisher leer, `static()` in `urls.py` entfällt)
- [ ] Entrypoint: `migrate` vor dem Start; Healthcheck-Endpunkt
- [ ] `compose.yaml` mit
  - `app` (Django/gunicorn)
  - `db` (PostgreSQL, Volume, Healthcheck, `depends_on: condition: service_healthy`)
  - App-Port nur für den Reverse-Proxy veröffentlichen (an `127.0.0.1` oder das Proxy-Netz binden)
- [ ] `.env.example` und `.dockerignore`
- [ ] Der OAuth2-Provider muss aus dem Container erreichbar sein (Token- und Userinfo-Endpunkt)
- [ ] Entwicklung ohne Provider: `compose.override.yaml` mit lokalem Login (ModelBackend + `createsuperuser`)
- [ ] Datenbank-Backup regeln (Volume / `pg_dump`)

## 4. Front-end

Der Stand ist ein Platzhalter: AngularJS 1.2.26 (seit Januar 2022 ohne Support), bower (tot), jQuery 1.7.2 von 2012
(bekannte XSS-Lücken), `angular-django-rest-resource` (aufgegeben). An Logik existiert nur ein Hallo-Welt-Controller.

- [ ] Empfehlung: AngularJS, bower und die eingecheckten `bower_components` ersatzlos entfernen und die Oberfläche mit
      Django-Templates + HTMX bauen. Kein Build-Schritt, kein zweites Dependency-Ökosystem, und für die wenigen
      Live-Elemente (Anwesenheit, aktueller Topic, Abstimmung) reicht das aus
- [ ] Bootstrap 3 -> 5: das Submodul `c-base-bootstrap` hat upstream einen Branch `bootstrap5`; darauf umstellen.
      Das Submodul ist lokal nicht initialisiert und zeigt auf einen alten Commit
- [ ] jQuery entfällt mit Bootstrap 5
- [ ] `base.django`: Punkt hinter `{% load bootstrap3 %}` landet vor `<html>`; `<style>` steht vor `<meta charset>`;
      `../../assets/js/ie10-viewport-bug-workaround.js` und die `c-beam-touch-icon-*` existieren nicht;
      `navbar.django` hat einen eigenen `<!DOCTYPE>`
- [ ] Navigation verweist auf nicht existierende Seiten: `/profile`, `/doc`, `/topic/<id>`
- [ ] `current_circle.django` ist ein statisches Mockup mit fest eingetragenen Namen

## 5. Gemeinsames Protokollieren des laufenden Topics

Anforderung: Der gerade besprochene Topic wird von einer oder mehreren Personen gleichzeitig protokolliert.

In jedem Fall:

- [ ] `ETHERPAD_BASE_URL` (hart in `models.py`) und `Topic.etherpad_link` entfernen
- [ ] README: "should behave like an etherpad text-area" aktualisieren

### Variante A (entschieden): Protokoll als Liste von Einträgen in der App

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

### Variante C (verworfen): bestehende HedgeDoc-Instanz

- Pad pro Topic anlegen: HedgeDoc 1.x kann Notizen mit Alias über `POST /new/<alias>` anlegen (braucht
      `CMD_ALLOW_FREEURL=true` auf der Instanz), der Body ist das Markdown (Vorlage mit Headline, Antragsteller)
- Beim Schließen des Topics das Markdown per `GET /<note>/download` in die Datenbank kopieren
- Berechtigungen der Pads klären; für eine Einbettung per iframe die CSP der Instanz anpassen

Kein Entwicklungsaufwand für den Editor, dafür hängt die App an Konfiguration und Verfügbarkeit einer fremden
Instanz, und das Protokoll ist ein unstrukturierter Text.

## 6. Fehler im vorhandenen Code

Modelle (`circleapp/models.py`, `circle/models.py`):

- [ ] `Member` hat kein `is_staff`/`is_superuser`/`PermissionsMixin` und keinen `UserManager`: Admin und
      `createsuperuser` funktionieren nicht. Es ist auch kein Modell im Admin registriert (kein `admin.py`)
- [ ] Die Rollen aus der README (member, circle-member, Vorstand) gibt es auf `Member` nicht; die alte
      LDAP-Konfiguration wollte Felder `is_member`, `is_circle_member`, `is_board_member` setzen, die nie angelegt
      wurden. Felder anlegen und bei jedem Login aus dem Gruppen-Claim des OAuth2-Providers aktualisieren
- [ ] `Topic.create()` übergibt `applicant=`, das Feld heißt seit Migration 0013 `applicant_member`/`applicant_alien`;
      das Pflichtfeld `email` wird nicht gesetzt
- [ ] `TopicManager.over()` benutzt `topic.over`, die Property heißt `locked`
- [ ] `Circle.close()` ruft kein `save()` auf
- [ ] `Circle.name` wirft bei einem kommenden Circle eine Exception (`date` ist `None`)
- [ ] `Voting.is_valid` benutzt `circle.attending_circle_members`, das gibt es nicht
- [ ] `Voting.create()` lässt die Pflichtfelder `positive`/`negative`/`abstentions` leer
- [ ] `Poll.outcome` ist ein `CharField` mit Integer-Choices; `related_name='polls'` auf einem `OneToOneField`
- [ ] `Topic.uuid` als `UUIDField(default=uuid.uuid4)` statt `CharField`
- [ ] Manager laden alle Zeilen und filtern in Python; durch QuerySet-Filter (`opened__isnull=...`) ersetzen
- [ ] "Genau ein kommender Circle" und "höchstens ein offener Topic" sind nicht abgesichert (Constraint/Transaktion)
- [ ] `check_in`/`check_out` sind `TimeField` ohne Datum
- [ ] Die Projekt-Konfiguration `circle` ist gleichzeitig App mit Modellen (`Member`, `Alien`), daneben `circleapp`:
      Benutzer-Modelle in eine eigene App verschieben

Views, API, Templates:

- [x] `home`, `begin_circle`, `end_circle`, `show_circle` rendern ohne Request-Kontext (mit Abschnitt 1 behoben)
- [ ] `begin_circle`, `end_circle`, `show_circle` sind leere Stubs
- [ ] `CurrentCircleViewSet.get_object()` ruft `Circle.get_or_create_circle()` auf, das existiert nicht
- [ ] `services.js` ruft `/api/v1/circle/:key/ ` auf (Singular, Leerzeichen am Ende), die API liegt unter `/circles/`
- [ ] `list_topics.django` benutzt `topic_id`, `subject`, `timestamp`, `category`; das Modell hat `headline`,
      `created` und keine Kategorie
- [ ] `list_circles.django` verlinkt `/circle/{{ circle.date }}`: das Datum wird lokalisiert ausgegeben und passt
      nicht auf das URL-Muster; beim kommenden Circle steht dort `None`
- [ ] `get_userlist()` dekodiert bei jedem Seitenaufruf alle Sessions
- [ ] Aufräumen: `snippet_list`, ungenutzte Importe, auskommentierter Code

## 7. Funktionen aus der README, die noch fehlen

- [ ] Topic-Vorschlag (für alle, auch ohne Login), mit Hinweistext und Deadline/"PAST-DEADLINE"-Markierung
- [ ] Kategorien für Topics; Abo eingehender Vorschläge per @c-base.org-Adresse, filterbar nach Kategorie
- [ ] Circle eröffnen: Anwesenheitsliste, Moderator und Protokollanten wählen, Topics annehmen/ablehnen/vertagen
      (Vertagen = Kopie in den Sammel-Circle)
- [ ] Topic-Ablauf: öffnen, Protokoll (siehe 5.), schließen als Info-Topic / Abstimmung / Meinungsbild
- [ ] Abstimmung mit Plausibilitätsprüfung gegen die anwesenden Circle-Mitglieder; Abweichungen sichtbar markieren
- [ ] Spätes Kommen / frühes Gehen, im Protokoll zwischen den Topics vermerkt
- [ ] Abschlussphase: alles editierbar, Test-Mail an sich selbst; nach dem Schließen unveränderbar
- [ ] Protokoll-Ausgabe als E-Mail-Text und Versand an die Mailingliste
- [ ] Suche im Topic-Archiv; Topic-Relationen (Modell vorhanden) in der Oberfläche

## 8. Projekt-Hygiene

- [ ] Tests (es gibt keine): mindestens für die Phasen-Logik von Circle und Topic
- [ ] CI: ruff, Tests, Image-Build
- [ ] README um Setup/Betrieb ergänzen; die Notizen für Front-end-Entwickler im Modul-Docstring dorthin
- [ ] Lizenz fehlt
- [ ] Dependency-Updates automatisieren (Renovate/Dependabot), damit es nicht wieder zwölf Jahre werden
