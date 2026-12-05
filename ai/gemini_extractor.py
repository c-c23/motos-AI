"""
ai/gemini_extractor.py
----------------------
Extractor semántico y de sentimientos con Gemini (API oficial google-genai)
y mecanismo de fallback robusto hacia el extractor determinista por reglas.
"""

from __future__ import annotations
import os
import json
import logging
from typing import Any
from dotenv import load_dotenv

# Cargar variables de entorno si están disponibles en .env
load_dotenv()

from ai.schemas import AnalisisSemantico, ResultadoExtraccion
from services.extraction_service import (
    extract_conversation,
    _normalizar_texto,
    _obtener_textos_usuario,
)

logger = logging.getLogger("ai.gemini_extractor")

DEFAULT_MODEL = "gemini-3.8-flash"
EXTRACTION_VERSION = "1.0"

SYSTEM_PROMPT = """Eres un analista experto en inteligencia comercial para la industria de motocicletas en Colombia.
Tu tarea es analizar detalladamente el texto de una conversación entre un cliente potencial (lead) y un asesor/bot de concesionario de motos, extrayendo señales semánticas, intención comercial y sentimiento del usuario.

Analiza ÚNICAMENTE la evidencia contenida en la conversación.

Debes evaluar:
1. `intencion_compra`:
   - "alta": El cliente muestra intención firme de adquirir la motocicleta (cuenta con dinero para inicial, pide separar la moto, confirma que va en camino o solicita visita inmediata para compra).
   - "media": El cliente tiene interés concreto, pide cotización, pregunta cuotas o requisitos, pero no ha confirmado compra inmediata.
   - "baja": El cliente solo está mirando precios o curioseando sin intención de avance.
   - "indeterminada": El texto es insuficiente o no permite inferir la intención.

2. `urgencia`:
   - "alta": Acciones para hoy mismo, inmediatas ("ya voy en camino", "¿a qué hora puedo ir hoy?").
   - "media": Plan de compra o visita en el corto plazo (esta semana, próximos días).
   - "baja": Sin prisa o a largo plazo.
   - "indeterminada": No se expresa ningún marco de tiempo.

3. `fase_embudo`:
   - "exploracion": Solo mirando catálogo/precios sin modelo definido o en dudas iniciales.
   - "interes": Pregunta por un modelo específico o características.
   - "evaluacion": Evalúa opciones de pago, compara modelos o pregunta requisitos.
   - "cotizacion": Solicita formalmente que le envíen precio, plan de cuotas o cotización.
   - "visita": Agenda o confirma visita física al concesionario.
   - "compra": En proceso de cierre, separación o pago.
   - "indeterminada": No clasificable.

4. `solicita_asesor`: True si pide hablar o ser contactado por un asesor humano; False de lo contrario.
5. `solicita_cotizacion`: True si pide cotización, costos o cuota mensual; False de lo contrario.
6. `solicita_cita`: True si manifiesta intención de ir, probar la moto o agendar cita en la sede; False de lo contrario.
7. `objecion_principal`: Objeción detectada (ej. "Tasa de interés elevada", "Precio fuera de presupuesto", "Requisitos de crédito") o null si no existe.
8. `senales_compra`: Lista de frases o hechos explícitos sustentados en el texto que respaldan la intención de compra (ej. "Tiene 4 palos para cuota inicial", "Contrato indefinido", "Va en camino a la sede").
9. `confianza`: Número flotante entre 0.0 y 1.0 que indica la certidumbre del análisis.
10. `sentimiento`: Tono emocional del cliente:
   - "positivo": Entusiasmado, receptivo, amable, decidido o satisfecho con las opciones.
   - "neutral": Informativo o directo sin carga emocional marcada.
   - "negativo": Escéptico, desinteresado, molesto por precio/condiciones o rechazando la oferta.
   - "frustrado": Impaciente, quejándose de demoras, falta de respuesta o requisitos excesivos.
   - "indeterminado": Texto demasiado corto o ambiguo.
11. `score_sentimiento`: Número flotante entre -1.0 (muy negativo/frustrado) y +1.0 (muy positivo/entusiasta), donde 0.0 es neutral.
12. `interes_usuario`: Nivel real de interés percibido:
   - "muy_interesado": Sentimiento positivo + acciones concretas de cierre (cita, cuota inicial, separación, pago).
   - "interesado": Receptivo y consultando detalles concretos (modelo, cuotas, disponibilidad).
   - "tibio": Preguntas genéricas o comparando sin compromiso claro.
   - "desinteresado": Rechaza continuar, dice "solo estoy mirando" o muestra descontento/abandono.
   - "indeterminado": Insuficiente evidencia.
13. `motivo_sentimiento`: Breve frase explicando por qué se asignó ese sentimiento e interés según lo dicho por el cliente.

REGLAS CRÍTICAS:
- No inventar información ni asumir capacidad económica no expresada.
- Diferenciar hechos explícitos de inferencias.
- Las `senales_compra` y `motivo_sentimiento` deben estar sustentadas directamente en el texto.
- Generar estrictamente la respuesta en formato JSON de acuerdo con el esquema especificado.
"""


