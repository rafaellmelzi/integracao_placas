import re
import unicodedata
from typing import Optional, Dict

CATEGORY_SYNONYMS: Dict[str, list[str]] = {
    "BRAKE_DISC": [
        "DISCO", "DISCO DE FREIO", "DISCO FREIO", "DISCOS", "DISCO DE FREIO DIANTEIRO", "DISCO DE FREIO TRASEIRO"
    ],
    "BRAKE_PAD": [
        "PASTILHA", "PASTILHA DE FREIO", "PASTILHAS", "PASTILHA FREIO"
    ],
    "SHOCK_ABSORBER": [
        "AMORTECEDOR", "AMORTECEDORES", "AMORTECEDOR DIANTEIRO", "AMORTECEDOR TRASEIRO"
    ],
    "OIL_FILTER": [
        "FILTRO DE OLEO", "FILTRO OLEO", "FILTRO DE OLEO LUBRIFICANTE"
    ],
    "TIMING_BELT": [
        "CORREIA DENTADA", "CORREIA DE TRANSMISSAO", "CORREIA DENTADA DO MOTOR", "CORREIA"
    ],
    "CLUTCH_KIT": [
        "KIT EMBREAGEM", "KIT DE EMBREAGEM", "EMBREAGEM"
    ]
}

_STOP_WORDS = {"DE", "DO", "DA", "DOS", "DAS", "E", "PARA", "COM", "O", "A", "OS", "AS", "JOGO"}
_POSITION_WORDS = {
    "DIANTEIRO", "DIANTEIRA", "TRASEIRO", "TRASEIRA",
    "ESQUERDO", "ESQUERDA", "DIREITO", "DIREITA",
}


def _clean(query: str) -> str:
    text = unicodedata.normalize("NFD", (query or "").strip().upper())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"[^A-Z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _reduce(phrase: str) -> str:
    tokens = [token for token in phrase.split() if token not in _STOP_WORDS and token not in _POSITION_WORDS]
    return " ".join(tokens)


def normalize_part_query(query: str) -> Optional[str]:
    """Map a full part phrase to a category.

    A synonym matches only when it is the whole query, or the query minus
    stop/position words. A shorter synonym inside an unrelated phrase
    ("correia" inside "correia do alternador", "disco" inside "discoteca")
    does not classify the search.
    """
    clean = _clean(query)
    if not clean:
        return None
    reduced = _reduce(clean)
    best_code = None
    best_len = -1
    for category_code, synonyms in CATEGORY_SYNONYMS.items():
        for synonym in synonyms:
            normalized = _clean(synonym)
            if clean == normalized or (reduced and reduced == _reduce(normalized)):
                if len(normalized) > best_len:
                    best_code = category_code
                    best_len = len(normalized)
    return best_code


def part_search_tokens(query: str) -> list[str]:
    """Meaningful tokens used when the query is not a known category."""
    return [token for token in _clean(query).split() if token and token not in _STOP_WORDS]
