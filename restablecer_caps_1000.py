# -*- coding: utf-8 -*-
"""RESTABLECER LAS CAPS A $1.000/DIA (regla fija del cliente, 07/10/2026).

Todos los dias a las 20:00 (hora Argentina) cada conjunto de una campana COST CAP o BID CAP
vuelve a **$1.000/dia**. Durante el dia se surfea (se les sube el presupuesto); a la noche
se reinicia para arrancar parejo al dia siguiente.

Recorre TODAS las cuentas activas del cliente (las descubre sola, no es una lista fija) y toca
cualquier conjunto cuyo presupuesto no sea $1.000 dentro de una campana con "COST CAP" o
"BID CAP" en el nombre. Es idempotente: si ya esta en $1.000 no escribe nada.

Uso:  python restablecer_caps_1000.py            -> muestra que haria
      python restablecer_caps_1000.py --aplicar  -> lo hace
"""
import json, io, os, sys, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def _token():
    """En la nube (GitHub Actions) viene por env; local, del archivo de credenciales."""
    t = os.environ.get("META_TOKEN")
    if t:
        return t.strip().lstrip("﻿")
    return json.load(io.open(r"C:\Users\ckalb\.meta_ads\credentials.json", encoding="utf-8"))["user_access_token"]


TOK = _token()
API = "https://graph.facebook.com/v21.0"
OBJETIVO = 100000          # $1.000/dia en centavos
LOG = os.environ.get("CAPS_LOG") or r"C:\tmp\monitor-ads\_caps_1000.log"
APLICAR = "--aplicar" in sys.argv


def g(path, fields, limit=100):
    """Las LECTURAS tambien pegan contra el rate limit y vuelven 400 -> reintentar (07/10)."""
    q = {"access_token": TOK, "fields": fields, "limit": limit}
    for intento in range(6):
        try:
            with urllib.request.urlopen(f"{API}/{path}?{urllib.parse.urlencode(q)}", timeout=90) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            txt = e.read().decode()
            if "request limit" in txt.lower() or '"code":17' in txt or e.code == 400:
                time.sleep(45 * (intento + 1)); continue
            raise RuntimeError(f"GET {path} -> {txt[:200]}")
    raise RuntimeError("rate limit agotado leyendo " + path)


def post(path, body):
    b = dict(body); b["access_token"] = TOK
    for intento in range(6):
        try:
            req = urllib.request.Request(f"{API}/{path}", data=urllib.parse.urlencode(b).encode())
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            txt = e.read().decode()
            if "request limit" in txt.lower() or '"code":17' in txt:
                time.sleep(45 * (intento + 1)); continue
            return {"ERR": txt[:200]}
    return {"ERR": "rate limit agotado"}


def es_cap(nombre):
    n = (nombre or "").upper()
    return "COST CAP" in n or "BID CAP" in n


lineas = []


def di(s):
    print(s, flush=True); lineas.append(s)


di("=== restablecer caps a $%d/dia | %s | %s ===" % (
    OBJETIVO / 100, datetime.now().strftime("%Y-%m-%d %H:%M"), "APLICANDO" if APLICAR else "SIMULACION"))

cuentas = [a["id"] for a in g("me/adaccounts", "name,account_status", 200).get("data", [])
           if a.get("account_status") == 1 and "NO USAR" not in (a.get("name") or "").upper()]
di("cuentas activas: %d" % len(cuentas))

cambios = fallos = 0
for acc in cuentas:
    for c in g(acc + "/campaigns", "name,status", 100).get("data", []):
        if c.get("status") != "ACTIVE" or not es_cap(c.get("name")):
            continue
        fuera = []
        for a in g(c["id"] + "/adsets", "name,status,daily_budget", 100).get("data", []):
            if a.get("status") == "DELETED":
                continue
            p = int(a.get("daily_budget") or 0)
            if p and p != OBJETIVO:
                fuera.append((a, p))
        if not fuera:
            continue
        di("\n%s" % c["name"][:70])
        for a, p in fuera:
            if not APLICAR:
                di("   %-10s $%-8s -> $%d   (simulacion)" % (a["name"], p / 100, OBJETIVO / 100)); cambios += 1; continue
            r = post(a["id"], {"daily_budget": str(OBJETIVO)})
            if "ERR" in r:
                di("   %-10s FALLO: %s" % (a["name"], r["ERR"][:110])); fallos += 1; continue
            v = g(a["id"], "daily_budget")
            ok = int(v.get("daily_budget") or 0) == OBJETIVO
            di("   %-10s $%-8s -> $%d   %s" % (a["name"], p / 100, OBJETIVO / 100, "OK" if ok else "NO QUEDO"))
            cambios += ok; fallos += (not ok)

di("\nconjuntos %s: %d | fallos: %d" % ("a restablecer" if not APLICAR else "restablecidos", cambios, fallos))
io.open(LOG, "a", encoding="utf-8").write("\n".join(lineas) + "\n\n")