def _formatear_mensajes_para_prompt(mensajes: Any) -> str:
    """Convierte cualquier formato de entrada (str, list[str], list[dict]) a texto formateado."""
    if isinstance(mensajes, str):
        return mensajes.strip()

    if isinstance(mensajes, list):
        lineas = []
        for item in mensajes:
            if isinstance(item, str):
                lineas.append(item.strip())
            elif isinstance(item, dict):
                role = item.get("role") or item.get("remitente") or "usuario"
                content = item.get("content") or item.get("texto") or ""
                rol_str = "Cliente" if role in ("user", "cliente", "Cliente") else "Asesor"
                lineas.append(f"{rol_str}: {content}")
        return "\n".join(lineas)

    return str(mensajes)


def _convertir_a_lista_dicts(mensajes: Any) -> list[dict]:
    """Convierte la entrada a la estructura list[dict] esperada por el extractor determinista."""
    if isinstance(mensajes, list) and all(isinstance(m, dict) for m in mensajes):
        return mensajes

    if isinstance(mensajes, list) and all(isinstance(m, str) for m in mensajes):
        return [{"role": "user", "content": s} for s in mensajes]

    if isinstance(mensajes, str):
        lineas = [l.strip() for l in mensajes.split("\n") if l.strip()]
        result = []
        for l in lineas:
            if l.lower().startswith("cliente:") or l.lower().startswith("user:"):
                result.append({"role": "user", "content": l.split(":", 1)[1].strip()})
            elif l.lower().startswith("asesor:") or l.lower().startswith("bot:"):
                result.append({"role": "assistant", "content": l.split(":", 1)[1].strip()})
            else:
                result.append({"role": "user", "content": l})
        return result

    return [{"role": "user", "content": str(mensajes)}]


