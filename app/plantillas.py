from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

DIR = Path(__file__).resolve().parent / "templates"


def crear_entorno() -> Environment:
    return Environment(loader=FileSystemLoader(str(DIR)), autoescape=select_autoescape(["html"]))
