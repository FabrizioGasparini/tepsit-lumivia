# Lumivia: documentazione

Lumivia è un gestionale web per gli studenti di una scuola, fatto in **Python con Flask** e **MySQL**.
Chi si registra conferma l'account via email. I **gestori** possono modificare tutti i dati, gli **utenti base** possono solo consultarli, gli **studenti** vedono solo la propria scheda.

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
| **Studente** (`studente`) | Vedere solo la propria scheda (voti, andamento, stampa). Viene assegnato da solo se ci si registra con l'email di uno studente, collegando `utenti.email` a `studenti.email` |
| **Gestore** (`admin`) | In più: creare, modificare ed eliminare studenti, foto, voti e materie; attivare, promuovere ed eliminare utenti; vedere il registro attività in `/gestione` |

I permessi sono controllati **sul server** con due decoratori, `login_richiesto` e `admin_richiesto`, più la funzione `solo_la_sua_scheda` che risponde 403 se uno studente prova ad aprire la scheda (o la foto) di un altro. Nascondere i bottoni non basta: se un utente base chiama a mano una rotta da gestore, viene rimandato alla dashboard.

## 3. Sicurezza

- **Password:** nel database c'è solo l'hash **PBKDF2-SHA256** con un *salt* casuale (`generate_password_hash` di Werkzeug). Al login l'hash viene ricalcolato e confrontato con `check_password_hash`.
- **SQL injection:** tutte le query usano i parametri `%s` (`cursor.execute(sql, parametri)`). L'input dell'utente non viene mai incollato dentro la stringa SQL.
- **Codice di verifica:** 6 cifre casuali generate con `secrets` (non con `random`, che è prevedibile). Nel database c'è solo l'hash SHA-256 di `id_utente:codice`: con l'id dentro, lo stesso codice di due utenti dà hash diversi. Vale 15 minuti, una volta sola, e dopo 5 tentativi sbagliati viene cancellato, così non si può provare a indovinarlo.
- **Link di reset password:** token casuale (`secrets.token_urlsafe`), salvato come hash SHA-256, valido 60 minuti e una volta sola.
- **Limite ai tentativi di login:** in un dizionario `login_sbagliati` l'app conta le password sbagliate per ogni username. Alla quinta l'username è bloccato per 5 minuti, anche con la password giusta. Il contatore vale anche per username che non esistono, così non si capisce quali esistono.
- **Sessioni:** dopo il login il browser riceve un cookie `HttpOnly` con un token casuale, che scade dopo un'ora. Il logout lo cancella. Cambiando password o eliminando un utente si chiudono anche le sue sessioni.
- **Credenziali:** la password del database e dell'email stanno nel file `.env`, che è nel `.gitignore`. Su GitHub c'è solo `.env.example`.
- **Foto:** prima di salvarla, Pillow controlla che sia davvero un'immagine, la ridimensiona a massimo 600×600 e la converte in JPEG.

## 4. Registrazione con codice di verifica

1. L'utente compila `/registrati`: l'account viene creato **disattivato** (`attivo = 0`).
2. L'app genera un codice di 6 cifre, ne salva l'hash in `token_email` (scadenza 15 minuti) e lo manda via email.
3. L'utente viene portato su `/verifica`, dove scrive il codice nelle 6 caselle. Il JavaScript passa da solo alla casella dopo, accetta il codice incollato e invia il modulo appena le cifre sono 6.
4. Il server confronta l'hash. Se il codice è sbagliato aumenta `tentativi` e dice quanti ne restano; al quinto errore il codice viene cancellato.
5. Se è giusto: l'account si attiva, il codice si cancella e l'utente entra subito nella dashboard.
6. Da `/verifica` si può chiedere un nuovo codice: quello vecchio smette di valere.

### Invito di uno studente da parte del gestore

1. Il gestore, dalla scheda dello studente (riquadro "Account dello studente") o con la spunta nel modulo "nuovo studente", manda l'invito.
2. L'app crea un account con ruolo `studente`, l'email dello studente, uno username ricavato dall'email (`marco.rossi`, oppure `marco.rossi2` se è già preso) e una password casuale che nessuno conosce. L'account è disattivato.
3. Allo studente arriva un'email con il link `/primo-accesso/<token>` (token salvato come hash, tipo `invito`, valido 7 giorni, una volta sola).
4. Aprendo il link sceglie la sua password: l'account si attiva e lo studente entra subito nella sua scheda.

Il gestore può rimandare l'invito finché lo studente non ha scelto la password; il link vecchio smette di valere.

Finché l'account non è attivo, il login risponde "Account non ancora attivato" e porta alla pagina di verifica.

Se nel `.env` manca il server SMTP, l'app è in **modalità sviluppo**: l'email viene salvata in `email_inviate/` e il codice compare nel terminale.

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
- UTENTI(<u>id</u>, username, email, password_hash, ruolo, attivo, creato) — `ruolo` è `admin`, `utente` o `studente`
- TOKEN_EMAIL(<u>token_hash</u>, *utente_id*, tipo, scadenza, tentativi) — `tipo` è `attivazione` (codice), `reset` o `invito`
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

La media generale non si scrive mai a mano: quando si aggiunge o si elimina un voto, `DB_tool.aggiorna_media` la ricalcola con una subquery (se lo studente non ha voti diventa `NULL`):

```sql
UPDATE studenti
SET media_voti = (SELECT AVG(voto) FROM voti WHERE studente_id = %s)
WHERE id = %s
```

All'avvio `DB_tool.ricalcola_medie` fa la stessa cosa per tutti gli studenti, così la media è sempre quella vera dei voti. Se ci sono studenti senza voti, l'app propone di generarne alcuni di esempio, vicini alla media che avevano prima.

### Il grafico dell'andamento

Per ogni materia la scheda mostra un piccolo grafico SVG costruito dal server (`punti_grafico` in `app.py`): l'asse x è la data del voto, l'asse y il voto. Tutte le materie usano lo stesso intervallo di date, così i grafici si possono confrontare tra loro; la linea tratteggiata è il 6.

## 7. Pagine principali

| Rotta | Chi | Cosa fa |
|---|---|---|
| `/login`, `/registrati` | tutti | Accesso e registrazione |
| `/verifica`, `/verifica/nuovo-codice`, `/reinvia-conferma` | tutti | Verifica dell'account con il codice |
| `/password-dimenticata`, `/reimposta-password/<token>` | tutti | Recupero password |
| `/dashboard` | loggati | Elenco studenti con ricerca, filtri e statistiche |
| `/dashboard/export.csv` | loggati | Esporta in CSV gli studenti filtrati |
| `/studenti/<id>` | loggati (lo studente solo la sua) | Scheda con foto, voti per materia, grafico dell'andamento e bottone Stampa |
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

L'app parte su <http://localhost:5001>. Al primo avvio crea le tabelle che mancano, inserisce le materie di base, propone i voti di esempio per chi non ne ha, ricalcola le medie e chiede i dati del primo gestore.