def analizar_sentimiento_reglas(
    mensajes: Any,
    extraccion_reglas: dict | None = None,
) -> dict[str, Any]:
    """
    Analizador determinista de sentimiento e interés de compra en español.
    Funciona en tiempo real en el simulador y como fallback garantizado cuando Gemini no está disponible.
    """
    mensajes_dict = _convertir_a_lista_dicts(mensajes)
    textos_cliente = _obtener_textos_usuario(mensajes_dict)
    if not textos_cliente:
        return {
            "sentimiento": "indeterminado",
            "score_sentimiento": 0.0,
            "interes_usuario": "indeterminado",
            "motivo_sentimiento": "Sin mensajes del cliente para evaluar sentimiento.",
        }

    texto_norm = _normalizar_texto(" ".join(textos_cliente))
    ext = extraccion_reglas or {}

    patrones_positivos_fuertes = [
        ("quiero comprar", 0.35),
        ("voy en camino", 0.40),
        ("hagale", 0.30),
        ("me encanta", 0.35),
        ("excelente", 0.30),
        ("perfecto", 0.25),
        ("genial", 0.25),
        ("super", 0.20),
        ("me interesa mucho", 0.35),
        ("donde firmo", 0.40),
        ("separar", 0.25),
        ("apartar", 0.25),
        ("cuando puedo ir", 0.25),
        ("hoy mismo", 0.25),
        ("de una", 0.25),
    ]
    patrones_positivos_suaves = [
        ("estoy interesado", 0.20),
        ("me interesa", 0.18),
        ("cotizacion", 0.12),
        ("cuota inicial", 0.15),
        ("tengo", 0.08),
        ("gracias", 0.10),
        ("listo", 0.12),
        ("dale", 0.15),
        ("claro", 0.10),
        ("quiero informacion", 0.10),
    ]
    patrones_frustracion = [
        ("pesimo", -0.45),
        ("horrible", -0.45),
        ("nadie responde", -0.45),
        ("nunca responden", -0.45),
        ("que demora", -0.35),
        ("demorado", -0.30),
        ("que pereza", -0.35),
        ("muy complicado", -0.30),
        ("muchos requisitos", -0.25),
        ("estafa", -0.60),
    ]
    patrones_negativos = [
        ("no me interesa", -0.50),
        ("no quiero", -0.40),
        ("no gracias", -0.35),
        ("muy caro", -0.35),
        ("carisimo", -0.40),
        ("demasiado caro", -0.40),
        ("tasa muy alta", -0.30),
        ("intereses altos", -0.30),
        ("solo mirando", -0.20),
        ("solo estoy mirando", -0.25),
        ("mas adelante", -0.20),
        ("despues", -0.15),
        ("no tengo plata", -0.30),
        ("cancelar", -0.40),
    ]

    score = 0.0
    evidencias_pos: list[str] = []
    evidencias_neg: list[str] = []
    frustrado = False

    for pat, peso in patrones_positivos_fuertes + patrones_positivos_suaves:
        if pat in texto_norm:
            score += peso
            evidencias_pos.append(pat)

    for pat, peso in patrones_frustracion:
        if pat in texto_norm:
            score += peso
            evidencias_neg.append(pat)
            frustrado = True

    for pat, peso in patrones_negativos:
        if pat in texto_norm:
            score += peso
            evidencias_neg.append(pat)

    # Señales comerciales estructuradas aportan confirmación objetiva de interés
    if ext.get("solicita_cita") is True:
        score += 0.25
        evidencias_pos.append("solicita cita")
    elif ext.get("solicita_cita") is False:
        score -= 0.15

    if ext.get("solicita_cotizacion") is True:
        score += 0.15
        evidencias_pos.append("solicita cotización")

    pago_inicial = ext.get("pago_inicial")
    if isinstance(pago_inicial, (int, float)) and pago_inicial > 0:
        score += 0.20
        evidencias_pos.append("declara cuota inicial")

    if ext.get("intencion_declarada") == "Compra":
        score += 0.15

    score = max(-1.0, min(1.0, round(score, 3)))

    if frustrado and score <= -0.15:
        sentimiento = "frustrado"
    elif score >= 0.20:
        sentimiento = "positivo"
    elif score <= -0.20:
        sentimiento = "negativo"
    else:
        sentimiento = "neutral"

    # Nivel de interés percibido
    if score >= 0.50 or (score >= 0.25 and ext.get("solicita_cita") is True):
        interes = "muy_interesado"
    elif score >= 0.15 or ext.get("solicita_cotizacion") is True or ext.get("sku_motocicleta"):
        if sentimiento in ("negativo", "frustrado"):
            interes = "tibio" if score > -0.35 else "desinteresado"
        else:
            interes = "interesado"
    elif score <= -0.25 or "solo mirando" in texto_norm or "no me interesa" in texto_norm:
        interes = "desinteresado"
    else:
        interes = "tibio"

    motivos = []
    if evidencias_pos:
        motivos.append("Señales positivas: " + ", ".join(evidencias_pos[:3]))
    if evidencias_neg:
        motivos.append("Fricción/rechazo: " + ", ".join(evidencias_neg[:3]))
    motivo_txt = " | ".join(motivos) if motivos else "Tono informativo sin carga emocional marcada."

    return {
        "sentimiento": sentimiento,
        "score_sentimiento": score,
        "interes_usuario": interes,
        "motivo_sentimiento": motivo_txt,
    }


