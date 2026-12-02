-- Tabelle del database fgasparini.
-- Non serve lanciare questo file: le tabelle (tranne studenti) le crea l'app al primo avvio
-- con DB_tool.crea_tabelle(). Questo file serve solo a vedere la struttura.

USE fgasparini;

-- Tabella già presente: gli studenti della scuola.
-- media_voti non si scrive a mano: è sempre AVG(voto) dei suoi voti (NULL se non ne ha).
CREATE TABLE IF NOT EXISTS studenti (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    nome         VARCHAR(50),
    cognome      VARCHAR(50),
    classe       VARCHAR(5),
    indirizzo    VARCHAR(50),
    data_nascita DATE,
    email        VARCHAR(100),
    media_voti   DECIMAL(4,2)
) DEFAULT CHARSET=utf8mb4;

-- Account dell'app.
--   password_hash: hash pbkdf2:sha256 con salt, mai la password in chiaro
--   ruolo:  admin = gestore (CRUD), utente = utente base (sola lettura),
--           studente = vede solo la scheda con la sua stessa email
--   attivo: 0 finché l'utente non apre il link nell'email di conferma
CREATE TABLE IF NOT EXISTS utenti (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    username      VARCHAR(30)  NOT NULL UNIQUE,
    email         VARCHAR(100) NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    ruolo         ENUM('admin', 'utente', 'studente') NOT NULL DEFAULT 'utente',
    attivo        TINYINT(1) NOT NULL DEFAULT 0,
    creato        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) DEFAULT CHARSET=utf8mb4;

-- Codici di verifica e link di reset inviati per email. Relazione 1:N con utenti.
-- Si salva solo l'hash SHA-256: il codice (o il token del link) esiste solo nell'email.
--   tentativi: quante volte è stato inserito un codice sbagliato (al quinto il codice si cancella)
CREATE TABLE IF NOT EXISTS token_email (
    token_hash CHAR(64) PRIMARY KEY,
    utente_id  INT NOT NULL,              -- -> utenti.id
    tipo       ENUM('attivazione', 'reset', 'invito') NOT NULL,
    scadenza   DATETIME NOT NULL,
    tentativi  INT NOT NULL DEFAULT 0
) DEFAULT CHARSET=utf8mb4;

-- Foto degli studenti salvate come BLOB. Relazione 1:1 con studenti.
CREATE TABLE IF NOT EXISTS foto_studenti (
    studente_id INT PRIMARY KEY,          -- -> studenti.id
    dati        MEDIUMBLOB  NOT NULL,     -- i byte dell'immagine JPEG
    mime        VARCHAR(50) NOT NULL,     -- image/jpeg
    dimensione  INT         NOT NULL      -- in byte
) DEFAULT CHARSET=utf8mb4;

-- Materie scolastiche.
CREATE TABLE IF NOT EXISTS materie (
    id   INT AUTO_INCREMENT PRIMARY KEY,
    nome VARCHAR(50) NOT NULL UNIQUE
) DEFAULT CHARSET=utf8mb4;

-- Voti: tabella ponte della relazione N:M tra studenti e materie,
-- con i suoi attributi (il voto e la data).
CREATE TABLE IF NOT EXISTS voti (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    studente_id INT NOT NULL,             -- -> studenti.id
    materia_id  INT NOT NULL,             -- -> materie.id
    voto        DECIMAL(4,2) NOT NULL,
    data        DATE NOT NULL
) DEFAULT CHARSET=utf8mb4;

-- Registro delle operazioni (visibile nell'area gestori). Relazione 1:N con utenti (username).
CREATE TABLE IF NOT EXISTS log_attivita (
    id        INT AUTO_INCREMENT PRIMARY KEY,
    username  VARCHAR(30),
    azione    VARCHAR(30) NOT NULL,
    dettaglio VARCHAR(255) NOT NULL DEFAULT '',
    quando    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) DEFAULT CHARSET=utf8mb4;
