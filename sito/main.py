"""
Indirizzi del sito:
  GET  /                   modulo dello studente
  POST /firma              registra la firma di uno studente
  GET  /docente            pagina del docente (protetta da password)
  POST /docente/apri       apre una sessione di firma
  POST /docente/chiudi     chiude la sessione
  GET  /docente/sessione   stato della sessione in JSON (per gli script)
  GET  /healthz            controllo di salute usato da Kubernetes
"""

import os
import re
import secrets
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import redis
from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
DURATA_SESSIONE_S = int(os.getenv("DURATA_SESSIONE_S", "600"))  # 10 minuti
RITARDO_MS = int(os.getenv("RITARDO_MS", "0"))  # ritardo simulato per firma
FUSO_ORARIO = ZoneInfo(os.getenv("FUSO_ORARIO", "Europe/Rome"))

CHIAVE_SESSIONE = "sessione:corrente"  # hash: id_lezione, codice, aperta_alle
CHIAVE_ULTIMA = "sessione:ultima"  # id dell'ultima lezione aperta


def chiave_presenze(id_lezione: str) -> str:
    return f"presenze:{id_lezione}"

_redis = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    decode_responses=True,  # restituisce stringhe invece di byte
    socket_connect_timeout=2,
    socket_timeout=2,
)


def get_redis() -> redis.Redis:
    return _redis

app = FastAPI(title="Presenze")
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


@app.get("/healthz")
def healthz(r: redis.Redis = Depends(get_redis)):
    try:
        r.ping()
    except redis.RedisError:
        return JSONResponse({"stato": "redis non raggiungibile"}, status_code=503)
    return {"stato": "ok"}

sicurezza = HTTPBasic()
# Lettere e cifre del codice lezione: niente 0/O e 1/I, facili da confondere.
ALFABETO_CODICE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def verifica_docente(credenziali: HTTPBasicCredentials = Depends(sicurezza)) -> None:
    password_attesa = os.getenv("PASSWORD_DOCENTE", "")
    utente_ok = secrets.compare_digest(credenziali.username.encode(), b"docente")
    password_ok = bool(password_attesa) and secrets.compare_digest(
        credenziali.password.encode(), password_attesa.encode()
    )
    if not (utente_ok and password_ok):
        # 401 + WWW-Authenticate: il browser mostra la finestra di login
        raise HTTPException(
            status_code=401,
            detail="Credenziali errate",
            headers={"WWW-Authenticate": "Basic"},
        )


def genera_codice(lunghezza: int = 6) -> str:
    return "".join(secrets.choice(ALFABETO_CODICE) for _ in range(lunghezza))


def leggi_sessione(r: redis.Redis) -> dict | None:
    sessione = r.hgetall(CHIAVE_SESSIONE)
    return sessione or None


@app.get(
    "/docente",
    response_class=HTMLResponse,
    dependencies=[Depends(verifica_docente)],
)
def pagina_docente(request: Request, r: redis.Redis = Depends(get_redis)):
    sessione = leggi_sessione(r)
    # Se non c'è una sessione aperta, mostriamo i presenti dell'ultima lezione.
    id_lezione = sessione["id_lezione"] if sessione else r.get(CHIAVE_ULTIMA)
    presenti = sorted(r.smembers(chiave_presenze(id_lezione))) if id_lezione else []
    secondi_rimasti = max(r.ttl(CHIAVE_SESSIONE), 0) if sessione else 0
    return templates.TemplateResponse(
        request,
        "docente.html",
        {
            "sessione": sessione,
            "id_lezione": id_lezione,
            "presenti": presenti,
            "minuti_rimasti": -(-secondi_rimasti // 60),  # arrotondato per eccesso
        },
    )


@app.post("/docente/apri", dependencies=[Depends(verifica_docente)])
def apri_sessione(r: redis.Redis = Depends(get_redis)):
    adesso = datetime.now(FUSO_ORARIO)
    id_lezione = adesso.strftime("%Y%m%d-%H%M%S")
    # Una pipeline manda i comandi a Redis tutti insieme, in un solo viaggio.
    with r.pipeline() as p:
        p.delete(CHIAVE_SESSIONE)
        p.hset(
            CHIAVE_SESSIONE,
            mapping={
                "id_lezione": id_lezione,
                "codice": genera_codice(),
                "aperta_alle": adesso.strftime("%H:%M"),
            },
        )
        p.expire(CHIAVE_SESSIONE, DURATA_SESSIONE_S)  # si chiude da sola
        p.set(CHIAVE_ULTIMA, id_lezione)
        p.execute()
    # 303 = "vai a vedere un'altra pagina": il browser torna su /docente
    return RedirectResponse("/docente", status_code=303)


@app.post("/docente/chiudi", dependencies=[Depends(verifica_docente)])
def chiudi_sessione(r: redis.Redis = Depends(get_redis)):
    r.delete(CHIAVE_SESSIONE)
    return RedirectResponse("/docente", status_code=303)


@app.get("/docente/sessione", dependencies=[Depends(verifica_docente)])
def stato_sessione(r: redis.Redis = Depends(get_redis)):
    sessione = leggi_sessione(r)
    if not sessione:
        return {"aperta": False}
    return {
        "aperta": True,
        "id_lezione": sessione["id_lezione"],
        "codice": sessione["codice"],
        "presenti": r.scard(chiave_presenze(sessione["id_lezione"])),
    }

MATRICOLA_VALIDA = re.compile(r"^\d{6}$")  # esattamente 6 cifre

def mostra_esito(request: Request, codice_http: int, messaggio: str, ok: bool):
    return templates.TemplateResponse(
        request,
        "studente.html",
        {"messaggio": messaggio, "ok": ok},
        status_code=codice_http,
    )


@app.get("/", response_class=HTMLResponse)
def pagina_studente(request: Request):
    return templates.TemplateResponse(request, "studente.html", {})


@app.post("/firma", response_class=HTMLResponse)
def firma(
        request: Request,
        matricola: str = Form(),
        codice: str = Form(),
        r: redis.Redis = Depends(get_redis),
):
    matricola = matricola.strip()
    codice = codice.strip().upper()

    if RITARDO_MS:
        time.sleep(RITARDO_MS / 1000)  # simula i controlli di una firma reale

    if not MATRICOLA_VALIDA.match(matricola):
        return mostra_esito(request, 400, "La matricola deve avere 6 cifre.", ok=False)

    sessione = leggi_sessione(r)
    if not sessione:
        return mostra_esito(
            request, 409, "Nessuna sessione di firma aperta in questo momento.", ok=False
        )

    if not secrets.compare_digest(codice.encode(), sessione["codice"].encode()):
        return mostra_esito(request, 403, "Codice lezione errato.", ok=False)

    # SADD aggiunge la matricola all'insieme e restituisce 1 se era nuova,
    # 0 se c'era già: una firma ripetuta non conta due volte.
    nuova = r.sadd(chiave_presenze(sessione["id_lezione"]), matricola)
    if nuova:
        return mostra_esito(request, 200, "Presenza registrata.", ok=True)
    return mostra_esito(
        request, 200, "Avevi già firmato: la presenza conta una volta sola.", ok=True
    )