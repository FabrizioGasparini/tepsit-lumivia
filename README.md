<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="static/img/logo-scuro.svg">
    <img src="static/img/logo.svg" alt="Lumivia" height="72">
  </picture>
</p>

# Lumivia – gestionale studenti

Applicazione web in **Python (Flask) + MySQL/MariaDB** per consultare e gestire gli studenti di una scuola.
Gli utenti si registrano e attivano l'account tramite **email di conferma**; i **gestori** possono creare, modificare ed eliminare studenti (con **foto salvate nel database**) e gestire gli altri utenti, mentre gli **utenti base** possono solo consultare i dati.

> Progetto scolastico – Fabrizio Gasparini

---

## Come i requisiti sono stati soddisfatti

| Requisito | Soluzione |
|---|---|
| **Registrazione con email di conferma** | `/registrati` crea l'account **disattivato** e invia un'email con un **codice di 6 cifre**, da inserire nella pagina `/verifica`. Il codice vale 15 minuti, si può sbagliare al massimo 5 volte e si può chiederne uno nuovo. Finché l'account non è verificato il login è bloccato. L'invio è gestito dal modulo `mail_tool.py`. |
| **Utenti con privilegi diversi** | Ruolo `admin` (**gestore**): CRUD su studenti e foto, gestione degli utenti base (attivazione, cambio ruolo, eliminazione). Ruolo `utente` (**base**): sola lettura. I permessi sono verificati **sul server** con i decoratori `login_richiesto` e `admin_richiesto`, non solo nascondendo i bottoni. |
| **Password crittografate** | Hash **PBKDF2-SHA256** con *salt* casuale per ogni utente (`werkzeug.security`): nel database non c'è mai la password in chiaro. Anche i codici di verifica e i link di reset sono salvati solo come hash **SHA-256**. |
| **Protezione da SQL injection** | Tutte le query sono nel modulo `DB_tool.py` e usano **query parametrizzate** (`cursor.execute(sql, parametri)` con `%s`): l'input dell'utente non viene mai concatenato nel codice SQL. In più ogni dato viene validato prima di arrivare al database. |
| **Dashboard con i dati del database** | `/dashboard`: elenco studenti letto dal DB con ricerca, filtri (classe, indirizzo, media minima e massima), statistiche e miniature. I gestori vedono anche i comandi per **creare, modificare ed eliminare**. |
| **Endpoint riservato ai gestori** | `/gestione` (area gestori): riepilogo, account in attesa di conferma (attivabili a mano) e **registro di tutte le operazioni**. Anche `/utenti` e le rotte di modifica sono riservate. |
| **Immagini nel database** | Tabella `foto_studenti` con colonna `MEDIUMBLOB`. Le immagini caricate vengono verificate, ridimensionate e ricodificate con Pillow, poi servite dal DB su `/studenti/<id>/foto`. |
| **Credenziali non su GitHub** | Password del database e dell'email stanno solo nel file `.env`, che è nel `.gitignore`. Nella repo c'è solo `.env.example` con valori di esempio. |

### Funzionalità aggiuntive
- **Login curato**: saluto in base all'ora, "Ricordami" (salva solo l'username nel browser, mai la password), avviso del blocco maiuscole, iniziale dell'utente che compare mentre scrivi, conto alla rovescia sul bottone quando l'account è bloccato e animazione di ingresso. Il testo del pannello blu è allineato alle righe del quaderno da un piccolo script.
- **Ruolo studente**: chi si registra con l'email di uno studente vede solo la propria scheda, con voti e andamento. Il gestore può assegnare il ruolo anche a mano.
- **Invito degli studenti**: il gestore crea l'account dello studente (dalla scheda o già quando aggiunge lo studente) e gli arriva un'email con un link valido 7 giorni; al primo accesso lo studente sceglie la sua password ed entra.
- **Grafico dell'andamento** dei voti per ogni materia nella scheda dello studente (SVG generato dal server, animato).
- **Stampa della scheda**: con il bottone Stampa (o Ctrl+P) esce una pagella pulita, senza menu e bottoni.
- **Limite ai tentativi di login**: dopo 5 password sbagliate l'username è bloccato per 5 minuti.
- **Voti per materia** (relazione N:M tra studenti e materie): i gestori aggiungono ed eliminano voti dalla scheda dello studente. La media non si scrive mai a mano: è sempre la media vera dei voti, calcolata dal database. Le materie si gestiscono dall'area gestori.
- Pagina di verifica con **6 caselle animate**: avanzano da sole, accettano il codice incollato, si inviano appena è completo e mostrano il conto alla rovescia della scadenza. Dopo la verifica si entra subito.
- Recupero **password dimenticata** via email, con disconnessione da tutti i dispositivi dopo il cambio.
- **Registro attività**: chi ha fatto cosa e quando.
- **Esporta CSV** dei risultati filtrati (si apre direttamente in Excel).
- Scheda studente con età, barra della media e foto; upload con **drag & drop** e anteprima.
- Interfaccia curata con **tema chiaro e scuro**, transizioni animate tra le pagine, filtri che aggiornano l'elenco **senza ricaricare**, distribuzione delle medie cliccabile, finestre di conferma animate, notifiche a comparsa.
- Indicatore di robustezza della password, pagine di errore curate, layout responsive per smartphone, animazioni disattivate con "riduci movimento".
- Pagina aziendale con **navbar che segue lo scorrimento**.

