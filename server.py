import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data", "passengers.json")

CUPO_TOTAL = int(os.environ.get("CUPO_TOTAL", 40))
HORA_CIERRE = os.environ.get("HORA_CIERRE", "18:00")
MAIL_TO = os.environ.get("MAIL_TO", "ejejejeje@gmail.com")
TZ = ZoneInfo(os.environ.get("TZ_NAME", "America/Santiago"))
CRON_SECRET = os.environ.get("CRON_SECRET", "")
AREAS_VALIDAS = ["Aguas y mina", "PCTR", "Mineroducto", "Visitas"]

lock = threading.Lock()

app = Flask(__name__)
app.config["TEMPLATES_AUTO_RELOAD"] = True


def load_passengers():
    if not os.path.exists(DATA_FILE):
        return []
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_passengers(lst):
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(lst, f, ensure_ascii=False, indent=2)


def ahora_local():
    return datetime.now(TZ)


def fecha_viaje():
    return (ahora_local().date() + timedelta(days=1)).isoformat()


def hora_cierre_parts():
    h, m = HORA_CIERRE.split(":")
    return int(h), int(m)


def inscripcion_abierta():
    h, m = hora_cierre_parts()
    ahora = ahora_local()
    cierre = ahora.replace(hour=h, minute=m, second=0, microsecond=0)
    return ahora < cierre


def validar_rut(rut):
    limpio = rut.upper().replace(".", "").replace(" ", "").strip()
    if "-" not in limpio:
        return None
    cuerpo, dv = limpio.rsplit("-", 1)
    if not cuerpo.isdigit() or len(dv) != 1:
        return None

    suma = 0
    multiplo = 2
    for c in reversed(cuerpo):
        suma += int(c) * multiplo
        multiplo = multiplo + 1 if multiplo < 7 else 2
    resto = 11 - (suma % 11)
    dv_esperado = "0" if resto == 11 else "K" if resto == 10 else str(resto)

    if dv != dv_esperado:
        return None
    return f"{cuerpo}-{dv}"


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/estado")
def estado():
    fecha = fecha_viaje()
    with lock:
        pasajeros = load_passengers()
    de_manana = [p for p in pasajeros if p["fecha"] == fecha]
    return jsonify(
        {
            "fechaViaje": fecha,
            "cupoTotal": CUPO_TOTAL,
            "cuposDisponibles": max(0, CUPO_TOTAL - len(de_manana)),
            "cerrado": not inscripcion_abierta(),
            "horaCierre": HORA_CIERRE,
            "pasajeros": de_manana,
        }
    )


@app.route("/api/inscribir", methods=["POST"])
def inscribir():
    data = request.get_json(force=True, silent=True) or {}
    nombre = (data.get("nombre") or "").strip()
    rut_crudo = (data.get("rut") or "").strip()
    area = (data.get("area") or "").strip()

    if not nombre:
        return jsonify({"error": "El nombre es obligatorio"}), 400

    if not rut_crudo:
        return jsonify({"error": "El RUT es obligatorio"}), 400

    rut = validar_rut(rut_crudo)
    if not rut:
        return jsonify({"error": "El RUT ingresado no es válido"}), 400

    if area not in AREAS_VALIDAS:
        return jsonify({"error": "Selecciona un área válida"}), 400

    if not inscripcion_abierta():
        return (
            jsonify(
                {
                    "error": f"Las inscripciones para mañana están cerradas (cierre diario {HORA_CIERRE} hs). "
                    "Vuelve a intentar después de medianoche para el siguiente viaje."
                }
            ),
            400,
        )

    fecha = fecha_viaje()
    with lock:
        pasajeros = load_passengers()
        de_manana = [p for p in pasajeros if p["fecha"] == fecha]

        if any(p["nombre"].strip().lower() == nombre.lower() for p in de_manana):
            return jsonify({"error": "Ya estás anotado/a en la lista de mañana"}), 400

        if any(p.get("rut") == rut for p in de_manana):
            return jsonify({"error": "Ese RUT ya está anotado para mañana"}), 400

        if len(de_manana) >= CUPO_TOTAL:
            return jsonify({"error": "No hay cupos disponibles para el viaje de mañana"}), 400

        nuevo = {
            "id": f"{int(time.time() * 1000)}-{len(pasajeros)}",
            "nombre": nombre,
            "rut": rut,
            "area": area,
            "fecha": fecha,
            "creado": ahora_local().isoformat(timespec="seconds"),
            "enviado": False,
        }
        pasajeros.append(nuevo)
        save_passengers(pasajeros)

    return jsonify(nuevo), 201


