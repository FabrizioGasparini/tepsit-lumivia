# Lumivia: documentazione

Lumivia è un gestionale web per gli studenti di una scuola, fatto in **Python con Flask** e **MySQL**.
Chi si registra conferma l'account via email. I **gestori** possono modificare tutti i dati, gli **utenti base** possono solo consultarli.

## 1. Architettura

L'app è divisa in moduli, ognuno con un compito preciso:

| File | Cosa fa |
|---|---|
| `app.py` | Le rotte Flask: login, permessi, validazione dei dati, upload delle foto |
| `DB_tool.py` | Tutte le query al database (l'unico file che contiene SQL) |
| `mail_tool.py` | L'invio delle email di conferma e di reset password |
| `templates/` | Le pagine HTML (Jinja2), tutte basate su `_base.html` |
| `static/` | CSS, JavaScript (filtri dal vivo, animazioni, conferme) e logo |

Il browser chiama una rotta di `app.py`, che controlla chi è l'utente e cosa può fare, chiede i dati a `DB_tool.py` e risponde con una pagina HTML.

## 2. Utenti e permessi

| Ruolo | Cosa può fare |
|---|---|
| **Utente base** (`utente`) | Vedere la dashboard, le schede degli studenti con foto e voti, esportare il CSV |
| **Gestore** (`admin`) | In più: creare, modificare ed eliminare studenti, foto, voti e materie; attivare, promuovere ed eliminare utenti; vedere il registro attività in `/gestione` |

I permessi sono controllati **sul server** con due decoratori, `login_richiesto` e `admin_richiesto`. Nascondere i bottoni non basta: se un utente base chiama a mano una rotta da gestore, viene rimandato alla dashboard.

## 3. Sicurezza

- **Password:** nel database c'è solo l'hash **PBKDF2-SHA256** con un *salt* casuale (`generate_password_hash` di Werkzeug). Al login l'hash viene ricalcolato e confrontato con `check_password_hash`.
- **SQL injection:** tutte le query usano i parametri `%s` (`cursor.execute(sql, parametri)`). L'input dell'utente non viene mai incollato dentro la stringa SQL.
- **Link via email:** il token è casuale (`secrets.token_urlsafe`) e nel database se ne salva solo l'hash SHA-256. Ha una scadenza (24 ore per l'attivazione, 60 minuti per il reset) e si può usare una volta sola.
- **Sessioni:** dopo il login il browser riceve un cookie `HttpOnly` con un token casuale, che scade dopo un'ora. Il logout lo cancella. Cambiando password o eliminando un utente si chiudono anche le sue sessioni.
- **Credenziali:** la password del database e dell'email stanno nel file `.env`, che è nel `.gitignore`. Su GitHub c'è solo `.env.example`.
- **Foto:** prima di salvarla, Pillow controlla che sia davvero un'immagine, la ridimensiona a massimo 600×600 e la converte in JPEG.

## 4. Registrazione con email di conferma

1. L'utente compila `/registrati`: l'account viene creato **disattivato** (`attivo = 0`).
2. L'app genera un token e manda un'email con il link `/conferma/<token>`.
3. Quando l'utente apre il link, l'account si attiva e il token viene cancellato.
4. Finché l'account non è attivo, il login risponde "Account non ancora attivato" e propone di rimandare il link.

Se nel `.env` manca il server SMTP, l'app è in **modalità sviluppo**: l'email viene salvata in `email_inviate/` e il link compare nel terminale.

## 5. Modello concettuale (E/R)

![Modello E/R](schema_ER.png)

| Relazione | Tipo | Significato |
|---|---|---|
| Studente – **possiede** – Foto | 1:1 | Uno studente ha al massimo una foto; ogni foto è di un solo studente (identificatore esterno). |
| Studente – **valutazione** – Materia | **N:M** | Uno studente ha voti in tante materie e ogni materia ha voti di tanti studenti. La relazione ha due attributi suoi: **voto** e **data**. |
| Utente – **riceve** – Token email | 1:N | Un utente può ricevere più link (conferma o reset); ogni link è di un solo utente. |
| Utente – **compie** – Attività | 1:N | Un utente compie tante operazioni che finiscono nel registro. |