def _obtener_cliente_gemini(client: Any = None) -> Any:
    """
    Instancia el cliente oficial de Gemini validando la presencia de GEMINI_API_KEY.
    Configura attempts=1 para evitar reintentos internos en errores de cuota (HTTP 429)
    y permitir fallback inmediato a reglas.
    """
    if client is not None:
        return client

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or not api_key.strip():
        raise ValueError("GEMINI_API_KEY no configurada o vacía en el entorno.")

    from google import genai
    from google.genai import types

    http_opts = types.HttpOptions(
        timeout=15000,
        retry_options=types.HttpRetryOptions(attempts=1)
    )
    return genai.Client(api_key=api_key, http_options=http_opts)


def extraer_analisis_semantico_gemini(
    mensajes: Any,
    client: Any = None,
    model: str = DEFAULT_MODEL
) -> AnalisisSemantico:
    """
    Invoca Gemini usando la API oficial y valida la respuesta contra el esquema AnalisisSemantico.
    Lanza excepciones en caso de error de red, API key faltante o JSON inválido.
    """
    gemini_client = _obtener_cliente_gemini(client)
    conversacion_texto = _formatear_mensajes_para_prompt(mensajes)

    prompt = (
        f"{SYSTEM_PROMPT}\n\n"
        f"--- CONVERSACIÓN A ANALIZAR ---\n"
        f"{conversacion_texto}\n"
        f"--- FIN DE CONVERSACIÓN ---\n\n"
        f"Extrae el análisis semántico y de sentimiento estrictamente según el esquema JSON solicitado."
    )

    interaction = gemini_client.interactions.create(
        model=model,
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": AnalisisSemantico.model_json_schema()
        }
    )

    output_raw = getattr(interaction, "output_text", None)
    if not output_raw and hasattr(interaction, "text"):
        output_raw = interaction.text

    if not output_raw:
        raise ValueError("Gemini devolvió una respuesta vacía sin texto.")

    # Validación Pydantic
    return AnalisisSemantico.model_validate_json(output_raw)


def _crear_analisis_fallback(
    extraccion_reglas: dict,
    mensajes: Any = None,
) -> AnalisisSemantico:
    """Mapea los datos del extractor determinista y el análisis de sentimiento al esquema AnalisisSemantico."""
    intencion = extraccion_reglas.get("intencion_declarada")
    solicita_cot = extraccion_reglas.get("solicita_cotizacion")
    solicita_cit = extraccion_reglas.get("solicita_cita")
    sku = extraccion_reglas.get("sku_motocicleta")

    if intencion == "Compra" or solicita_cit is True:
        intencion_compra = "alta"
    elif solicita_cot is True or sku is not None:
        intencion_compra = "media"
    elif intencion == "Consulta":
        intencion_compra = "baja"
    else:
        intencion_compra = "indeterminada"

    if solicita_cit is True:
        fase = "visita"
    elif solicita_cot is True:
        fase = "cotizacion"
    elif sku is not None:
        fase = "interes"
    else:
        fase = "exploracion" if intencion == "Consulta" else "indeterminada"

    if mensajes is not None:
        sent = analizar_sentimiento_reglas(mensajes, extraccion_reglas)
    else:
        # Inferencia mínima cuando solo existen variables estructuradas
        if solicita_cit is True:
            sent = {
                "sentimiento": "positivo",
                "score_sentimiento": 0.45,
                "interes_usuario": "muy_interesado",
                "motivo_sentimiento": "Solicita cita comercial (inferido desde extracción estructurada).",
            }
        elif intencion == "Compra":
            sent = {
                "sentimiento": "positivo",
                "score_sentimiento": 0.35,
                "interes_usuario": "interesado",
                "motivo_sentimiento": "Intención declarada de compra.",
            }
        else:
            sent = {
                "sentimiento": "neutral",
                "score_sentimiento": 0.0,
                "interes_usuario": "tibio" if intencion == "Consulta" else "indeterminado",
                "motivo_sentimiento": "Sin historial textual; inferencia desde variables estructuradas.",
            }

    return AnalisisSemantico(
        intencion_compra=intencion_compra,
        urgencia="indeterminada",
        fase_embudo=fase,
        solicita_asesor=False,
        solicita_cotizacion=bool(solicita_cot) if solicita_cot is not None else False,
        solicita_cita=bool(solicita_cit) if solicita_cit is not None else False,
        objecion_principal=None,
        senales_compra=[],
        confianza=0.5,
        sentimiento=sent["sentimiento"],
        score_sentimiento=sent["score_sentimiento"],
        interes_usuario=sent["interes_usuario"],
        motivo_sentimiento=sent["motivo_sentimiento"],
    )


