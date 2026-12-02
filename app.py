import csv
import hashlib
import io
import os
import secrets
import time
from datetime import date
from functools import wraps
from getpass import getpass

from dotenv import load_dotenv
load_dotenv()  # legge password e impostazioni dal file .env (prima di importare DB_tool)

from flask import Flask, Response, abort, flash, jsonify, redirect, render_template, request, url_for
from PIL import Image
from werkzeug.security import check_password_hash, generate_password_hash

import DB_tool
import mail_tool
from dati_azienda import dati_azienda

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # foto al massimo di 5 MB

DURATA_SESSIONE = 3600  # 1 ora
TENTATIVI_LOGIN = 5     # password sbagliate prima del blocco
BLOCCO_LOGIN = 5 * 60   # durata del blocco: 5 minuti
login_sbagliati = {}    # username -> {"errori": ..., "bloccato_fino": ...}
sessioni = {}           # token -> {"id_utente": ..., "scadenza": ...}
dati_riepilogo = {}


# ---------- sessioni e permessi ----------

def utente_loggato():
    token = request.cookies.get("token")
    sessione = sessioni.get(token)
    if not sessione:
        return None
    if time.time() > sessione["scadenza"]:
        del sessioni[token]
        return None
    # rileggo l'utente dal db così se cambia ruolo si vede subito
    utente = DB_tool.leggi_utente(sessione["id_utente"])
    if not utente or not utente["attivo"]:
        return None
    return utente


def apri_sessione(risposta, id_utente):
    token = secrets.token_urlsafe(32)
    sessioni[token] = {"id_utente": id_utente, "scadenza": time.time() + DURATA_SESSIONE}
    risposta.set_cookie("token", token, max_age=DURATA_SESSIONE, httponly=True, samesite="Lax")
    return risposta


def chiudi_sessioni(id_utente):
    for token in [t for t, s in sessioni.items() if s["id_utente"] == id_utente]:
        del sessioni[token]