Le cardinalità (min, max) si leggono dal lato dell'entità. Per esempio, (0,1) vicino a Studente vuol dire che uno studente partecipa a "possiede" da zero a una volta.

## 6. Modello logico (relazionale)

![Modello logico](modello_logico.png)

Nel passaggio da E/R a tabelle:
- la **1:1** diventa una chiave esterna che è anche chiave primaria: `foto_studenti.studente_id`;
- la **1:N** diventa una chiave esterna dal lato N: `token_email.utente_id` e `log_attivita.username`;
- la **N:M** diventa una **tabella ponte**, `voti`, con le due chiavi esterne `studente_id` e `materia_id` più gli attributi della relazione.

Lo schema in forma testuale (chiave primaria sottolineata, *corsivo* = chiave esterna):

- STUDENTI(<u>id</u>, nome, cognome, classe, indirizzo, data_nascita, email, media_voti)
- FOTO_STUDENTI(<u>*studente_id*</u>, dati, mime, dimensione)
- MATERIE(<u>id</u>, nome)
- VOTI(<u>id</u>, *studente_id*, *materia_id*, voto, data)
- UTENTI(<u>id</u>, username, email, password_hash, ruolo, attivo, creato)
- TOKEN_EMAIL(<u>token_hash</u>, *utente_id*, tipo, scadenza)
- LOG_ATTIVITA(<u>id</u>, *username*, azione, dettaglio, quando)

I collegamenti tra le tabelle li mantiene il codice. Per esempio `elimina_studente` cancella anche la sua foto e i suoi voti, ed `elimina_utente` cancella anche i suoi token. Il file `schema.sql` contiene il `CREATE TABLE` di ogni tabella.

### Due query della relazione N:M

La media di uno studente per ogni materia (`DB_tool.medie_per_materia`):

```sql
SELECT m.nome AS materia, AVG(v.voto) AS media, COUNT(*) AS n
FROM voti v JOIN materie m ON m.id = v.materia_id
WHERE v.studente_id = %s
GROUP BY m.nome ORDER BY m.nome
```

Quando si aggiunge o si elimina un voto, la media generale si aggiorna da sola (`DB_tool.aggiorna_media`):

```sql
SELECT AVG(voto) AS media FROM voti WHERE studente_id = %s
UPDATE studenti SET media_voti = %s WHERE id = %s
```

## 7. Pagine principali

| Rotta | Chi | Cosa fa |
|---|---|---|
| `/login`, `/registrati` | tutti | Accesso e registrazione |
| `/conferma/<token>`, `/reinvia-conferma` | tutti | Conferma dell'email |
| `/password-dimenticata`, `/reimposta-password/<token>` | tutti | Recupero password |
| `/dashboard` | loggati | Elenco studenti con ricerca, filtri e statistiche |
| `/dashboard/export.csv` | loggati | Esporta in CSV gli studenti filtrati |
| `/studenti/<id>` | loggati | Scheda dello studente con foto e voti per materia |
| `/studenti/nuovo`, `/studenti/<id>/modifica`, `/studenti/<id>/elimina` | gestori | CRUD degli studenti e delle foto |
| `/studenti/<id>/voti`, `/voti/<id>/elimina` | gestori | Aggiunge o elimina un voto |
| `/gestione` | gestori | Area gestori: account in attesa, materie, registro attività |
| `/utenti` | gestori | Gestione degli utenti e dei ruoli |
| `/azienda`, `/form` | loggati | Pagina aziendale e modulo di esempio |

## 8. Avvio

```bash
pip install -r requirements.txt
cp .env.example .env      # e poi si compilano i valori
python app.py
```

L'app parte su <http://localhost:5001>. Al primo avvio crea le tabelle che mancano, inserisce le materie di base e chiede i dati del primo gestore.
