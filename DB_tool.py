import os

import pymysql

# dati per collegarsi al database (la password si mette nel file .env)
DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "10.10.0.10"),
    "user": os.environ.get("DB_USER", "gasparini.fabrizio"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "database": os.environ.get("DB_NAME", "fgasparini"),
    "cursorclass": pymysql.cursors.DictCursor,
}

CAMPI_STUDENTE = ["nome", "cognome", "classe", "indirizzo", "data_nascita", "email", "media_voti"]


def connetti():
    return pymysql.connect(**DB_CONFIG)


def leggi(sql, parametri=None):
    with connetti() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, parametri)
            return cur.fetchall()


def scrivi(sql, parametri=None):
    with connetti() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, parametri)
            nuovo_id = cur.lastrowid
        conn.commit()
    return nuovo_id


def crea_tabelle():
    scrivi("""
        CREATE TABLE IF NOT EXISTS utenti (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(30) NOT NULL UNIQUE,
            email VARCHAR(100) NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL,
            ruolo ENUM('admin', 'utente') NOT NULL DEFAULT 'utente',
            attivo TINYINT(1) NOT NULL DEFAULT 0,
            creato TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) DEFAULT CHARSET=utf8mb4
    """)
    # se la tabella arriva dalla versione vecchia (senza email) aggiungo le colonne
    if not leggi("SHOW COLUMNS FROM utenti LIKE 'email'"):
        scrivi("ALTER TABLE utenti ADD COLUMN email VARCHAR(100) NULL UNIQUE AFTER username")
        scrivi("ALTER TABLE utenti ADD COLUMN attivo TINYINT(1) NOT NULL DEFAULT 1 AFTER ruolo")

    scrivi("""
        CREATE TABLE IF NOT EXISTS token_email (
            token_hash CHAR(64) PRIMARY KEY,
            utente_id INT NOT NULL,
            tipo ENUM('attivazione', 'reset') NOT NULL,
            scadenza DATETIME NOT NULL
        ) DEFAULT CHARSET=utf8mb4
    """)
    scrivi("""
        CREATE TABLE IF NOT EXISTS foto_studenti (
            studente_id INT PRIMARY KEY,
            dati MEDIUMBLOB NOT NULL,
            mime VARCHAR(50) NOT NULL,
            dimensione INT NOT NULL
        ) DEFAULT CHARSET=utf8mb4
    """)
    scrivi("""
        CREATE TABLE IF NOT EXISTS log_attivita (
            id INT AUTO_INCREMENT PRIMARY KEY,
            username VARCHAR(30),
            azione VARCHAR(30) NOT NULL,
            dettaglio VARCHAR(255) NOT NULL DEFAULT '',
            quando TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) DEFAULT CHARSET=utf8mb4
    """)


# ---------- studenti ----------

def conta_studenti():
    return leggi("SELECT COUNT(*) AS n FROM studenti")[0]["n"]


def elenco_classi():
    return [r["classe"] for r in leggi("SELECT DISTINCT classe FROM studenti ORDER BY classe")]


def elenco_indirizzi():
    return [r["indirizzo"] for r in leggi("SELECT DISTINCT indirizzo FROM studenti ORDER BY indirizzo")]


def cerca_studenti(q="", classe="", indirizzo="", media_min=None, media_max=None):
    # il LEFT JOIN serve solo a sapere se lo studente ha una foto
    sql = """SELECT s.*, f.studente_id IS NOT NULL AS ha_foto
             FROM studenti s LEFT JOIN foto_studenti f ON f.studente_id = s.id
             WHERE 1=1"""
    parametri = []

    if q:
        sql += " AND CONCAT(s.id, ' ', s.nome, ' ', s.cognome, ' ', s.email) LIKE %s"
        parametri.append("%" + q + "%")
    if classe:
        sql += " AND s.classe = %s"
        parametri.append(classe)
    if indirizzo:
        sql += " AND s.indirizzo = %s"
        parametri.append(indirizzo)
    if media_min is not None:
        sql += " AND s.media_voti >= %s"
        parametri.append(media_min)
    if media_max is not None:
        sql += " AND s.media_voti < %s"
        parametri.append(media_max)

    return leggi(sql + " ORDER BY s.cognome, s.nome", parametri)


def leggi_studente(id_studente):
    righe = leggi("""SELECT s.*, f.studente_id IS NOT NULL AS ha_foto
                     FROM studenti s LEFT JOIN foto_studenti f ON f.studente_id = s.id
                     WHERE s.id = %s""", (id_studente,))
    return righe[0] if righe else None


def statistiche():
    stats = leggi("""
        SELECT COUNT(*) AS totale, AVG(media_voti) AS media, COUNT(DISTINCT classe) AS classi,
               SUM(media_voti < 6) AS insuff,
               SUM(media_voti >= 6 AND media_voti < 7) AS sei,
               SUM(media_voti >= 7 AND media_voti < 8) AS sette,
               SUM(media_voti >= 8) AS otto
        FROM studenti
    """)[0]
    migliore = leggi("SELECT nome, cognome, media_voti FROM studenti ORDER BY media_voti DESC LIMIT 1")
    stats["migliore"] = migliore[0] if migliore else None

    # le quattro fasce della barra in dashboard (da = minimo incluso, a = massimo escluso)
    stats["fasce"] = [
        {"etichetta": "Sotto il 6", "da": None, "a": 6, "n": stats["insuff"] or 0, "tono": "insuff"},
        {"etichetta": "Da 6 a 7", "da": 6, "a": 7, "n": stats["sei"] or 0, "tono": "sei"},
        {"etichetta": "Da 7 a 8", "da": 7, "a": 8, "n": stats["sette"] or 0, "tono": "sette"},
        {"etichetta": "8 e oltre", "da": 8, "a": None, "n": stats["otto"] or 0, "tono": "otto"},
    ]
    return stats


