"""
ai/schemas.py
-------------
Esquemas Pydantic para la extracción y análisis semántico de conversaciones,
incluyendo análisis de sentimientos e interés percibido del prospecto.
"""

from typing import Literal, Optional, List
from pydantic import BaseModel, Field, ConfigDict


IntencionCompraType = Literal["baja", "media", "alta", "indeterminada"]
UrgenciaType = Literal["baja", "media", "alta", "indeterminada"]
FaseEmbudoType = Literal[
    "exploracion",
    "interes",
    "evaluacion",
    "cotizacion",
    "visita",
    "compra",
    "indeterminada"
]
SentimientoType = Literal["positivo", "neutral", "negativo", "frustrado", "indeterminado"]
InteresUsuarioType = Literal[
    "muy_interesado",
    "interesado",
    "tibio",
    "desinteresado",
    "indeterminado"
]


class AnalisisSemantico(BaseModel):
    """
    Esquema validado por Pydantic que captura señales semánticas,
    sentimiento e interés percibido extraídos por Gemini o por reglas.
    """
    model_config = ConfigDict(extra="forbid")

    intencion_compra: IntencionCompraType = Field(
        ...,
        description="Nivel de intención de compra detectado: baja, media, alta, indeterminada"
    )
    urgencia: UrgenciaType = Field(
        ...,
        description="Nivel de urgencia o inmediatez temporal del cliente: baja, media, alta, indeterminada"
    )
    fase_embudo: FaseEmbudoType = Field(
        ...,
        description="Fase del embudo comercial en la que se encuentra el cliente"
    )
    solicita_asesor: bool = Field(
        ...,
        description="True si el cliente pide explícitamente hablar o ser contactado por un asesor comercial"
    )
    solicita_cotizacion: bool = Field(
        ...,
        description="True si el cliente solicita cotización de precio, cuotas o costos"
    )
    solicita_cita: bool = Field(
        ...,
        description="True si el cliente solicita o confirma una cita o visita al concesionario"
    )
    objecion_principal: Optional[str] = Field(
        default=None,
        description="Principal objeción comercial detectada (ej. intereses altos, precio, requisitos) o None si no hay"
    )
    senales_compra: List[str] = Field(
        default_factory=list,
        description="Lista de señales explícitas de compra basadas estrictamente en la evidencia del texto"
    )
    confianza: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Nivel de confianza global del análisis semántico entre 0.0 y 1.0"
    )
    sentimiento: SentimientoType = Field(
        default="indeterminado",
        description="Tono emocional predominante del cliente: positivo, neutral, negativo, frustrado, indeterminado"
    )
    score_sentimiento: float = Field(
        default=0.0,
        ge=-1.0,
        le=1.0,
        description="Polaridad de sentimiento de -1.0 (muy negativo/frustrado) a +1.0 (muy positivo/entusiasta)"
    )
    interes_usuario: InteresUsuarioType = Field(
        default="indeterminado",
        description="Nivel de interés real percibido: muy_interesado, interesado, tibio, desinteresado, indeterminado"
    )
    motivo_sentimiento: Optional[str] = Field(
        default=None,
        description="Breve justificación basada en expresiones reales del cliente sobre su sentimiento e interés"
    )


class ResultadoExtraccion(BaseModel):
    """
    Resultado global de la extracción con metadatos de trazabilidad,
    variables semánticas y entidades comerciales.
    """
    modelo_extraccion: Literal["gemini", "reglas"] = Field(
        ...,
        description="Mecanismo utilizado para la extracción: 'gemini' o 'reglas' (fallback)"
    )
    version_extraccion: str = Field(
        default="1.0",
        description="Versión del motor de extracción"
    )
    analisis_semantico: AnalisisSemantico = Field(
        ...,
        description="Análisis semántico validado (producido por Gemini o mapeado en fallback)"
    )
    sku_motocicleta: Optional[str] = Field(
        default=None,
        description="SKU de la motocicleta identificada"
    )
    metodo_pago: Optional[str] = Field(
        default=None,
        description="Método de pago: 'Contado', 'Crédito' o None"
    )
    pago_inicial: Optional[int] = Field(
        default=None,
        description="Monto numérico de cuota inicial o 0 si declara no tener inicial"
    )
    intencion_declarada: Optional[str] = Field(
        default=None,
        description="Intención declarada según extractor tradicional ('Compra', 'Consulta', None)"
    )
    error_detalle: Optional[str] = Field(
        default=None,
        description="Detalle del error si se activó el fallback"
    )


class ResultadoScoringV2(BaseModel):
    """
    Resultado estructurado de Scoring V2 (V1 + Señales Semánticas).
    """
    puntaje_v1: float = Field(..., description="Puntaje original V1 (0-100)")
    puntaje_semantico: float = Field(..., description="Puntaje semántico ponderado (0-100)")
    puntaje_v2: float = Field(..., description="Puntaje combinado V2 (0.70*V1 + 0.30*Semántico)")
    temperatura_v2: str = Field(..., description="Temperatura comercial derivada de puntaje_v2")
    modelo_extraccion: str = Field(default="gemini", description="Mecanismo de extracción usado")
    version_scoring: str = Field(default="v2.0", description="Versión del modelo de scoring")
    razones_semanticas: List[str] = Field(default_factory=list, description="Evidencia y justificación semántica")
    analisis_semantico: Optional[AnalisisSemantico] = Field(default=None, description="Objeto de análisis semántico")
    razones_v1: Optional[dict] = Field(default=None, description="Detalle de razones del scoring V1")