def login_richiesto(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not utente_loggato():
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def admin_richiesto(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        utente = utente_loggato()
        if not utente:
            return redirect(url_for("login"))
        if utente["ruolo"] != "admin":
            flash("Questa pagina è solo per i gestori.", "errore")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return wrapper


def registra(azione, dettaglio="", username=None):
    # scrive nel registro attività chi ha fatto cosa
    if username is None:
        utente = utente_loggato()
        username = utente["username"] if utente else None
    DB_tool.registra_attivita(username, azione, dettaglio)


@app.context_processor
def utente_nei_template():
    return {"utente_corrente": utente_loggato(), "versione": versione_file_statici()}


def versione_file_statici():
    # numero che cambia ogni volta che modifico CSS o JS: lo aggiungo al link (app.css?v=...)
    # così il browser scarica il file nuovo invece di usare quello vecchio salvato in cache
    cartella = os.path.join(app.root_path, "static")
    return int(max(os.path.getmtime(os.path.join(cartella, f)) for f in ("css/app.css", "js/app.js")))


@app.template_filter("data_it")
def data_it(data):
    if not data:
        return ""
    if isinstance(data, str):
        data = date.fromisoformat(data[:10])
    return data.strftime("%d/%m/%Y")


@app.template_filter("eta")
def eta(nascita):
    oggi = date.today()
    return oggi.year - nascita.year - ((oggi.month, oggi.day) < (nascita.month, nascita.day))


@app.errorhandler(404)
def non_trovato(e):
    return render_template("errore.html", codice=404, messaggio="La pagina che cerchi non esiste."), 404


@app.errorhandler(403)
def vietato(e):
    return render_template("errore.html", codice=403, messaggio=e.description), 403


def solo_la_sua_scheda(id_studente):
    # uno studente può vedere solo la sua scheda (quella con la sua stessa email)
    utente = utente_loggato()
    if utente["ruolo"] == "studente" and DB_tool.studente_per_email(utente["email"]) != id_studente:
        abort(403, "Puoi vedere solo la tua scheda.")


@app.errorhandler(413)
def file_troppo_grande(e):
    flash("La foto è troppo grande: massimo 5 MB.", "errore")
    return redirect(request.path)


# ---------- password e link via email ----------

def hash_password(password):
    # pbkdf2 + sha256 con salt casuale: nel db non finisce mai la password vera
    return generate_password_hash(password, method="pbkdf2:sha256")


def controlla_password(password, conferma):
    errori = []
    if len(password) < 8:
        errori.append("La password deve avere almeno 8 caratteri.")
    if password.isalpha() or password.isdigit():
        errori.append("La password non può essere fatta solo di lettere o solo di numeri.")
    if password != conferma:
        errori.append("Le due password non coincidono.")
    return errori


def email_valida(email):
    return "@" in email and "." in email.split("@")[-1] and " " not in email


def hash_token(token):
    # nel db salvo solo l'hash del token, il token vero c'è solo nell'email
    return hashlib.sha256(token.encode()).hexdigest()


MINUTI_CODICE = 15      # il codice di verifica vale 15 minuti
TENTATIVI_CODICE = 5    # dopo 5 codici sbagliati bisogna chiederne uno nuovo


def hash_codice(id_utente, codice):
    # il codice ha solo 6 cifre, quindi nell'hash metto anche l'id dell'utente
    return hash_token(f"{id_utente}:{codice}")


def invia_codice(utente):
    codice = f"{secrets.randbelow(1_000_000):06d}"   # 6 cifre casuali, es. 042913
    DB_tool.salva_token(utente["id"], "attivazione", hash_codice(utente["id"], codice), MINUTI_CODICE)
    mail_tool.invia_codice(utente["email"], utente["username"], codice)


GIORNI_INVITO = 7  # il link dell'invito vale una settimana


def username_libero(email):
    # dall'email "marco.rossi@scuola.it" ricavo "marco.rossi" (o "marco.rossi2" se è già preso)
    base = "".join(c for c in email.split("@")[0].lower() if c.isalnum() or c in "._-")[:26] or "studente"
    username, n = base, 1
    while DB_tool.leggi_utente_per_username(username):
        n += 1
        username = f"{base}{n}"
    return username


def invita_studente(studente):
    # crea (se serve) l'account dello studente e gli manda il link per scegliere la password
    utente = DB_tool.leggi_utente_per_email(studente["email"])
    if utente and utente["attivo"]:
        return f"{studente['nome']} ha già un account attivo ({utente['username']})."
    if not utente:
        # password casuale che nessuno conosce: quella vera la sceglie lo studente dal link
        password_finta = hash_password(secrets.token_urlsafe(32))
        id_utente = DB_tool.crea_utente(username_libero(studente["email"]), password_finta, "studente", studente["email"], False)
        utente = DB_tool.leggi_utente(id_utente)

    token = secrets.token_urlsafe(32)
    DB_tool.salva_token(utente["id"], "invito", hash_token(token), GIORNI_INVITO * 24 * 60)
    link = url_for("primo_accesso", token=token, _external=True)
    try:
        mail_tool.invia_invito(studente["email"], studente["nome"], utente["username"], link)
    except mail_tool.ErroreMail as e:
        print(e)
        return "Non è stato possibile inviare l'email di invito, riprova."
    registra("invito studente", f"{studente['nome']} {studente['cognome']} ({utente['username']})")
    return None


def invia_link_reset(utente):
    token = secrets.token_urlsafe(32)
    DB_tool.salva_token(utente["id"], "reset", hash_token(token), 60)
    link = url_for("reimposta_password", token=token, _external=True)
    mail_tool.invia_reset(utente["email"], utente["username"], link)


def pagina_messaggio(simbolo, titolo, testo, azione=None):
    return render_template("messaggio.html", simbolo=simbolo, titolo=titolo, testo=testo,
                           azione=azione, sviluppo=mail_tool.modalita_sviluppo())


# ---------- login, registrazione, logout ----------

@app.route("/")
def index():
    return redirect(url_for("login"))


@app.route("/login", methods=["GET"])
def login():
    if utente_loggato():
        return redirect(url_for("dashboard"))
    return render_template("login.html")


@app.route("/login", methods=["POST"])
def login_post():
    dati = request.get_json()
    username = dati.get("username", "").strip()
    password = dati.get("password", "")

    # se questo username ha sbagliato troppe volte è bloccato per qualche minuto
    stato = login_sbagliati.get(username.lower(), {"errori": 0, "bloccato_fino": 0})
    if time.time() < stato["bloccato_fino"]:
        minuti = int((stato["bloccato_fino"] - time.time()) // 60) + 1
        return jsonify({"errore": f"Troppi tentativi sbagliati: riprova tra {minuti} minut{'o' if minuti == 1 else 'i'}.",
                        "attesa": int(stato["bloccato_fino"] - time.time()) + 1}), 429

    utente = DB_tool.leggi_utente_per_username(username)
    if not utente or not check_password_hash(utente["password_hash"], password):
        # conto l'errore anche se l'username non esiste, così non si capisce quali esistono
        stato["errori"] += 1
        if stato["errori"] >= TENTATIVI_LOGIN:
            stato = {"errori": 0, "bloccato_fino": time.time() + BLOCCO_LOGIN}
            login_sbagliati[username.lower()] = stato
            return jsonify({"errore": "Troppi tentativi sbagliati: account bloccato per 5 minuti.", "attesa": BLOCCO_LOGIN}), 429
        login_sbagliati[username.lower()] = stato
        rimasti = TENTATIVI_LOGIN - stato["errori"]
        return jsonify({"errore": f"Credenziali errate. {rimasti} tentativ{'o' if rimasti == 1 else 'i'} prima del blocco."}), 401

    login_sbagliati.pop(username.lower(), None)  # login riuscito: azzero il contatore
    if not utente["attivo"]:
        return jsonify({"errore": "Account non ancora attivato: inserisci il codice che ti abbiamo mandato via email.",
                        "reinvia": url_for("verifica", email=utente["email"])}), 403

    return apri_sessione(jsonify({"redirect": url_for("dashboard")}), utente["id"])


@app.route("/registrati", methods=["GET", "POST"])
def registrati():
    if request.method == "GET":
        return render_template("registrati.html", errori=[], username="", email="")

    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    errori = []
    if len(username) < 3 or len(username) > 30 or " " in username:
        errori.append("Lo username deve avere da 3 a 30 caratteri, senza spazi.")
    elif DB_tool.leggi_utente_per_username(username):
        errori.append("Questo username è già usato.")
    if not email_valida(email):
        errori.append("Inserisci un'email valida.")
    elif DB_tool.leggi_utente_per_email(email):
        errori.append("Esiste già un account con questa email.")
    errori += controlla_password(password, request.form.get("conferma", ""))

    if errori:
        return render_template("registrati.html", errori=errori, username=username, email=email), 400

    # l'account nasce disattivato: si attiva con il codice che arriva via email
    # se l'email è quella di uno studente, l'account diventa "studente" e vedrà solo la sua scheda
    ruolo = "studente" if DB_tool.studente_per_email(email) else "utente"
    id_utente = DB_tool.crea_utente(username, hash_password(password), ruolo, email, False)
    try:
        invia_codice(DB_tool.leggi_utente(id_utente))
    except mail_tool.ErroreMail as e:
        print(e)
        DB_tool.elimina_utente(id_utente)  # senza email non potrebbe mai attivarlo
        errori.append("Non è stato possibile inviare l'email di conferma, riprova.")
        return render_template("registrati.html", errori=errori, username=username, email=email), 400

    registra("registrazione", email, username)
    return redirect(url_for("verifica", email=email))


def pagina_verifica(email, errore=None, stato=200):
    # passo al template anche quanti secondi mancano alla scadenza del codice (per il conto alla rovescia)
    utente = DB_tool.leggi_utente_per_email(email)
    codice = DB_tool.leggi_codice(utente["id"]) if utente else None
    return render_template("verifica.html", email=email, errore=errore,
                           secondi=codice["secondi"] if codice else 0,
                           sviluppo=mail_tool.modalita_sviluppo()), stato


@app.route("/verifica", methods=["GET", "POST"])
def verifica():
    email = request.values.get("email", "").strip().lower()
    if not email_valida(email):
        return redirect(url_for("reinvia_conferma"))
    if request.method == "GET":
        return pagina_verifica(email)

    codice = request.form.get("codice", "").strip()
    utente = DB_tool.leggi_utente_per_email(email)
    if utente and utente["attivo"]:
        flash("Il tuo account è già attivo: accedi pure.", "ok")
        return redirect(url_for("login"))

    attivo = DB_tool.leggi_codice(utente["id"]) if utente else None
    if not attivo:
        return pagina_verifica(email, "Il codice è scaduto o non è mai stato inviato: chiedine uno nuovo.", 400)
    if not secrets.compare_digest(hash_codice(utente["id"], codice), attivo["token_hash"]):
        rimasti = TENTATIVI_CODICE - DB_tool.aggiungi_tentativo(attivo["token_hash"])
        if rimasti <= 0:
            DB_tool.elimina_token(attivo["token_hash"])   # troppi tentativi: il codice non vale più
            return pagina_verifica(email, "Troppi tentativi sbagliati: chiedi un nuovo codice.", 400)
        return pagina_verifica(email, f"Codice sbagliato, ti {'resta' if rimasti == 1 else 'restano'} "
                                      f"{rimasti} {'tentativo' if rimasti == 1 else 'tentativi'}.", 400)

    # codice giusto: attivo l'account e lo faccio entrare subito
    DB_tool.elimina_token(attivo["token_hash"])
    DB_tool.attiva_utente(utente["id"])
    registra("conferma email", "account attivato con il codice", utente["username"])
    flash(f"Benvenuto {utente['username']}, il tuo account è attivo!", "ok")
    return apri_sessione(redirect(url_for("dashboard")), utente["id"])


@app.route("/verifica/nuovo-codice", methods=["POST"])
def nuovo_codice():
    email = request.form.get("email", "").strip().lower()
    utente = DB_tool.leggi_utente_per_email(email)
    if utente and not utente["attivo"]:
        try:
            invia_codice(utente)
        except mail_tool.ErroreMail as e:
            print(e)
    # stesso messaggio in ogni caso, così non si scopre quali email sono registrate
    flash("Se l'account esiste e non è ancora attivo, ti abbiamo mandato un nuovo codice.", "ok")
    return redirect(url_for("verifica", email=email))


@app.route("/reinvia-conferma", methods=["GET", "POST"])
def reinvia_conferma():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        if email_valida(email):
            return nuovo_codice()
        errori = ["Inserisci un'email valida."]
    else:
        email, errori = "", []
    return render_template("richiesta_email.html", titolo="Non hai ricevuto il codice?",
                           testo="Inserisci l'email con cui ti sei registrato: ti mandiamo un nuovo codice.",
                           bottone="Invia un nuovo codice", errori=errori, email=email, azione=request.path)


@app.route("/password-dimenticata", methods=["GET", "POST"])
def password_dimenticata():
    titolo, testo, bottone = ("Password dimenticata",
                              "Inserisci l'email del tuo account: ti mandiamo un link per cambiarla.",
                              "Invia il link")

    email = request.form.get("email", "").strip().lower()
    if request.method == "GET" or not email_valida(email):
        errori = ["Inserisci un'email valida."] if request.method == "POST" else []
        return render_template("richiesta_email.html", titolo=titolo, testo=testo, bottone=bottone,
                               errori=errori, email=email, azione=request.path)

    utente = DB_tool.leggi_utente_per_email(email)
    if utente and utente["attivo"]:
        try:
            invia_link_reset(utente)
        except mail_tool.ErroreMail as e:
            print(e)

    # rispondo sempre uguale, così non si scopre quali email sono registrate
    return pagina_messaggio("busta", "Controlla la tua email",
                            f"Se esiste un account con {email}, riceverai a breve un'email con le istruzioni.")


@app.route("/reimposta-password/<token>", methods=["GET", "POST"])
def reimposta_password(token):
    id_utente = DB_tool.utente_da_token(hash_token(token), "reset")
    if not id_utente:
        return pagina_messaggio("attenzione", "Link non valido",
                                "Il link per cambiare password è scaduto oppure è già stato usato.",
                                (url_for("password_dimenticata"), "Richiedi un nuovo link")), 400

    if request.method == "GET":
        return render_template("reimposta_password.html", errori=[])

    password = request.form.get("password", "")
    errori = controlla_password(password, request.form.get("conferma", ""))
    if errori:
        return render_template("reimposta_password.html", errori=errori), 400

    DB_tool.elimina_token(hash_token(token))
    DB_tool.aggiorna_password(id_utente, hash_password(password))
    chiudi_sessioni(id_utente)  # lo faccio uscire da tutti i dispositivi
    registra("reset password", "password cambiata", DB_tool.leggi_utente(id_utente)["username"])
    flash("Password aggiornata, ora puoi accedere.", "ok")
    return redirect(url_for("login"))


@app.route("/primo-accesso/<token>", methods=["GET", "POST"])
def primo_accesso(token):
    id_utente = DB_tool.utente_da_token(hash_token(token), "invito")
    if not id_utente:
        return pagina_messaggio("attenzione", "Invito non valido",
                                "Il link è scaduto oppure è già stato usato. Chiedi alla scuola di mandarti un nuovo invito."), 400
    utente = DB_tool.leggi_utente(id_utente)

    if request.method == "GET":
        return render_template("primo_accesso.html", utente=utente, errori=[])

    password = request.form.get("password", "")
    errori = controlla_password(password, request.form.get("conferma", ""))
    if errori:
        return render_template("primo_accesso.html", utente=utente, errori=errori), 400

    # password scelta: attivo l'account e lo faccio entrare subito
    DB_tool.elimina_token(hash_token(token))
    DB_tool.aggiorna_password(id_utente, hash_password(password))
    DB_tool.attiva_utente(id_utente)
    registra("primo accesso", "password creata dall'invito", utente["username"])
    flash(f"Benvenuto {utente['username']}! Da adesso entri con il tuo username e la password che hai scelto.", "ok")
    return apri_sessione(redirect(url_for("dashboard")), id_utente)


@app.route("/logout", methods=["POST"])
def logout():
    sessioni.pop(request.cookies.get("token"), None)  # il token non vale più
    risposta = redirect(url_for("login"))
    risposta.delete_cookie("token")
    return risposta


# ---------- dashboard studenti ----------

def leggi_filtri():
    filtri = {
        "q": request.args.get("q", "").strip(),
        "classe": request.args.get("classe", ""),
        "indirizzo": request.args.get("indirizzo", ""),
        "media_min": None,
        "media_max": None,
    }
    for chiave in ("media_min", "media_max"):
        try:
            filtri[chiave] = float(request.args.get(chiave, "").replace(",", "."))
        except ValueError:
            pass
    return filtri


@app.route("/dashboard")
@login_richiesto
def dashboard():
    utente = utente_loggato()
    if utente["ruolo"] == "studente":
        # lo studente non vede l'elenco: va direttamente alla sua scheda
        mio_id = DB_tool.studente_per_email(utente["email"])
        if not mio_id:
            abort(403, "La tua email non corrisponde a nessuno studente: chiedi a un gestore di controllarla.")
        return redirect(url_for("scheda_studente", id_studente=mio_id))

    filtri = leggi_filtri()
    stats = DB_tool.statistiche()
    return render_template(
        "dashboard.html",
        righe=DB_tool.cerca_studenti(**filtri),
        filtri=filtri,
        stats=stats,
        totale=stats["totale"],
        classi=DB_tool.elenco_classi(),
        indirizzi=DB_tool.elenco_indirizzi(),
        query_attuale=request.query_string.decode(),
    )


@app.route("/dashboard/export.csv")
@login_richiesto
def esporta_csv():
    if utente_loggato()["ruolo"] == "studente":
        abort(403, "L'esportazione è riservata a docenti e gestori.")
    righe = DB_tool.cerca_studenti(**leggi_filtri())

    testo = io.StringIO()
    testo.write("﻿")  # così Excel legge bene gli accenti
    writer = csv.writer(testo, delimiter=";")
    writer.writerow(["ID", "Cognome", "Nome", "Classe", "Indirizzo", "Data di nascita", "Email", "Media"])
    for s in righe:
        media = f"{s['media_voti']:.2f}".replace(".", ",") if s["media_voti"] is not None else ""
        writer.writerow([s["id"], s["cognome"], s["nome"], s["classe"], s["indirizzo"],
                         data_it(s["data_nascita"]), s["email"], media])

    return Response(testo.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=studenti.csv"})


# ---------- studenti: scheda, foto, modifica (solo admin) ----------

def leggi_studente_o_404(id_studente):
    studente = DB_tool.leggi_studente(id_studente)
    if not studente:
        abort(404)
    return studente


@app.route("/studenti/<int:id_studente>")
@login_richiesto
def scheda_studente(id_studente):
    solo_la_sua_scheda(id_studente)
    studente = leggi_studente_o_404(id_studente)

    # raggruppo i voti per materia: {"Matematica": {"media": 7.5, "voti": [...]}, ...}
    materie_studente = {}
    for m in DB_tool.medie_per_materia(id_studente):
        materie_studente[m["materia"]] = {"media": m["media"], "voti": []}
    voti = DB_tool.voti_studente(id_studente)
    for v in voti:
        materie_studente[v["materia"]]["voti"].append(v)

    # punti dei grafici: stesso asse del tempo per tutte le materie, così si possono confrontare
    periodo = None
    if voti:
        periodo = (min(v["data"] for v in voti), max(v["data"] for v in voti))
        for m in materie_studente.values():
            m["punti"] = punti_grafico(m["voti"], *periodo)

    account = DB_tool.leggi_utente_per_email(studente["email"]) if utente_loggato()["ruolo"] == "admin" else None
    return render_template("studente.html", s=studente, materie_studente=materie_studente, periodo=periodo, account=account,
                           materie=DB_tool.elenco_materie(), oggi=date.today().isoformat())


def punti_grafico(voti, inizio, fine, larghezza=220, altezza=48, margine=6):
    # trasforma (data, voto) in coordinate x, y dentro un SVG: x = tempo, y = voto da 2 (basso) a 10 (alto)
    giorni = (fine - inizio).days
    punti = []
    for v in sorted(voti, key=lambda v: v["data"]):
        x = larghezza / 2 if giorni == 0 else margine + (v["data"] - inizio).days / giorni * (larghezza - 2 * margine)
        y = margine + (10 - max(float(v["voto"]), 2)) / 8 * (altezza - 2 * margine)
        punti.append({"x": round(x, 1), "y": round(y, 1), "voto": v["voto"], "data": v["data"]})
    return punti


@app.route("/studenti/<int:id_studente>/foto")
@login_richiesto
def foto_studente(id_studente):
    solo_la_sua_scheda(id_studente)
    foto = DB_tool.leggi_foto(id_studente)
    if not foto:
        abort(404)
    return Response(foto["dati"], mimetype=foto["mime"])


def prepara_foto(file):
    # controllo che sia davvero un'immagine e la rimpicciolisco prima di salvarla nel db
    if not file or not file.filename:
        return None
    try:
        img = Image.open(file.stream)
        img = img.convert("RGB")
    except Exception:
        raise ValueError("Il file caricato non è un'immagine valida.")
    img.thumbnail((600, 600))
    uscita = io.BytesIO()
    img.save(uscita, "JPEG", quality=85)
    return uscita.getvalue()


def controlla_studente(form):
    valori = {campo: form.get(campo, "").strip() for campo in DB_tool.CAMPI_STUDENTE}
    valori["classe"] = valori["classe"].upper()
    valori["invita"] = form.get("invita", "")   # così la spunta resta se ci sono errori
    errori = []

    for campo in ("nome", "cognome", "indirizzo"):
        if not valori[campo]:
            errori.append(f"Il campo {campo} è obbligatorio.")
    if len(valori["classe"]) < 2 or not valori["classe"][0] in "12345":
        errori.append("La classe deve essere tipo 3A o 4B.")
    if not email_valida(valori["email"]):
        errori.append("L'email non è valida.")

    dati = dict(valori)
    try:
        dati["data_nascita"] = date.fromisoformat(valori["data_nascita"])
    except ValueError:
        errori.append("La data di nascita non è valida.")

    return dati, valori, errori


def salva_studente(studente=None):
    # usata sia per "nuovo" sia per "modifica"
    dati, valori, errori = controlla_studente(request.form)
    try:
        foto = prepara_foto(request.files.get("foto"))
    except ValueError as e:
        errori.append(str(e))
        foto = None

    if errori:
        return render_template("studente_form.html", studente=studente, valori=valori,
                               errori=errori, indirizzi=DB_tool.elenco_indirizzi()), 400

    if studente:
        id_studente = studente["id"]
        DB_tool.aggiorna_studente(id_studente, dati)
        registra("modifica studente", f"{dati['nome']} {dati['cognome']}")
    else:
        id_studente = DB_tool.crea_studente(dati)
        registra("nuovo studente", f"{dati['nome']} {dati['cognome']}")
        if request.form.get("invita"):
            errore = invita_studente(DB_tool.leggi_studente(id_studente))
            if errore:
                flash(errore, "errore")
            else:
                flash(f"Invito inviato a {dati['email']}.", "ok")

    if foto:
        DB_tool.salva_foto(id_studente, foto, "image/jpeg")
    elif request.form.get("rimuovi_foto"):
        DB_tool.elimina_foto(id_studente)

    flash(f"{dati['nome']} {dati['cognome']} salvato.", "ok")
    return redirect(url_for("scheda_studente", id_studente=id_studente))


@app.route("/studenti/nuovo", methods=["GET", "POST"])
@admin_richiesto
def nuovo_studente():
    if request.method == "POST":
        return salva_studente()
    return render_template("studente_form.html", studente=None, valori={}, errori=[],
                           indirizzi=DB_tool.elenco_indirizzi())


@app.route("/studenti/<int:id_studente>/modifica", methods=["GET", "POST"])
@admin_richiesto
def modifica_studente(id_studente):
    studente = leggi_studente_o_404(id_studente)
    if request.method == "POST":
        return salva_studente(studente)
    valori = {campo: "" if studente[campo] is None else str(studente[campo]) for campo in DB_tool.CAMPI_STUDENTE}
    return render_template("studente_form.html", studente=studente, valori=valori, errori=[],
                           indirizzi=DB_tool.elenco_indirizzi())


@app.route("/studenti/<int:id_studente>/elimina", methods=["POST"])
@admin_richiesto
def elimina_studente(id_studente):
    studente = leggi_studente_o_404(id_studente)
    DB_tool.elimina_studente(id_studente)
    registra("elimina studente", f"{studente['nome']} {studente['cognome']}")
    flash(f"{studente['nome']} {studente['cognome']} eliminato.", "ok")
    return redirect(url_for("dashboard"))


@app.route("/studenti/<int:id_studente>/invita", methods=["POST"])
@admin_richiesto
def invita(id_studente):
    studente = leggi_studente_o_404(id_studente)
    errore = invita_studente(studente)
    if errore:
        flash(errore, "errore")
    else:
        flash(f"Invito inviato a {studente['email']}: al primo accesso sceglierà la sua password.", "ok")
    return redirect(url_for("scheda_studente", id_studente=id_studente) + "#account")


# ---------- voti e materie (solo admin) ----------

@app.route("/studenti/<int:id_studente>/voti", methods=["POST"])
@admin_richiesto
def aggiungi_voto(id_studente):
    studente = leggi_studente_o_404(id_studente)
    materia = DB_tool.leggi_materia(request.form.get("materia", type=int))
    try:
        voto = float(request.form.get("voto", "").replace(",", "."))
        data = date.fromisoformat(request.form.get("data", ""))
    except ValueError:
        voto, data = None, None

    if not materia:
        flash("Scegli una materia.", "errore")
    elif voto is None or not 1 <= voto <= 10:
        flash("Il voto deve essere un numero da 1 a 10.", "errore")
    elif data is None or data > date.today():
        flash("La data del voto non è valida.", "errore")
    else:
        DB_tool.aggiungi_voto(id_studente, materia["id"], voto, data)
        registra("nuovo voto", f"{studente['nome']} {studente['cognome']}: {voto:g} in {materia['nome']}")
        flash(f"Voto di {materia['nome']} aggiunto.", "ok")
    return redirect(url_for("scheda_studente", id_studente=id_studente) + "#voti")


@app.route("/voti/<int:id_voto>/elimina", methods=["POST"])
@admin_richiesto
def elimina_voto(id_voto):
    voto = DB_tool.leggi_voto(id_voto)
    if not voto:
        abort(404)
    studente = DB_tool.leggi_studente(voto["studente_id"])
    materia = DB_tool.leggi_materia(voto["materia_id"])
    DB_tool.elimina_voto(id_voto)
    registra("elimina voto", f"{studente['nome']} {studente['cognome']}: {float(voto['voto']):g} in {materia['nome']}")
    flash("Voto eliminato.", "ok")
    return redirect(url_for("scheda_studente", id_studente=voto["studente_id"]) + "#voti")


@app.route("/materie", methods=["POST"])
@admin_richiesto
def crea_materia():
    nome = request.form.get("nome", "").strip()
    if len(nome) < 2 or len(nome) > 50:
        flash("Il nome della materia deve avere da 2 a 50 caratteri.", "errore")
    elif DB_tool.leggi_materia_per_nome(nome):
        flash("Questa materia esiste già.", "errore")
    else:
        DB_tool.crea_materia(nome)
        registra("nuova materia", nome)
        flash(f"Materia {nome} aggiunta.", "ok")
    return redirect(url_for("pannello_gestione") + "#materie")


@app.route("/materie/<int:id_materia>/elimina", methods=["POST"])
@admin_richiesto
def elimina_materia(id_materia):
    materia = DB_tool.leggi_materia(id_materia)
    if not materia:
        abort(404)
    DB_tool.elimina_materia(id_materia)
    registra("elimina materia", materia["nome"])
    flash(f"Materia {materia['nome']} eliminata.", "ok")
    return redirect(url_for("pannello_gestione") + "#materie")


# ---------- area gestori e utenti (solo admin) ----------

@app.route("/gestione")
@admin_richiesto
def pannello_gestione():
    utenti = DB_tool.elenco_utenti()
    return render_template(
        "gestione.html",
        studenti=DB_tool.conta_studenti(),
        foto=DB_tool.conta_foto(),
        utenti_attivi=len([u for u in utenti if u["attivo"]]),
        admin=len([u for u in utenti if u["ruolo"] == "admin"]),
        in_attesa=[u for u in utenti if not u["attivo"]],
        attivita=DB_tool.ultime_attivita(),
        materie=DB_tool.elenco_materie(),
        smtp="sviluppo (email nel terminale)" if mail_tool.modalita_sviluppo() else mail_tool.server_smtp(),
    )


def torna_indietro():
    if request.form.get("torna") == "pannello_gestione":
        return redirect(url_for("pannello_gestione"))
    return redirect(url_for("gestione_utenti"))


@app.route("/utenti")
@admin_richiesto
def gestione_utenti():
    return render_template("utenti.html", utenti=DB_tool.elenco_utenti())


@app.route("/utenti/<int:id_utente>/ruolo", methods=["POST"])
@admin_richiesto
def cambia_ruolo(id_utente):
    ruolo = request.form.get("ruolo")
    utente = DB_tool.leggi_utente(id_utente)
    if not utente:
        abort(404)
    if id_utente == utente_loggato()["id"]:
        flash("Non puoi cambiare il tuo ruolo.", "errore")
    elif ruolo in ("admin", "utente", "studente"):
        DB_tool.cambia_ruolo(id_utente, ruolo)
        registra("cambio ruolo", f"{utente['username']} → {ruolo}")
        flash("Ruolo aggiornato.", "ok")
    return torna_indietro()


@app.route("/utenti/<int:id_utente>/attiva", methods=["POST"])
@admin_richiesto
def attiva_utente(id_utente):
    utente = DB_tool.leggi_utente(id_utente)
    if not utente:
        abort(404)
    DB_tool.attiva_utente(id_utente)
    registra("attivazione manuale", utente["username"])
    flash(f"Account di {utente['username']} attivato.", "ok")
    return torna_indietro()


@app.route("/utenti/<int:id_utente>/elimina", methods=["POST"])
@admin_richiesto
def elimina_utente(id_utente):
    utente = DB_tool.leggi_utente(id_utente)
    if not utente:
        abort(404)
    if id_utente == utente_loggato()["id"]:
        flash("Non puoi eliminare il tuo account.", "errore")
    else:
        DB_tool.elimina_utente(id_utente)
        chiudi_sessioni(id_utente)
        registra("elimina utente", utente["username"])
        flash("Utente eliminato.", "ok")
    return torna_indietro()


# ---------- azienda e modulo ----------

@app.route("/azienda")
@login_richiesto
def azienda():
    return render_template("azienda.html", a=dati_azienda)


@app.route("/form")
@login_richiesto
def form():
    return render_template("form.html")


@app.route("/riepilogo", methods=["POST"])
@login_richiesto
def submit():
    nome = request.form.get("nome", "").strip()
    tipo = request.form.get("tipo", "")
    data = request.form.get("data", "")

    if not nome or tipo not in ("personale", "scolastica", "altro") or not data:
        flash("Compila tutti i campi del modulo.", "errore")
        return redirect(url_for("form"))

    dati_riepilogo.update({"nome": nome, "tipo": tipo, "data": date.fromisoformat(data)})
    return redirect(url_for("mostra_riepilogo"))


@app.route("/riepilogo")
@login_richiesto
def mostra_riepilogo():
    if not dati_riepilogo:
        return redirect(url_for("form"))
    return render_template("riepilogo.html", dati=dati_riepilogo)


# ---------- avvio ----------

if __name__ == "__main__":
    DB_tool.crea_tabelle()

    # la media deve venire dai voti: chi non ha voti può riceverne alcuni di esempio
    senza_voti = DB_tool.studenti_senza_voti()
    if senza_voti:
        print(f"{len(senza_voti)} studenti non hanno ancora voti.")
        if input("Genero dei voti di esempio vicini alla loro media attuale? (s/n): ").strip().lower() == "s":
            for studente in senza_voti:
                DB_tool.genera_voti_esempio(studente)
            print("Voti generati!")
    DB_tool.ricalcola_medie()

    # la prima volta non ci sono admin: lo creo dal terminale (è già attivo)
    if DB_tool.conta_admin() == 0:
        print("Crea il primo utente admin")
        username = input("Username: ").strip()
        password = getpass("Password: ")
        email = input("Email (facoltativa): ").strip().lower() or None
        DB_tool.crea_utente(username, hash_password(password), "admin", email, True)
        print("Admin creato!")

    if mail_tool.modalita_sviluppo():
        print("Email in modalità sviluppo: codici e link compaiono qui nel terminale")

    app.run(debug=True, port=5001, use_reloader=False)
