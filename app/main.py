"""Aplicación web (FastAPI). Las rutas son delgadas: toda la lógica está en app/servicio.py.

Arranque (desarrollo, modo demo):   MODO_DEMO=1 uvicorn app.main:app --reload
NOTA: este archivo NO se ejecutó donde se preparó (no había FastAPI instalado); la lógica sí tiene pruebas.
"""
import secrets

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.ajustes import Ajustes
from app.fabrica import construir_servicio
from app.plantillas import DIR
from app.seguridad import Sesiones
from app.servicio import ErrorServicio, NoPermitido

aj = Ajustes()
aj.validar_arranque()                      # sin MODO_DEMO, no arranca si falta algo por completar
sv = construir_servicio(aj)
sesiones = Sesiones(aj.clave_sesion, max_edad=3600)
templates = Jinja2Templates(directory=str(DIR))
app = FastAPI(title="Monitor consensuado de conductas de riesgo", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def cabeceras(request: Request, call_next):
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'self'"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"
    return r


def render(request, plantilla, status=200, **ctx):
    return templates.TemplateResponse(request, plantilla, {"demo": aj.demo, **ctx}, status_code=status)


def sesion(request, tipo):
    tok = request.cookies.get("sesion")
    s = sesiones.leer(tok) if tok else None
    return s if s and s.get("tipo") == tipo else None


def con_cookie(resp, datos):
    resp.set_cookie("sesion", sesiones.firmar({**datos, "nonce": secrets.token_urlsafe(16)}),
                    httponly=True, samesite="strict", secure=not aj.demo, max_age=3600)
    return resp


def csrf_de(s):
    return sesiones.csrf(s["nonce"])


def csrf_ok(s, token):
    return sesiones.verificar_csrf(s["nonce"], token)


def render_aportar(request, s, status=200, error=None):
    return render(request, "aportar.html", status=status, csrf=csrf_de(s), error=error,
                  confianza=sv.listar_personas_confianza(s["id"]), audio=sv.audio_habilitado())


@app.get("/salud")
def salud():
    return {"estado": "ok"}


@app.get("/", response_class=HTMLResponse)
def inicio(request: Request):
    return render(request, "inicio.html")


# ---------------------------------------------------------------- personas
@app.get("/consentimiento", response_class=HTMLResponse)
def consentimiento(request: Request):
    return render(request, "consentimiento.html", texto=aj.texto_consentimiento)


@app.post("/consentimiento", response_class=HTMLResponse)
def aceptar(request: Request, acepto: str = Form("")):
    if acepto != "on":
        return render(request, "consentimiento.html", status=400, texto=aj.texto_consentimiento,
                      error="Debes aceptar el consentimiento para continuar.")
    pid, codigo = sv.registrar_persona(str(aj.p("version_politica")))
    resp = render(request, "codigo.html", codigo=codigo)
    return con_cookie(resp, {"tipo": "persona", "id": pid})


@app.get("/acceso", response_class=HTMLResponse)
def acceso(request: Request):
    return render(request, "acceso.html")


@app.post("/acceso", response_class=HTMLResponse)
def acceso_post(request: Request, codigo: str = Form("")):
    try:
        pid = sv.iniciar_sesion_persona(codigo)
    except ErrorServicio:
        return render(request, "acceso.html", status=401, error="Código inválido.")
    return con_cookie(RedirectResponse("/aportar", status_code=303), {"tipo": "persona", "id": pid})


@app.get("/aportar", response_class=HTMLResponse)
def aportar(request: Request):
    s = sesion(request, "persona")
    if not s:
        return RedirectResponse("/acceso", status_code=303)
    return render_aportar(request, s)


@app.post("/aportar", response_class=HTMLResponse)
def aportar_post(request: Request, texto: str = Form(""), csrf: str = Form("")):
    s = sesion(request, "persona")
    if not s:
        return RedirectResponse("/acceso", status_code=303)
    if not csrf_ok(s, csrf):
        return render(request, "error.html", status=400, mensaje="Solicitud no válida. Vuelve a intentarlo.")
    try:
        res = sv.enviar_aporte(s["id"], texto)
    except ErrorServicio as e:
        return render_aportar(request, s, 400, str(e))
    return render(request, "resultado.html", res=res)


@app.post("/confianza", response_class=HTMLResponse)
def confianza(request: Request, nombre: str = Form(""), contacto: str = Form(""), csrf: str = Form("")):
    s = sesion(request, "persona")
    if not s:
        return RedirectResponse("/acceso", status_code=303)
    if not csrf_ok(s, csrf):
        return render(request, "error.html", status=400, mensaje="Solicitud no válida.")
    try:
        sv.agregar_persona_confianza(s["id"], nombre, contacto)
    except ErrorServicio as e:
        return render_aportar(request, s, 400, str(e))
    return RedirectResponse("/aportar", status_code=303)


@app.post("/revocar", response_class=HTMLResponse)
def revocar(request: Request, csrf: str = Form("")):
    s = sesion(request, "persona")
    if not s:
        return RedirectResponse("/acceso", status_code=303)
    if not csrf_ok(s, csrf):
        return render(request, "error.html", status=400, mensaje="Solicitud no válida.")
    cuenta = sv.revocar(s["id"])
    resp = render(request, "revocado.html", cuenta=cuenta)
    resp.delete_cookie("sesion")
    return resp


# ---------------------------------------------------------------- audio (opcional; AssemblyAI)
@app.get("/audio", response_class=HTMLResponse)
def audio_get(request: Request):
    s = sesion(request, "persona")
    if not s:
        return RedirectResponse("/acceso", status_code=303)
    if not sv.audio_habilitado():
        return render(request, "error.html", status=404, mensaje="El reconocimiento de audio no está habilitado.")
    if not sv.consentimiento_audio_activo(s["id"]):
        return render(request, "consentimiento_audio.html", csrf=csrf_de(s), texto=aj.texto_consentimiento_audio)
    return render(request, "audio.html", csrf=csrf_de(s), max_mb=int(sv.max_bytes_audio() // (1024 * 1024)))


@app.post("/audio/consentimiento", response_class=HTMLResponse)
def audio_consentimiento(request: Request, acepto: str = Form(""), csrf: str = Form("")):
    s = sesion(request, "persona")
    if not s:
        return RedirectResponse("/acceso", status_code=303)
    if not csrf_ok(s, csrf):
        return render(request, "error.html", status=400, mensaje="Solicitud no válida.")
    if not sv.audio_habilitado():
        return render(request, "error.html", status=404, mensaje="El reconocimiento de audio no está habilitado.")
    if acepto != "on":
        return render(request, "consentimiento_audio.html", status=400, csrf=csrf_de(s),
                      texto=aj.texto_consentimiento_audio, error="Debes aceptar para enviar audio.")
    sv.aceptar_consentimiento_audio(s["id"], str(aj.a("version_consentimiento_audio")))
    return RedirectResponse("/audio", status_code=303)


@app.post("/audio", response_class=HTMLResponse)
def audio_post(request: Request, archivo: UploadFile = File(...), csrf: str = Form("")):
    s = sesion(request, "persona")
    if not s:
        return RedirectResponse("/acceso", status_code=303)
    if not csrf_ok(s, csrf):
        return render(request, "error.html", status=400, mensaje="Solicitud no válida.")
    datos = archivo.file.read(sv.max_bytes_audio() + 1)        # tope de lectura: no se acepta más del máximo
    try:
        res = sv.enviar_audio(s["id"], datos)
    except ErrorServicio as e:
        return render(request, "audio.html", status=400, csrf=csrf_de(s), error=str(e),
                      max_mb=int(sv.max_bytes_audio() // (1024 * 1024)))
    return render(request, "resultado.html", res=res)


# ---------------------------------------------------------------- equipo revisor
@app.get("/revision/acceso", response_class=HTMLResponse)
def rev_acceso(request: Request):
    return render(request, "revision_login.html")


@app.post("/revision/acceso", response_class=HTMLResponse)
def rev_acceso_post(request: Request, usuario: str = Form(""), clave: str = Form("")):
    try:
        rid = sv.autenticar_revisor(usuario, clave)
    except ErrorServicio:
        return render(request, "revision_login.html", status=401, error="Usuario o clave incorrectos.")
    return con_cookie(RedirectResponse("/revision", status_code=303), {"tipo": "revisor", "id": rid})


@app.get("/revision", response_class=HTMLResponse)
def rev_lista(request: Request):
    s = sesion(request, "revisor")
    if not s:
        return RedirectResponse("/revision/acceso", status_code=303)
    return render(request, "revision_lista.html", avisos=sv.listar_avisos())


@app.get("/revision/{aviso_id}", response_class=HTMLResponse)
def rev_detalle(request: Request, aviso_id: int):
    s = sesion(request, "revisor")
    if not s:
        return RedirectResponse("/revision/acceso", status_code=303)
    try:
        a = sv.detalle_aviso(aviso_id)
    except ErrorServicio as e:
        return render(request, "error.html", status=404, mensaje=str(e))
    return render(request, "revision_detalle.html", a=a, csrf=csrf_de(s),
                  puede_ver_texto=aj.p("revisor_ve_texto_original") is True, texto=None)


def _accion_revisor(request, aviso_id, csrf, fn):
    s = sesion(request, "revisor")
    if not s:
        return RedirectResponse("/revision/acceso", status_code=303)
    if not csrf_ok(s, csrf):
        return render(request, "error.html", status=400, mensaje="Solicitud no válida.")
    try:
        fn(s["id"])
    except NoPermitido as e:
        return render(request, "error.html", status=403, mensaje=str(e))
    except ErrorServicio as e:
        return render(request, "error.html", status=400, mensaje=str(e))
    return RedirectResponse("/revision", status_code=303)


@app.post("/revision/{aviso_id}/editar")
def rev_editar(request: Request, aviso_id: int, mensaje: str = Form(""), csrf: str = Form("")):
    return _accion_revisor(request, aviso_id, csrf, lambda rid: sv.editar_mensaje(aviso_id, rid, mensaje))


@app.post("/revision/{aviso_id}/aprobar")
def rev_aprobar(request: Request, aviso_id: int, csrf: str = Form("")):
    return _accion_revisor(request, aviso_id, csrf, lambda rid: sv.decidir_aviso(aviso_id, rid, True))


@app.post("/revision/{aviso_id}/rechazar")
def rev_rechazar(request: Request, aviso_id: int, csrf: str = Form("")):
    return _accion_revisor(request, aviso_id, csrf, lambda rid: sv.decidir_aviso(aviso_id, rid, False))


@app.post("/revision/{aviso_id}/ver-texto", response_class=HTMLResponse)
def rev_ver_texto(request: Request, aviso_id: int, csrf: str = Form("")):
    s = sesion(request, "revisor")
    if not s:
        return RedirectResponse("/revision/acceso", status_code=303)
    if not csrf_ok(s, csrf):
        return render(request, "error.html", status=400, mensaje="Solicitud no válida.")
    try:
        texto = sv.ver_texto_original(aviso_id, s["id"])
        a = sv.detalle_aviso(aviso_id)
    except NoPermitido as e:
        return render(request, "error.html", status=403, mensaje=str(e))
    except ErrorServicio as e:
        return render(request, "error.html", status=404, mensaje=str(e))
    return render(request, "revision_detalle.html", a=a, csrf=csrf_de(s), puede_ver_texto=True, texto=texto)
