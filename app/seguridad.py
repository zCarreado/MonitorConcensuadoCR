"""Cifrado de campos, hash de secretos, sesiones firmadas y CSRF."""
import hashlib
import hmac
import secrets

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from itsdangerous import BadSignature, URLSafeTimedSerializer


class Cripto:
    """Cifrado a nivel de campo con Fernet (AES-128-CBC + HMAC). Admite rotación: la primera clave cifra,
    todas descifran. Complementa (no reemplaza) el cifrado del disco/PostgreSQL."""

    def __init__(self, claves):
        if not claves:
            raise ValueError("Se necesita al menos una clave de cifrado")
        self._f = MultiFernet([Fernet(k.encode() if isinstance(k, str) else k) for k in claves])

    def cifrar(self, texto: str) -> str:
        return self._f.encrypt(texto.encode("utf-8")).decode("ascii")

    def descifrar(self, token: str) -> str:
        try:
            return self._f.decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken as e:
            raise ValueError("No se pudo descifrar: clave incorrecta o dato alterado") from e


def hash_secreto(secreto: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(secreto.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${h.hex()}"


def verificar_secreto(secreto: str, almacenado: str) -> bool:
    try:
        _, n, r, p, salt, h = almacenado.split("$")
        calc = hashlib.scrypt(secreto.encode("utf-8"), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc.hex(), h)
    except (ValueError, TypeError):
        return False


def generar_codigo_acceso(persona_id: int) -> str:
    return f"{persona_id}-{secrets.token_urlsafe(9)}"


class Sesiones:
    def __init__(self, clave: str, max_edad: int = 3600):
        if len(clave) < 16:
            raise ValueError("CLAVE_SESION demasiado corta (mínimo 16 caracteres)")
        self._clave = clave
        self._s = URLSafeTimedSerializer(clave, salt="sesion")
        self.max_edad = max_edad

    def firmar(self, datos: dict) -> str:
        return self._s.dumps(datos)

    def leer(self, token):
        try:
            return self._s.loads(token, max_age=self.max_edad)
        except BadSignature:                    # incluye SignatureExpired
            return None

    def csrf(self, nonce: str) -> str:
        return hmac.new(self._clave.encode(), f"csrf:{nonce}".encode(), hashlib.sha256).hexdigest()

    def verificar_csrf(self, nonce: str, token: str) -> bool:
        return bool(token) and hmac.compare_digest(self.csrf(nonce), token)