@app.route("/api/inscribir/<pid>", methods=["DELETE"])
def cancelar(pid):
    fecha = fecha_viaje()
    with lock:
        pasajeros = load_passengers()
        objetivo = next((p for p in pasajeros if p["id"] == pid), None)

        if objetivo is None:
            return jsonify({"error": "No encontrado"}), 404
        if objetivo["fecha"] != fecha:
            return jsonify({"error": "Solo se puede cancelar la lista abierta actual"}), 400

        pasajeros = [p for p in pasajeros if p["id"] != pid]
        save_passengers(pasajeros)

    return jsonify({"ok": True})


def construir_html(fecha, pasajeros):
    if pasajeros:
        filas = "".join(
            f"<tr><td>{i + 1}</td><td>{p['nombre']}</td><td>{p.get('rut', '')}</td>"
            f"<td>{p.get('area', '')}</td></tr>"
            for i, p in enumerate(pasajeros)
        )
        tabla = (
            "<table border='1' cellpadding='6' cellspacing='0' "
            "style='border-collapse:collapse;font-family:sans-serif'>"
            "<tr><th>#</th><th>Nombre</th><th>RUT</th><th>Área</th></tr>" + filas + "</table>"
        )
    else:
        tabla = "<p>No hay pasajeros anotados para este viaje.</p>"

    return (
        f"<h3>Listado de pasajeros - Bus del {fecha}</h3>"
        f"<p>Total pasajeros: {len(pasajeros)} / {CUPO_TOTAL}</p>" + tabla
    )


def enviar_lista(fecha, pasajeros):
    api_key = os.environ.get("BREVO_API_KEY")
    mail_from = os.environ.get("MAIL_FROM")

    if not api_key or not mail_from:
        print(
            f"[AVISO] Brevo no configurado (revisa BREVO_API_KEY/MAIL_FROM). No se envió "
            f"el correo del {fecha}. Pasajeros pendientes: {len(pasajeros)}"
        )
        return False

    payload = {
        "sender": {"email": mail_from},
        "to": [{"email": MAIL_TO}],
        "subject": f"Listado de pasajeros bus - {fecha}",
        "htmlContent": construir_html(fecha, pasajeros),
    }
    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print(f"[OK] Correo enviado a {MAIL_TO} con {len(pasajeros)} pasajeros ({fecha})")
            return True
    except urllib.error.HTTPError as e:
        print(f"[ERROR] Falló el envío de correo: {e.code} {e.read().decode('utf-8', 'ignore')}")
        return False
    except Exception as e:
        print(f"[ERROR] Falló el envío de correo: {e}")
        return False


def proceso_envio_diario():
    fecha = fecha_viaje()
    with lock:
        pasajeros = load_passengers()
        de_manana = [p for p in pasajeros if p["fecha"] == fecha and not p["enviado"]]
        enviado_ok = enviar_lista(fecha, de_manana)
        if enviado_ok:
            for p in pasajeros:
                if p["fecha"] == fecha:
                    p["enviado"] = True
            save_passengers(pasajeros)


@app.route("/api/enviar-diario", methods=["POST"])
def enviar_diario():
    """Dispara el envío del listado diario. Pensado para un cron externo (ej. cron-job.org)
    que llama a esta ruta a las 18:00, además del hilo interno de respaldo."""
    if CRON_SECRET and request.args.get("token") != CRON_SECRET:
        return jsonify({"error": "No autorizado"}), 403
    proceso_envio_diario()
    return jsonify({"ok": True})


def scheduler_loop():
    h, m = hora_cierre_parts()
    ultimo_envio = None
    while True:
        ahora = ahora_local()
        if ahora.hour == h and ahora.minute == m and ultimo_envio != ahora.date():
            proceso_envio_diario()
            ultimo_envio = ahora.date()
        time.sleep(20)


threading.Thread(target=scheduler_loop, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5050)), debug=False)