def analizar_conversacion(
    mensajes: Any,
    catalogo: list[dict] | None = None,
    client: Any = None,
    model: str = DEFAULT_MODEL
) -> ResultadoExtraccion:
    """
    Función de alto nivel con flujo principal Gemini y fallback garantizado:

    1. Intenta Gemini -> Validación Pydantic -> Resultado IA (modelo_extraccion='gemini')
    2. Si falla (sin API key, timeout, error de red, error de esquema, etc.) ->
       Fallback a extractor determinista + análisis de sentimientos por reglas (modelo_extraccion='reglas')
    """
    catalogo_lista = catalogo or []
    mensajes_dict = _convertir_a_lista_dicts(mensajes)
    extraccion_reglas = extract_conversation(mensajes_dict, catalogo_lista)

    try:
        analisis_semantico = extraer_analisis_semantico_gemini(
            mensajes=mensajes,
            client=client,
            model=model
        )

        # Si un mock o respuesta omitió sentimiento (quedó en indeterminado), enriquecer con reglas
        if analisis_semantico.sentimiento == "indeterminado" and mensajes_dict:
            sent_fallback = analizar_sentimiento_reglas(mensajes_dict, extraccion_reglas)
            if sent_fallback["sentimiento"] != "indeterminado":
                analisis_semantico = analisis_semantico.model_copy(update=sent_fallback)

        return ResultadoExtraccion(
            modelo_extraccion="gemini",
            version_extraccion=EXTRACTION_VERSION,
            analisis_semantico=analisis_semantico,
            sku_motocicleta=extraccion_reglas.get("sku_motocicleta"),
            metodo_pago=extraccion_reglas.get("metodo_pago"),
            pago_inicial=extraccion_reglas.get("pago_inicial"),
            intencion_declarada=extraccion_reglas.get("intencion_declarada"),
            error_detalle=None
        )

    except Exception as exc:
        exc_str = str(exc)
        if "429" in exc_str or "quota" in exc_str.lower() or "too_many_requests" in exc_str.lower():
            logger.warning("Cuota Gemini agotada (HTTP 429), activando fallback inmediato a reglas: %s", exc)
        else:
            logger.warning("Fallo en extracción Gemini, activando fallback a reglas: %s", exc)

        analisis_fallback = _crear_analisis_fallback(extraccion_reglas, mensajes=mensajes_dict)

        return ResultadoExtraccion(
            modelo_extraccion="reglas",
            version_extraccion=EXTRACTION_VERSION,
            analisis_semantico=analisis_fallback,
            sku_motocicleta=extraccion_reglas.get("sku_motocicleta"),
            metodo_pago=extraccion_reglas.get("metodo_pago"),
            pago_inicial=extraccion_reglas.get("pago_inicial"),
            intencion_declarada=extraccion_reglas.get("intencion_declarada"),
            error_detalle=exc_str
        )
