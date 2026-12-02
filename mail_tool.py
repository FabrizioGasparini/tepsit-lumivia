import os
import smtplib
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

CARTELLA_EMAIL = Path(__file__).parent / "email_inviate"


class ErroreMail(Exception):
    pass


def modalita_sviluppo():
    # se non c'è un server SMTP nel .env le email non partono davvero
    return not os.environ.get("SMTP_HOST", "").strip()


def server_smtp():
    return os.environ.get("SMTP_HOST", "").strip()


def html_email(titolo, testo, contenuto):
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:520px;margin:0 auto;padding:24px">
        <div style="background:#2443E8;color:#fff;padding:20px 24px;border-radius:16px 16px 0 0;font-size:22px;font-weight:bold">
            <span style="display:inline-block;width:32px;height:32px;margin-right:10px;border-radius:9px;background:#fff;color:#2443E8;text-align:center;line-height:32px">L</span>Lumivia
        </div>
        <div style="border:1px solid #e2e4ea;border-top:0;padding:28px 24px;border-radius:0 0 16px 16px">
            <h2 style="margin:0 0 12px;color:#1A31B8">{titolo}</h2>
            <p style="line-height:1.6">{testo}</p>
            {contenuto}
        </div>
    </div>"""


def html_bottone(bottone, link):
    return f"""
            <p><a href="{link}" style="display:inline-block;padding:12px 22px;background:#2443E8;color:#fff;border-radius:10px;text-decoration:none;font-weight:bold">{bottone}</a></p>
            <p style="font-size:13px;color:#697080">Se il bottone non funziona copia questo link nel browser:<br>{link}</p>"""


def html_codice(codice):
    return f"""
            <p style="margin:24px 0;padding:18px;background:#EEF1FD;border-radius:14px;text-align:center;font-family:Consolas,monospace;font-size:38px;font-weight:bold;letter-spacing:12px;color:#1A31B8">{codice}</p>
            <p style="font-size:13px;color:#697080">Se non hai creato tu l'account, ignora questa email.</p>"""


def invia(destinatario, oggetto, html, testo_semplice):
    if modalita_sviluppo():
        # salvo l'email in un file e stampo il contenuto importante nel terminale
        CARTELLA_EMAIL.mkdir(exist_ok=True)
        file = CARTELLA_EMAIL / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".html")
        file.write_text(html, encoding="utf-8")
        print(f"\n--- EMAIL per {destinatario}: {oggetto}\n--- {testo_semplice.splitlines()[-1]}\n")
        return

    msg = EmailMessage()
    msg["Subject"] = oggetto
    msg["From"] = os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER")
    msg["To"] = destinatario
    msg.set_content(testo_semplice)
    msg.add_alternative(html, subtype="html")

    porta = int(os.environ.get("SMTP_PORT", "587"))
    try:
        if porta == 465:
            server = smtplib.SMTP_SSL(server_smtp(), porta, timeout=15)
        else:
            server = smtplib.SMTP(server_smtp(), porta, timeout=15)
            server.starttls()
        with server:
            server.login(os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD"))
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        raise ErroreMail(f"Invio email non riuscito tramite {server_smtp()}: {e}")


def invia_codice(destinatario, username, codice):
    testo = "Per attivare il tuo account inserisci questo codice nella pagina di verifica. Vale 15 minuti."
    invia(destinatario, f"{codice} è il tuo codice Lumivia",
          html_email(f"Ciao {username}!", testo, html_codice(codice)),
          f"{testo}\n\nCodice: {codice}")


def invia_invito(destinatario, nome, username, link):
    testo = (f"La scuola ti ha creato un account su Lumivia per vedere i tuoi voti. Il tuo username è <strong>{username}</strong>. "
             "Apri il link e scegli la tua password: vale 7 giorni.")
    invia(destinatario, "Il tuo account Lumivia è pronto",
          html_email(f"Ciao {nome}!", testo, html_bottone("Crea la tua password", link)),
          f"Ciao {nome}, la scuola ti ha creato un account su Lumivia. Username: {username}. "
          f"Apri il link e scegli la tua password (vale 7 giorni).\n\nLink: {link}")


def invia_reset(destinatario, username, link):
    testo = "Hai chiesto di cambiare password. Il link vale 60 minuti; se non sei stato tu ignora questa email."
    invia(destinatario, "Reimposta la password di Lumivia",
          html_email(f"Ciao {username}", testo, html_bottone("Scegli una nuova password", link)),
          f"{testo}\n\nLink: {link}")
