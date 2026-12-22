import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


class AracHatasi(Exception):
    """Modele gösterilecek, düzeltilebilir hata."""


@dataclass
class Baglam:
    izin: Any
    llm: Any
    hafiza: Any = None
    mod: str = "etkilesimli"  # etkilesimli | pencere | zamanli | test
    dizin: Path = field(default_factory=Path.home)
    iz: Callable = lambda *a, **k: None
    durum: Callable = lambda s: None
    iptal: threading.Event = field(default_factory=threading.Event)
    gruplar: set = field(default_factory=lambda: {"cekirdek"})
    olusturulan: set = field(default_factory=set)  # bu görevde ajanın oluşturduğu dosyalar
    ek: dict = field(default_factory=dict)
