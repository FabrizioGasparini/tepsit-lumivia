import os
import random
from datetime import date, timedelta

import pymysql

# dati per collegarsi al database (la password si mette nel file .env)
DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASSWORD", ""),
    "database": os.environ.get("DB_NAME", "fgasparini"),
    "cursorclass": pymysql.cursors.DictCursor,
}

# media_voti non è nella lista: non si scrive a mano, la calcola aggiorna_media() dai voti
CAMPI_STUDENTE = ["nome", "cognome", "classe", "indirizzo", "data_nascita", "email"]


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
            ruolo ENUM('admin', 'utente', 'studente') NOT NULL DEFAULT 'utente',
            attivo TINYINT(1) NOT NULL DEFAULT 0,
            creato TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) DEFAULT CHARSET=utf8mb4
    """)
    # se la tabella arriva dalla versione vecchia (senza email) aggiungo le colonne
    if not leggi("SHOW COLUMNS FROM utenti LIKE 'email'"):
        scrivi("ALTER TABLE utenti ADD COLUMN email VARCHAR(100) NULL UNIQUE AFTER username")
        scrivi("ALTER TABLE utenti ADD COLUMN attivo TINYINT(1) NOT NULL DEFAULT 1 AFTER ruolo")
    # il ruolo "studente" è arrivato dopo: se manca lo aggiungo all'ENUM
    if "studente" not in leggi("SHOW COLUMNS FROM utenti LIKE 'ruolo'")[0]["Type"]:
        scrivi("ALTER TABLE utenti MODIFY ruolo ENUM('admin', 'utente', 'studente') NOT NULL DEFAULT 'utente'")

    scrivi("""
        CREATE TABLE IF NOT EXISTS token_email (
            token_hash CHAR(64) PRIMARY KEY,
            utente_id INT NOT NULL,
            tipo ENUM('attivazione', 'reset', 'invito') NOT NULL,
            scadenza DATETIME NOT NULL,
            tentativi INT NOT NULL DEFAULT 0
        ) DEFAULT CHARSET=utf8mb4
    """)
    # l'invito degli studenti è arrivato dopo: se manca lo aggiungo all'ENUM
    if "invito" not in leggi("SHOW COLUMNS FROM token_email LIKE 'tipo'")[0]["Type"]:
        scrivi("ALTER TABLE token_email MODIFY tipo ENUM('attivazione', 'reset', 'invito') NOT NULL")
    # la versione con i link non aveva il contatore dei tentativi
    if not leggi("SHOW COLUMNS FROM token_email LIKE 'tentativi'"):
        scrivi("ALTER TABLE token_email ADD COLUMN tentativi INT NOT NULL DEFAULT 0")
    scrivi("""
        CREATE TABLE IF NOT EXISTS foto_studenti (
            studente_id INT PRIMARY KEY,
            dati MEDIUMBLOB NOT NULL,
            mime VARCHAR(50) NOT NULL,
            dimensione INT NOT NULL
        ) DEFAULT CHARSET=utf8mb4
    """)
    # materie e voti: relazione N a N tra studenti e materie.
    # la tabella voti fa da "ponte" e ha anche i suoi attributi (voto e data)
    scrivi("""
        CREATE TABLE IF NOT EXISTS materie (
            id INT AUTO_INCREMENT PRIMARY KEY,
            nome VARCHAR(50) NOT NULL UNIQUE
        ) DEFAULT CHARSET=utf8mb4
    """)
    scrivi("""
        CREATE TABLE IF NOT EXISTS voti (
            id INT AUTO_INCREMENT PRIMARY KEY,
            studente_id INT NOT NULL,
            materia_id INT NOT NULL,
            voto DECIMAL(4,2) NOT NULL,
            data DATE NOT NULL
        ) DEFAULT CHARSET=utf8mb4
    """)
    if not leggi("SELECT id FROM materie LIMIT 1"):
        for nome in ["Italiano", "Storia", "Inglese", "Matematica", "Informatica", "Sistemi e reti", "TPSIT"]:
            scrivi("INSERT INTO materie (nome) VALUES (%s)", (nome,))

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


def studente_per_email(email):
    # serve al ruolo "studente": collega l'account alla sua scheda tramite l'email
    righe = leggi("SELECT id FROM studenti WHERE email = %s LIMIT 1", (email,))
    return righe[0]["id"] if righe else None


def crea_studente(dati):
    return scrivi("""INSERT INTO studenti (nome, cognome, classe, indirizzo, data_nascita, email)
                     VALUES (%s, %s, %s, %s, %s, %s)""", [dati[c] for c in CAMPI_STUDENTE])


def aggiorna_studente(id_studente, dati):
    scrivi("""UPDATE studenti SET nome=%s, cognome=%s, classe=%s, indirizzo=%s,
              data_nascita=%s, email=%s WHERE id=%s""",
           [dati[c] for c in CAMPI_STUDENTE] + [id_studente])


def elimina_studente(id_studente):
    scrivi("DELETE FROM voti WHERE studente_id = %s", (id_studente,))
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


# ---------- materie e voti (relazione N a N) ----------

def elenco_materie():
    # per ogni materia conto quanti voti ci sono
    return leggi("""SELECT m.id, m.nome, COUNT(v.id) AS n_voti
                    FROM materie m LEFT JOIN voti v ON v.materia_id = m.id
                    GROUP BY m.id, m.nome ORDER BY m.nome""")


def leggi_materia(id_materia):
    righe = leggi("SELECT * FROM materie WHERE id = %s", (id_materia,))
    return righe[0] if righe else None


def leggi_materia_per_nome(nome):
    righe = leggi("SELECT * FROM materie WHERE nome = %s", (nome,))
    return righe[0] if righe else None


def crea_materia(nome):
    return scrivi("INSERT INTO materie (nome) VALUES (%s)", (nome,))


def elimina_materia(id_materia):
    # prima tolgo i voti, poi ricalcolo la media degli studenti che li avevano
    studenti = leggi("SELECT DISTINCT studente_id FROM voti WHERE materia_id = %s", (id_materia,))
    scrivi("DELETE FROM voti WHERE materia_id = %s", (id_materia,))
    scrivi("DELETE FROM materie WHERE id = %s", (id_materia,))
    for r in studenti:
        aggiorna_media(r["studente_id"])


def voti_studente(id_studente):
    return leggi("""SELECT v.id, v.voto, v.data, m.nome AS materia
                    FROM voti v JOIN materie m ON m.id = v.materia_id
                    WHERE v.studente_id = %s ORDER BY m.nome, v.data""", (id_studente,))


def medie_per_materia(id_studente):
    return leggi("""SELECT m.nome AS materia, AVG(v.voto) AS media, COUNT(*) AS n
                    FROM voti v JOIN materie m ON m.id = v.materia_id
                    WHERE v.studente_id = %s GROUP BY m.nome ORDER BY m.nome""", (id_studente,))


def aggiungi_voto(id_studente, id_materia, voto, data):
    scrivi("INSERT INTO voti (studente_id, materia_id, voto, data) VALUES (%s, %s, %s, %s)",
           (id_studente, id_materia, voto, data))
    aggiorna_media(id_studente)


def leggi_voto(id_voto):
    righe = leggi("SELECT * FROM voti WHERE id = %s", (id_voto,))
    return righe[0] if righe else None


def elimina_voto(id_voto):
    voto = leggi_voto(id_voto)
    scrivi("DELETE FROM voti WHERE id = %s", (id_voto,))
    aggiorna_media(voto["studente_id"])


def aggiorna_media(id_studente):
    # la media è sempre quella vera dei voti (NULL se lo studente non ha ancora voti)
    scrivi("""UPDATE studenti SET media_voti = (SELECT AVG(voto) FROM voti WHERE studente_id = %s)
              WHERE id = %s""", (id_studente, id_studente))


def ricalcola_medie():
    # all'avvio rimetto in ordine le medie di tutti gli studenti
    scrivi("UPDATE studenti s SET media_voti = (SELECT AVG(v.voto) FROM voti v WHERE v.studente_id = s.id)")


def genera_voti_esempio(studente):
    # 3 voti per materia, sparsi intorno alla media che lo studente aveva prima (o 6,5)
    centro = float(studente["media_voti"] or 6.5)
    inizio = date(date.today().year if date.today().month >= 9 else date.today().year - 1, 9, 15)
    giorni = max((date.today() - inizio).days, 1)
    for materia in leggi("SELECT id FROM materie"):
        for _ in range(3):
            voto = round(random.gauss(centro, 0.9) * 4) / 4   # a quarti: 6, 6.25 (6+), 6.5, 6.75 (7-)
            voto = min(10, max(3, voto))
            giorno = inizio + timedelta(days=random.randint(0, giorni))
            scrivi("INSERT INTO voti (studente_id, materia_id, voto, data) VALUES (%s, %s, %s, %s)",
                   (studente["id"], materia["id"], voto, giorno))


def studenti_senza_voti():
    return leggi("""SELECT id, nome, cognome, media_voti FROM studenti
                    WHERE id NOT IN (SELECT studente_id FROM voti)""")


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


# ---------- token nelle email (codice di verifica e link di reset) ----------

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


def leggi_codice(utente_id):
    # il codice di verifica ancora valido dell'utente, con i secondi che mancano alla scadenza
    righe = leggi("""SELECT token_hash, tentativi, TIMESTAMPDIFF(SECOND, NOW(), scadenza) AS secondi
                     FROM token_email WHERE utente_id = %s AND tipo = 'attivazione' AND scadenza > NOW()""",
                  (utente_id,))
    return righe[0] if righe else None


def aggiungi_tentativo(token_hash):
    # conto i codici sbagliati e restituisco quanti sono
    scrivi("UPDATE token_email SET tentativi = tentativi + 1 WHERE token_hash = %s", (token_hash,))
    return leggi("SELECT tentativi FROM token_email WHERE token_hash = %s", (token_hash,))[0]["tentativi"]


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
