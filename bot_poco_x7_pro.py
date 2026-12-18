"""
Bot de ofertas: Poco X7 Pro en Mercado Libre Mexico -> WhatsApp (CallMeBot)
Version SIN API de Mercado Libre (lee la pagina de busqueda).
Requisitos: pip install requests beautifulsoup4
"""
import json
import os
import re
import sys
import time
import urllib.parse

import requests
from bs4 import BeautifulSoup

# ============ CONFIGURACION ============
# Telegram (recomendado)
TG_TOKEN = os.getenv("TG_TOKEN", "")
TG_CHAT_ID = os.getenv("TG_CHAT_ID", "")
# WhatsApp con CallMeBot (opcional, solo si no hay Telegram)
WA_PHONE = os.getenv("WA_PHONE", "")
WA_APIKEY = os.getenv("WA_APIKEY", "")

URL_BUSQUEDA = "https://listado.mercadolibre.com.mx/poco-x7-pro"
AVISAR_BAJAS_PRECIO = False   # True = tambien avisa si una publicacion ya vista baja de precio
ARCHIVO_ESTADO = "vistos.json"
EXCLUIR = ["funda", "mica", "protector", "cargador", "cable", "case", "cristal",
           "vidrio", "refaccion", "refacción", "pantalla", "reacondicionado"]
# =======================================

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"),
    "Accept-Language": "es-MX,es;q=0.9",
}


def a_numero(txt):
    d = re.sub(r"[^\d]", "", txt or "")
    return int(d) if d else None


def monto(tag):
    if not tag:
        return None
    f = tag.select_one("span.andes-money-amount__fraction")
    return a_numero(f.get_text()) if f else None


def leer_publicaciones(html):
    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select("li.ui-search-layout__item, div.poly-card, div.ui-search-result__wrapper")
    items, vistos = [], set()
    for c in cards:
        a = c.select_one("a.poly-component__title, a.ui-search-link, h2 a, h3 a")
        if not a or not a.get("href"):
            continue
        link = a["href"].split("#")[0]
        titulo = a.get_text(strip=True) or (a.get("title") or "")
        m = re.search(r"MLM-?(\d+)", link)
        id_ = f"MLM{m.group(1)}" if m else link
        if id_ in vistos:
            continue
        vistos.add(id_)

        previo = c.select_one("s.andes-money-amount--previous, .andes-money-amount--previous")
        actual = None
        for t in c.select("span.andes-money-amount"):
            if previo is not None and (t is previo or previo in t.parents):
                continue
            if t.find_parent(class_=re.compile("previous")):
                continue
            actual = monto(t)
            if actual:
                break
        if not actual:
            continue
        items.append({
            "id": id_, "title": titulo, "price": actual,
            "original": monto(previo), "link": link,
            "free": "gratis" in c.get_text(" ").lower(),
        })
    return items


def es_telefono(it):
    t = it["title"].lower()
    return "x7" in t and "pro" in t and not any(p in t for p in EXCLUIR)


def descuento(it):
    if it["original"] and it["original"] > it["price"]:
        return round((it["original"] - it["price"]) / it["original"] * 100)
    return 0


def cargar():
    if os.path.exists(ARCHIVO_ESTADO):
        with open(ARCHIVO_ESTADO, encoding="utf-8") as f:
            return json.load(f)
    return {}


def guardar(e):
    with open(ARCHIVO_ESTADO, "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False, indent=2)


def enviar_telegram(texto):
    if not TG_TOKEN:
        return
    chat_id = TG_CHAT_ID
    if not chat_id:
        # Descubre el chat automaticamente: el ultimo que le escribio al bot
        try:
            up = requests.get(f"https://api.telegram.org/bot{TG_TOKEN}/getUpdates", timeout=30).json()
            for u in reversed(up.get("result", [])):
                m = u.get("message") or u.get("edited_message") or {}
                if m.get("chat", {}).get("id"):
                    chat_id = str(m["chat"]["id"])
                    break
        except Exception as e:
            print("Telegram: no se pudo descubrir el chat:", e)
        if not chat_id:
            print("Telegram: escribele 'hola' a tu bot para que pueda encontrarte.")
            return
    try:
        r = requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                          data={"chat_id": chat_id, "text": texto}, timeout=30)
        print("Telegram:", "enviado" if r.status_code == 200 else f"error {r.status_code} {r.text[:150]}")
    except Exception as e:
        print("Telegram error:", e)