---

## Avvio rapido

Serve un database MySQL/MariaDB con la tabella `studenti` (vedi `schema.sql`).

```bash
pip install -r requirements.txt
cp .env.example .env      # poi compila i valori (su Windows: copy .env.example .env)
python app.py
```

Poi apri <http://localhost:5001>. Al primo avvio l'app crea le tabelle che mancano e chiede username, password ed email del primo gestore. Se ci sono studenti senza voti, propone di generare dei voti di esempio; poi ricalcola tutte le medie dai voti.

**Configurazione (`.env`)**
- `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`: accesso al database (in locale: `127.0.0.1`, `root`, password vuota, `fgasparini`).
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`: server per inviare le email. Con Gmail serve una *password per le app*.
- Se `SMTP_HOST` è vuoto l'app è in **modalità sviluppo**: le email non partono, vengono salvate nella cartella `email_inviate/` e il codice (o il link) compare nel terminale.

Il file `.env` contiene le credenziali ed è nel `.gitignore`, quindi non finisce mai su GitHub.

---

## Architettura

```
 Browser ──HTTP──▶  app.py  (Flask: rotte, permessi, validazione)
                      │   │
                      │   └──▶ mail_tool.py ──SMTP──▶ server di posta
                      ▼
                   DB_tool.py  (unico modulo con SQL, query parametrizzate)
                      │
                      ▼
               MySQL / MariaDB  (studenti, foto_studenti, materie, voti,
                                 utenti, token_email, log_attivita)
```

| File | Ruolo |
|---|---|
| `app.py` | Applicazione Flask: rotte, login e ruoli, registrazione, validazione dei dati, upload delle foto |
| `DB_tool.py` | Tutte le funzioni di accesso al database |
| `mail_tool.py` | Invio delle email (SMTP oppure modalità sviluppo) |
| `dati_azienda.py` | Contenuti della pagina `/azienda` |
| `schema.sql` | Struttura di tutte le tabelle |
| `.env.example` | Esempio di configurazione da copiare in `.env` |
| `templates/` | Pagine HTML (Jinja2), tutte basate su `_base.html` |
| `static/` | `css/app.css` (unico foglio di stile, tema chiaro e scuro), `js/app.js` (animazioni, filtri dal vivo, conferme), `fonts/` (caratteri inclusi) |
| `docs/` | [Documentazione](docs/DOCUMENTAZIONE.md) con modello E/R e modello logico del database |

### Database

Modelli completi e spiegazione nella **[documentazione](docs/DOCUMENTAZIONE.md)**.

![Schema E/R](docs/schema_ER.png)

- `studenti`: tabella già presente (id, nome, cognome, classe, indirizzo, data_nascita, email, media_voti); `media_voti` è calcolata dai voti
- `foto_studenti`: immagini come BLOB, **1:1** con `studenti`
- `materie` e `voti`: relazione **N:M** tra studenti e materie; `voti` è la tabella ponte e ha anche il voto e la data
- `utenti`: account (username, email, hash della password, ruolo, attivo)
- `token_email`: hash dei codici di verifica e dei link di reset, con scadenza e tentativi, **1:N** con `utenti`
- `log_attivita`: registro delle operazioni, **1:N** con `utenti`

### Rotte principali

| Rotta | Chi |
|---|---|
| `/login`, `/registrati`, `/verifica`, `/verifica/nuovo-codice`, `/reinvia-conferma`, `/password-dimenticata`, `/reimposta-password/<token>` | tutti |
| `/dashboard`, `/dashboard/export.csv`, `/studenti/<id>`, `/studenti/<id>/foto`, `/azienda`, `/form` | utenti loggati |
| `/studenti/nuovo`, `/studenti/<id>/modifica`, `/studenti/<id>/elimina` | **gestori** |
| `/studenti/<id>/voti`, `/voti/<id>/elimina`, `/materie`, `/materie/<id>/elimina`, `/studenti/<id>/invita` | **gestori** |
| `/primo-accesso/<token>` | studente invitato |
| `/gestione`, `/utenti`, `/utenti/<id>/attiva`, `/utenti/<id>/ruolo`, `/utenti/<id>/elimina` | **gestori** |
