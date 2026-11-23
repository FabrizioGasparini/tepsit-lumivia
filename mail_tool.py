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


def html_email(titolo, testo, bottone, link):
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:520px;margin:0 auto;padding:24px">
        <div style="background:#2443E8;color:#fff;padding:20px 24px;border-radius:16px 16px 0 0;font-size:22px;font-weight:bold">
            <span style="display:inline-block;width:32px;height:32px;margin-right:10px;border-radius:9px;background:#fff;color:#2443E8;text-align:center;line-height:32px">L</span>Lumivia
        </div>
        <div style="border:1px solid #e2e4ea;border-top:0;padding:28px 24px;border-radius:0 0 16px 16px">
            <h2 style="margin:0 0 12px;color:#1A31B8">{titolo}</h2>
            <p style="line-height:1.6">{testo}</p>
            <p><a href="{link}" style="display:inline-block;padding:12px 22px;background:#2443E8;color:#fff;border-radius:10px;text-decoration:none;font-weight:bold">{bottone}</a></p>
            <p style="font-size:13px;color:#697080">Se il bottone non funziona copia questo link nel browser:<br>{link}</p>
        </div>
    </div>"""


def invia(destinatario, oggetto, titolo, testo, bottone, link):
    html = html_email(titolo, testo, bottone, link)

    if modalita_sviluppo():
        # salvo l'email in un file e stampo il link nel terminale
        CARTELLA_EMAIL.mkdir(exist_ok=True)
        file = CARTELLA_EMAIL / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".html")
        file.write_text(html, encoding="utf-8")
        print(f"\n--- EMAIL per {destinatario}: {oggetto}\n--- link: {link}\n")
        return

    msg = EmailMessage()
    msg["Subject"] = oggetto
    msg["From"] = os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER")
    msg["To"] = destinatario
    msg.set_content(f"{testo}\n\n{link}")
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


def invia_conferma(destinatario, username, link):
    invia(destinatario, "Conferma il tuo account Lumivia", f"Ciao {username}!",
          "Per attivare il tuo account conferma il tuo indirizzo email. Il link vale 24 ore.",
          "Attiva il mio account", link)


def invia_reset(destinatario, username, link):
    invia(destinatario, "Reimposta la password di Lumivia", f"Ciao {username}",
          "Hai chiesto di cambiare password. Il link vale 60 minuti; se non sei stato tu ignora questa email.",
          "Scegli una nuova password", link)