def enviar_whatsapp(texto):
    if not (WA_PHONE and WA_APIKEY):
        return
    try:
        url = ("https://api.callmebot.com/whatsapp.php"
               f"?phone={WA_PHONE}&text={urllib.parse.quote(texto)}&apikey={WA_APIKEY}")
        r = requests.get(url, timeout=60)
        print("WhatsApp:", "enviado" if r.status_code == 200 else f"error {r.status_code} {r.text[:150]}")
    except Exception as e:
        print("WhatsApp error:", e)


def whatsapp(texto):
    """Manda el aviso por Telegram Y por WhatsApp (los que esten configurados)."""
    if not ((TG_TOKEN) or (WA_PHONE and WA_APIKEY)):
        print("No hay Telegram ni WhatsApp configurado. Aviso no enviado:\n", texto)
        return
    enviar_telegram(texto)
    enviar_whatsapp(texto)


def mensaje(it, motivo):
    l = [f"📱 {motivo}", it["title"], f"💰 ${it['price']:,} MXN"]
    d = descuento(it)
    if d:
        l.append(f"🔻 {d}% menos (antes ${it['original']:,})")
    if it["free"]:
        l.append("🚚 Posible envío gratis")
    l.append(it["link"])
    return "\n".join(l)


def revisar():
    r = requests.get(URL_BUSQUEDA, headers=HEADERS, timeout=30)
    if r.status_code != 200:
        print(f"Mercado Libre respondio {r.status_code} (posible bloqueo)")
        sys.exit(1)
    items = [i for i in leer_publicaciones(r.text) if es_telefono(i)]
    if not items:
        t = BeautifulSoup(r.text, "html.parser").title
        print("No se encontraron publicaciones (pagina bloqueada o cambio de formato)")
        print("DIAG url final:", r.url)
        print("DIAG titulo:", t.get_text(strip=True) if t else None, "| bytes:", len(r.text))
        for k in ["poly-card", "ui-search-layout__item", "andes-money-amount", "captcha", "login", "ld+json", "__PRELOADED_STATE__", "polycard"]:
            print("DIAG", k, r.text.lower().count(k.lower()))
        print("DIAG inicio:", re.sub(r"\s+", " ", r.text[:300]))
        sys.exit(1)

    estado = cargar()
    primera_vez = len(estado) == 0
    avisos = 0
    for it in items:
        antes = estado.get(it["id"])
        motivo = None
        if antes is None:
            motivo = "Nueva publicación"
        elif AVISAR_BAJAS_PRECIO and it["price"] < antes:
            motivo = f"Bajó de precio (antes ${antes:,})"
        if motivo and not primera_vez:
            whatsapp(mensaje(it, motivo))
            avisos += 1
            time.sleep(3)
        estado[it["id"]] = it["price"]
    if primera_vez:
        whatsapp(f"✅ Bot activado. Hay {len(items)} publicaciones de Poco X7 Pro ahora mismo. "
                 "Desde ahora te aviso solo de las nuevas.")
    guardar(estado)
    print(f"Publicaciones leidas: {len(items)}. Avisos enviados: {avisos}")


if __name__ == "__main__":
    if "--probar" in sys.argv:
        whatsapp("✅ Prueba del bot Poco X7 Pro: si lees esto, los avisos funcionan.")
        sys.exit(0)
    if "--loop" in sys.argv:
        while True:
            try:
                revisar()
            except SystemExit:
                pass
            except Exception as e:
                print("Error:", e)
            time.sleep(2 * 3600)
    else:
        revisar()
