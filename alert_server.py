"""
╔══════════════════════════════════════════════════════╗
║       XTB Stock Monitor — Servidor de Alertas        ║
║         Gmail SMTP | Anti-spam | Logs                ║
╚══════════════════════════════════════════════════════╝

SETUP (uma única vez):
  1. pip install flask flask-cors
  2. No Gmail → Conta → Segurança → Ativar verificação em 2 etapas
  3. Conta → Segurança → Senhas de aplicativo → criar uma senha (16 chars)
  4. Edite as variáveis abaixo (GMAIL_USER, GMAIL_APP_PASSWORD, etc.)
  5. python alert_server.py

O artefato no Cowork envia alertas para localhost:3001/alert
Este script recebe e envia o email via Gmail SMTP.
"""

import smtplib
import json
import time
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

from flask import Flask, request, jsonify
from flask_cors import CORS

# ══════════════════════════════════════════════
# ▶  CONFIGURAÇÃO — EDITE AQUI
# ══════════════════════════════════════════════

GMAIL_USER         = "SEU_EMAIL@gmail.com"          # Ex: joao@gmail.com
GMAIL_APP_PASSWORD = "xxxx xxxx xxxx xxxx"           # Senha de aplicativo Google (16 chars)
EMAIL_TO           = "jotapfgomes@gmail.com"         # Destino dos alertas
PORT               = 3001                            # Porta local (deve coincidir com o artefato)
COOLDOWN_MINUTES   = 30                              # Proteção anti-spam extra no servidor

# ══════════════════════════════════════════════
# INIT
# ══════════════════════════════════════════════

app = Flask(__name__)
CORS(app)  # Permite chamadas do artefato (browser)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s  %(levelname)-7s  %(message)s',
    datefmt='%H:%M:%S'
)
log = logging.getLogger(__name__)

# Cooldown anti-spam {ticker: timestamp}
cooldowns: dict[str, float] = {}


# ══════════════════════════════════════════════
# EMAIL
# ══════════════════════════════════════════════

def send_gmail(to: str, subject: str, body: str) -> bool:
    """Envia email via Gmail SMTP com SSL."""
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = GMAIL_USER
        msg["To"]      = to

        # Texto simples
        msg.attach(MIMEText(body, "plain", "utf-8"))

        # HTML formatado (opcional mas mais bonito)
        html_body = f"""
        <html><body style="font-family:Arial,sans-serif;background:#f4f4f4;padding:20px">
          <div style="max-width:500px;margin:auto;background:#fff;border-radius:8px;
                      border-left:4px solid #ef4444;padding:20px">
            <h2 style="color:#ef4444;margin:0 0 16px">🚨 Alerta de Queda Detetada</h2>
            <pre style="background:#f9f9f9;border-radius:6px;padding:14px;
                        font-size:14px;line-height:1.7;white-space:pre-wrap">{body}</pre>
            <p style="color:#888;font-size:11px;margin-top:12px">
              Enviado por XTB Stock Monitor · {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}
            </p>
          </div>
        </body></html>
        """
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, to, msg.as_string())

        log.info(f"✅ Email enviado para {to}")
        return True

    except smtplib.SMTPAuthenticationError:
        log.error("❌ Autenticação Gmail falhou — verifique GMAIL_USER e GMAIL_APP_PASSWORD")
        return False
    except Exception as e:
        log.error(f"❌ Erro ao enviar email: {e}")
        return False


# ══════════════════════════════════════════════
# ENDPOINTS
# ══════════════════════════════════════════════

@app.route("/alert", methods=["POST"])
def receive_alert():
    """Recebe alerta do artefato e envia email."""
    try:
        data = request.get_json(force=True)
    except Exception:
        return jsonify({"error": "JSON inválido"}), 400

    ticker  = data.get("ticker", "UNKNOWN")
    company = data.get("company", ticker)
    price   = data.get("price", "N/A")
    pbase   = data.get("pBase", "N/A")
    chg     = data.get("chg", "N/A")
    ts      = data.get("ts", datetime.now().strftime("%d/%m/%Y %H:%M:%S"))
    subject = data.get("subject", f"ALERTA: Queda Superior a 5% — {ticker}")
    body    = data.get("body", "")

    # Anti-spam extra no servidor
    now = time.time()
    cd_secs = COOLDOWN_MINUTES * 60
    last = cooldowns.get(ticker, 0)
    if now - last < cd_secs:
        remaining = int((cd_secs - (now - last)) / 60)
        log.warning(f"⏳ {ticker} em cooldown ({remaining}min restantes) — email ignorado")
        return jsonify({"status": "cooldown", "remaining_min": remaining}), 200

    cooldowns[ticker] = now

    # Compor corpo se não foi enviado pelo artefato
    if not body:
        body = (
            f"Foi detetada uma queda em {ticker}.\n\n"
            f"Detalhes:\n"
            f"- Empresa: {company}\n"
            f"- Ticker: {ticker}\n"
            f"- Preço Atual: ${price}\n"
            f"- Preço Base: ${pbase}\n"
            f"- Variação: {chg}%\n"
            f"- Hora: {ts}"
        )

    log.info(f"🚨 Alerta recebido: {ticker} {chg}% — a enviar email…")
    ok = send_gmail(EMAIL_TO, subject, body)

    return jsonify({"status": "ok" if ok else "email_error", "sent": ok}), 200 if ok else 500


@app.route("/health", methods=["GET"])
def health():
    """Verificação de estado — útil para confirmar que o servidor está ativo."""
    return jsonify({
        "status": "online",
        "gmail_user": GMAIL_USER,
        "email_to": EMAIL_TO,
        "cooldown_min": COOLDOWN_MINUTES,
        "active_cooldowns": len(cooldowns),
        "time": datetime.now().isoformat()
    })


@app.route("/cooldowns", methods=["GET"])
def get_cooldowns():
    """Lista os tickers em cooldown e quanto tempo resta."""
    now = time.time()
    cd_secs = COOLDOWN_MINUTES * 60
    result = {}
    for ticker, ts in cooldowns.items():
        remaining = cd_secs - (now - ts)
        if remaining > 0:
            result[ticker] = {"remaining_min": round(remaining / 60, 1)}
    return jsonify(result)


@app.route("/cooldowns/clear", methods=["POST"])
def clear_cooldowns():
    """Limpa todos os cooldowns."""
    cooldowns.clear()
    log.info("Cooldowns limpos.")
    return jsonify({"status": "cleared"})


# ══════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 56)
    print("  XTB Stock Monitor — Servidor de Alertas Gmail SMTP")
    print("=" * 56)
    print(f"  Gmail:      {GMAIL_USER}")
    print(f"  Destino:    {EMAIL_TO}")
    print(f"  Porta:      {PORT}")
    print(f"  Cooldown:   {COOLDOWN_MINUTES} minutos por ticker")
    print("=" * 56)

    # Validação básica de configuração
    if "SEU_EMAIL" in GMAIL_USER:
        print("\n  ⚠️  ATENÇÃO: Edite GMAIL_USER e GMAIL_APP_PASSWORD no topo do script!")
        print("  Sem isso os emails não serão enviados.\n")

    print(f"\n  ✅ Servidor a escutar em http://localhost:{PORT}")
    print("  Deixe esta janela aberta enquanto usa o artefato.")
    print("  Ctrl+C para parar.\n")

    app.run(host="127.0.0.1", port=PORT, debug=False)