def crea_studente(dati):
    return scrivi("""INSERT INTO studenti (nome, cognome, classe, indirizzo, data_nascita, email, media_voti)
                     VALUES (%s, %s, %s, %s, %s, %s, %s)""", [dati[c] for c in CAMPI_STUDENTE])


def aggiorna_studente(id_studente, dati):
    scrivi("""UPDATE studenti SET nome=%s, cognome=%s, classe=%s, indirizzo=%s,
              data_nascita=%s, email=%s, media_voti=%s WHERE id=%s""",
           [dati[c] for c in CAMPI_STUDENTE] + [id_studente])


def elimina_studente(id_studente):
    scrivi("DELETE FROM foto_studenti WHERE studente_id = %s", (id_studente,))
    scrivi("DELETE FROM studenti WHERE id = %s", (id_studente,))


# ---------- foto (salvate nel db come BLOB) ----------

def salva_foto(id_studente, dati, mime):
    # REPLACE: se la foto c'è già la sostituisce
    scrivi("REPLACE INTO foto_studenti (studente_id, dati, mime, dimensione) VALUES (%s, %s, %s, %s)",
           (id_studente, dati, mime, len(dati)))


def leggi_foto(id_studente):
    righe = leggi("SELECT dati, mime FROM foto_studenti WHERE studente_id = %s", (id_studente,))
    return righe[0] if righe else None


def elimina_foto(id_studente):
    scrivi("DELETE FROM foto_studenti WHERE studente_id = %s", (id_studente,))


def conta_foto():
    return leggi("SELECT COUNT(*) AS n FROM foto_studenti")[0]["n"]


# ---------- utenti ----------

def crea_utente(username, password_hash, ruolo="utente", email=None, attivo=False):
    return scrivi("INSERT INTO utenti (username, email, password_hash, ruolo, attivo) VALUES (%s, %s, %s, %s, %s)",
                  (username, email, password_hash, ruolo, attivo))


def leggi_utente(id_utente):
    righe = leggi("SELECT id, username, email, ruolo, attivo, creato FROM utenti WHERE id = %s", (id_utente,))
    return righe[0] if righe else None


def leggi_utente_per_username(username):
    righe = leggi("SELECT * FROM utenti WHERE username = %s", (username,))
    return righe[0] if righe else None


def leggi_utente_per_email(email):
    righe = leggi("SELECT * FROM utenti WHERE email = %s", (email,))
    return righe[0] if righe else None


def elenco_utenti():
    return leggi("SELECT id, username, email, ruolo, attivo, creato FROM utenti ORDER BY attivo, ruolo, username")


def conta_admin():
    return leggi("SELECT COUNT(*) AS n FROM utenti WHERE ruolo = 'admin'")[0]["n"]


def cambia_ruolo(id_utente, ruolo):
    scrivi("UPDATE utenti SET ruolo = %s WHERE id = %s", (ruolo, id_utente))


def attiva_utente(id_utente):
    scrivi("UPDATE utenti SET attivo = 1 WHERE id = %s", (id_utente,))


def aggiorna_password(id_utente, password_hash):
    scrivi("UPDATE utenti SET password_hash = %s WHERE id = %s", (password_hash, id_utente))


def elimina_utente(id_utente):
    scrivi("DELETE FROM token_email WHERE utente_id = %s", (id_utente,))
    scrivi("DELETE FROM utenti WHERE id = %s", (id_utente,))


# ---------- token per i link nelle email ----------

def salva_token(utente_id, tipo, token_hash, minuti):
    # tengo solo l'ultimo link inviato
    scrivi("DELETE FROM token_email WHERE utente_id = %s AND tipo = %s", (utente_id, tipo))
    scrivi("INSERT INTO token_email (token_hash, utente_id, tipo, scadenza) VALUES (%s, %s, %s, NOW() + INTERVAL %s MINUTE)",
           (token_hash, utente_id, tipo, minuti))


def utente_da_token(token_hash, tipo):
    # restituisce l'id dell'utente se il token esiste e non è scaduto
    righe = leggi("SELECT utente_id FROM token_email WHERE token_hash = %s AND tipo = %s AND scadenza > NOW()",
                  (token_hash, tipo))
    return righe[0]["utente_id"] if righe else None


def elimina_token(token_hash):
    scrivi("DELETE FROM token_email WHERE token_hash = %s", (token_hash,))


# ---------- registro attività ----------

def registra_attivita(username, azione, dettaglio=""):
    scrivi("INSERT INTO log_attivita (username, azione, dettaglio) VALUES (%s, %s, %s)",
           (username, azione, dettaglio[:255]))


def ultime_attivita():
    # la data come testo, perché il template ne prende l'ora con [11:16]
    return leggi("""SELECT username, azione, dettaglio, DATE_FORMAT(quando, '%Y-%m-%d %H:%i') AS quando
                    FROM log_attivita ORDER BY id DESC LIMIT 40""")
