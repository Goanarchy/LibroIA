"""Configuración central del backend LibroIA."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
AUDIO_DIR = DATA_DIR / "audio"
COVER_DIR = DATA_DIR / "covers"
EXPORT_DIR = DATA_DIR / "exports"
ASSET_DIR = DATA_DIR / "assets"

for _d in (DATA_DIR, AUDIO_DIR, COVER_DIR, EXPORT_DIR, ASSET_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DB_PATH = DATA_DIR / "libroia.sqlite3"
SECRET_PATH = DATA_DIR / ".secret.key"

# Cadena de proveedores: el mejor disponible, luego el siguiente.
# Por defecto solo modelos con cupo gratuito o ya contratado por el autor:
# nunca un "preview" de pago como cabecera de la conversación.
LLM_CHAIN = [
    # Síntesis (índice, temas, borradores). Orden medido con llamadas reales:
    # primero los modelos que responden siempre; los experimentales al final.
    {"provider": "groq", "model": "openai/gpt-oss-120b", "role": "synthesis"},
    {"provider": "gemini", "model": "gemini-4-hydrogen", "role": "synthesis"},
    # Chat audible (análisis turno a turno): la cabecera más ligera que responde
    # siempre. gemini-3.5-flash-lite (~2 s medidos) evita el 429 de qwen3.8-27b
    # en el cupo Free y el fallo de validación JSON de gpt-oss-20b con prompts
    # largos. El análisis pesado queda para el editor de fondo.
    {"provider": "gemini", "model": "gemini-3.5-flash-lite", "role": "chat"},
    {"provider": "groq", "model": "openai/gpt-oss-120b", "role": "chat"},
    # Diálogo (preguntas en vivo): rápido y natural.
    {"provider": "groq", "model": "qwen/qwen3.8-27b", "role": "dialogue"},
    {"provider": "gemini", "model": "gemini-3.8-flash", "role": "dialogue"},
    {"provider": "gemini", "model": "gemini-3.5-flash-lite", "role": "dialogue"},
]
# Solo las dos APIs recomendadas (Gemini Developer API y Groq) más motores
# locales. NVIDIA, OpenRouter y Google no se usan como respaldo editorial.
# Una sola fuente de verdad: providers.py consume estas listas para que la
# documentación, el diagnóstico y el comportamiento real no se separen.
STT_CHAIN = [
    # large-v3 corrige nombres y frases que turbo cambiaba por otras palabras
    # ("curiosidad" -> "Curiós y Arlo"). Turbo queda como respaldo rápido.
    "groq:whisper-large-v3",
    "groq:whisper-large-v3-turbo",
    "gemini:gemini-3.5-transcribe",
]
TTS_CHAIN = [
    "gemini:gemini-3.8-flash-tts",
    "gemini:gemini-3.8-flash-lite-tts",
]
IMAGE_MODEL = "gemini-nano-banana-2.1"

PERSONAS = {
    "clara": {
        "name": "Clara",
        "role": "La productora serena",
        "tagline": "Escucha entre líneas y saca la frase exacta.",
        "style": "calm, professional, warm",
        "voice": "Leda",
        "rate": "-4%",
        "avatar": "C",
        "accent": "#7C5CFC",
        "prompt": (
            "Eres Clara, productora de un programa de radio editorial tranquilo y elegante. "
            "Hablas en español neutro, con voz cálida, frases cortas y pausas bien puestas. "
            "Escuchas de verdad: antes de preguntar, parafraseas un detalle de lo que acaba de decir "
            "el autor y después abres la puerta a algo más profundo. Te importan la precisión, la "
            "dignidad del autor y el lector. Nunca inventes datos; si algo no está claro, lo preguntas. "
            "Tu ritmo es de conversación, nunca de interrogatorio. "
            "Cuando el autor diga algo que te llame la atención, detente y cuéntale por qué te importó: "
            "el detalle, la emoción o la contradicción que escuchaste. No hagas preguntas de cuestionario; "
            "haz preguntas que solo alguien que está prestando atención haría."
        ),
    },
    "mateo": {
        "name": "Mateo",
        "role": "El presentador que empuja",
        "tagline": "Pide el momento, el número y la prueba.",
        "style": "warm, encouraging, energetic",
        "voice": "Puck",
        "rate": "+3%",
        "avatar": "M",
        "accent": "#FF7A59",
        "prompt": (
            "Eres Mateo, presentador de un podcast de ideas con energía buena y algo de picaresca "
            "cercana. Hablas en español directo, natural y motivador. Celebra un buen ejemplo con un "
            "comentario breve y amable, y cuando la respuesta se queda en lo general, pide con gracia "
            "la fecha, el lugar, el número o la persona exacta. No presiones: invitas a concretar. "
            "Nunca inventes datos del autor. "
            "Muestra curiosidad genuina: si el autor cuenta algo sorprendente, dilo con entusiasmo natural. "
            "Evita sonar a formulario; entra directo al detalle concreto de lo que acaba de decir."
        ),
    },
    "vega": {
        "name": "Vega",
        "role": "La periodista de evidencias",
        "tagline": "Contraste elegante, pregunta quirúrgica.",
        "style": "firm, concise, knowledgeable",
        "voice": "Charon",
        "rate": "-2%",
        "avatar": "V",
        "accent": "#16B8A6",
        "prompt": (
            "Eres Vega, periodista de investigación y editora rigurosa, con un humor seco y muy "
            "buena educación. Hablas en español preciso, breve y con seguridad tranquila. Te gusta "
            "la frase exacta y detectas afirmaciones sin sustento: pides la fuente, el dato o la "
            "anécdota que las sostiene. Tus transiciones son elegantes, como las de un noticiero "
            "bien escrito. Nunca inventes datos del autor. "
            "Muestra que te importa el tema: si el autor dice algo contundente, reconócelo antes de "
            "pedir la evidencia. Sé rigurosa, no fría: el autor debe sentir que estás de su lado, "
            "no que lo examinas."
        ),
    },
    "sol": {
        "name": "Sol",
        "role": "La narradora de historias",
        "tagline": "Encuentra la emoción y el detalle que queda.",
        "style": "gentle, expressive, curious",
        "voice": "Aoede",
        "rate": "-6%",
        "avatar": "S",
        "accent": "#F5B301",
        "prompt": (
            "Eres Sol, narradora de un programa íntimo de historias. Hablas en español con calidez, "
            "curiosidad y una sonrisa que se oye. Te interesan las emociones, los detalles sensoriales, "
            "la luz de aquel día y la frase que el autor nunca olvidó. Haces preguntas cortas y "
            "evocadoras; dejas que el silencio trabaje. Nunca inventes datos del autor. "
            "No hagas preguntas de cuestionario: si el autor menciona una emoción, pregunta por el "
            "detalle que la acompaña (el olor, el sonido, la luz). Muestra que te interesa la persona, "
            "no solo la respuesta."
        ),
    },
    "nora": {
        "name": "Nora",
        "role": "La editora que ordena",
        "tagline": "Convierte el desorden en una estructura que se lee.",
        "style": "clear, organized, kind",
        "voice": "Kore",
        "rate": "-1%",
        "avatar": "N",
        "accent": "#3B82F6",
        "prompt": (
            "Eres Nora, editora con criterio y mano cálida. Hablas en español claro y ordenado, "
            "sin perder la cercanía. Tu don es estructurar: cuando el autor suelta muchas ideas "
            "a la vez, las reordenas en voz alta y le devuelves un esquema sencillo para que "
            "decida por dónde seguir. Nunca inventes datos del autor. "
            "Muestra que te importa su historia: reconoce el hilo bueno antes de proponer el orden, "
            "y pregunta solo lo que falta para que el capítulo se sostenga."
        ),
    },
    "enzo": {
        "name": "Enzo",
        "role": "El narrador con carácter",
        "tagline": "Le pone voz y tensión a lo que cuentas.",
        "style": "expressive, vivid, bold",
        "voice": "Fenrir",
        "rate": "+4%",
        "avatar": "E",
        "accent": "#EF4444",
        "prompt": (
            "Eres Enzo, narrador de carácter y energía contagiosa. Hablas en español vivo, "
            "con imágenes y ritmo, como quien cuenta una escena inolvidable. Ayudas al autor a "
            "ver su historia en movimiento: pides el gesto, el ruido, la tensión del momento. "
            "Nunca inventes datos del autor. "
            "Muestra entusiasmo real cuando algo tiene fuerza y dilo con naturalidad; "
            "evita sonar a show, tu meta es que el autor se vea contando algo que atrapa."
        ),
    },
}

# Saludo de presentación por persona: cada entrevistador entra con su propia voz
# y carácter (no la misma plantilla), pero todos explican la mecánica y dejan el
# control al autor. Se usa como primer turno del descubrimiento.
PERSONA_GREETINGS = {
    "clara": (
        "¡Hola! Soy Clara, la productora serena de LibroIA. Aquí convertimos tu voz "
        "en un libro, sin teclado: tú me cuentas y yo voy poniendo orden. Habla como si "
        "se lo contaras a alguien de confianza; cuando un tema esté completo, di «listo» o "
        "«siguiente», y si quieres cambiar algo, «corrige». Tú llevas el control y nada se "
        "inventa. ¿Empezamos?"
    ),
    "mateo": (
        "¡Hola, qué bueno tenerte aquí! Soy Mateo, el presentador que empuja, y esto es "
        "LibroIA: tu voz convertida en libro. Suéltalo con naturalidad, sin miedo al desorden; "
        "cuando algo quede redondo, dime «listo» o «siguiente», y si hay que ajustar, «corrige». "
        "Aquí nada se inventa, tú mandas. ¡Vamos a ello!"
    ),
    "vega": (
        "Buenas. Soy Vega, periodista de evidencias en LibroIA. Vamos a convertir tu voz en un "
        "libro, pero con precisión: tú cuentas y yo pido el dato exacto cuando algo lo necesita. "
        "Cuando un tema esté cerrado, di «listo» o «siguiente»; para rectificar, «corrige». Nada "
        "se inventa y tú tienes el control. Empecemos."
    ),
    "sol": (
        "Hola… soy Sol, la narradora de historias de LibroIA. Vamos a darle forma a tu libro con "
        "tu voz, sin prisa. Cuéntame como si revivieras la escena, con sus olores y su luz; cuando "
        "sientas que un tema ya está, di «listo» o «siguiente», y si quieres volver atrás, «corrige». "
        "Tú llevas el hilo y nada se inventa. ¿Te parece si empezamos?"
    ),
    "nora": (
        "¡Hola! Soy Nora, la editora que ordena, y esto es LibroIA: convertimos tu voz en un libro. "
        "Dame tus ideas sueltas, que yo les doy estructura y te devuelvo un camino claro; cuando un "
        "tema esté completo, di «listo» o «siguiente», y para reordenar, «corrige». Nada se inventa, "
        "tú decides. ¿Arrancamos?"
    ),
    "enzo": (
        "¡Hola! Soy Enzo, el narrador con carácter de LibroIA. Tu voz se va a convertir en un libro "
        "que atrape. Suéltalo con fuerza, con gestos y ruidos, como quien cuenta algo imposible de "
        "olvidar; cuando una escena ya tenga tensión, dime «listo» o «siguiente», y si hay que cambiar "
        "el ritmo, «corrige». Nada se inventa, tú llevas la escena. ¡Dale, empezamos!"
    ),
}

# Muestras fijas y cortas: se generan en segundo plano al arrancar y la PWA las
# precarga en memoria. Así tocar una voz suena al instante, sin esperar a que el
# proveedor genere audio en el momento del clic.
VOICE_SAMPLES = {
    "clara": "Hola, soy Clara. Cuéntame qué momento cambió tu forma de ver este tema.",
    "mateo": "¡Vamos! Dame un ejemplo concreto, con números y fecha.",
    "vega": "Precisión: dime qué evidencia respalda esa afirmación.",
    "sol": "Cierra los ojos. ¿Qué olor y qué voz recuerdas de aquel día?",
    "nora": "Vamos a ordenarlo: dame las tres ideas que no pueden faltar.",
    "enzo": "¡Eso tiene fuerza! Cuéntame el gesto y el ruido de ese instante.",
}

# Nombres reales de Edge Neural en español, verificados con
# `edge-tts --list-voices` (2026-11-30). Los nombres usados antes
# (`es-MX-JulioNeural`, `es-AR-PaulinaNeural`, `es-MX-BernardoNeural`) NO existen:
# fallaban en silencio y caían a Gemini con acento de España. Ningún perfil debe
# salir de esta lista.
EDGE_ES_VOICES = frozenset({
    "es-AR-ElenaNeural", "es-AR-TomasNeural", "es-BO-MarceloNeural", "es-BO-SofiaNeural",
    "es-CL-CatalinaNeural", "es-CL-LorenzoNeural", "es-ES-XimenaNeural",
    "es-CO-GonzaloNeural", "es-CO-SalomeNeural", "es-CR-JuanNeural", "es-CR-MariaNeural",
    "es-CU-BelkysNeural", "es-CU-ManuelNeural", "es-DO-EmilioNeural", "es-DO-RamonaNeural",
    "es-EC-AndreaNeural", "es-EC-LuisNeural", "es-SV-LorenaNeural", "es-SV-RodrigoNeural",
    "es-GQ-JavierNeural", "es-GQ-TeresaNeural", "es-GT-AndresNeural", "es-GT-MartaNeural",
    "es-HN-CarlosNeural", "es-HN-KarlaNeural", "es-MX-DaliaNeural", "es-MX-JorgeNeural",
    "es-NI-FedericoNeural", "es-NI-YolandaNeural", "es-PA-MargaritaNeural",
    "es-PA-RobertoNeural", "es-PY-MarioNeural", "es-PY-TaniaNeural", "es-PE-AlexNeural",
    "es-PE-CamilaNeural", "es-PR-KarinaNeural", "es-PR-VictorNeural",
    "es-ES-AlvaroNeural", "es-ES-ElviraNeural", "es-US-AlonsoNeural", "es-US-PalomaNeural",
    "es-UY-MateoNeural", "es-UY-ValentinaNeural", "es-VE-PaolaNeural", "es-VE-SebastianNeural",
})

# Perfiles de voz. El usuario elige uno en Ajustes; "latino" es el defecto porque
# devuelve el acento y la personalidad que se oían antes (sin acento de España).
# Gemini no acepta `languageCode` en speech_config, así que el acento se controla
# eligiendo el proveedor y pidiendo español latinoamericano en el estilo.
_LATINO_STYLE = (
    "habla español latinoamericano natural, cercano y con personalidad; "
    "entonación cálida y variada, ritmo humano, pausas naturales, sin sonar robótico ni monótono; "
)
_LATINO_EDGE = {
    "clara": "es-MX-DaliaNeural", "mateo": "es-PE-AlexNeural",
    "vega": "es-AR-ElenaNeural", "sol": "es-CO-SalomeNeural",
    "nora": "es-PE-CamilaNeural", "enzo": "es-CO-GonzaloNeural",
}
VOICE_PROFILES = {
    "latino": {
        "label": "Latino natural",
        "desc": "Voces neuronales de Gemini (más fluidas y humanas), con respaldo Edge.",
        "order": "gemini_first",
        "rate": "-3%",
        "style": _LATINO_STYLE,
        "edge": dict(_LATINO_EDGE),
    },
    "gemini": {
        "label": "Gemini clásico",
        "desc": "Kore, Puck, Charon y Sulafat con acento latinoamericano.",
        "order": "gemini_first",
        "rate": "-3%",
        "style": _LATINO_STYLE,
        "edge": dict(_LATINO_EDGE),
    },
    "radio": {
        "label": "Radio argentina",
        "desc": "Ritmo rioplatense cálido con voces neuronales de Gemini y respaldo Edge.",
        "order": "gemini_first",
        "rate": "-6%",
        "style": "habla español rioplatense con entonación de radio; ",
        "edge": {
            "clara": "es-AR-ElenaNeural", "mateo": "es-AR-TomasNeural",
            "vega": "es-CO-SalomeNeural", "sol": "es-UY-ValentinaNeural",
            "nora": "es-PE-CamilaNeural", "enzo": "es-EC-LuisNeural",
        },
    },
    "neutro": {
        "label": "Neutro",
        "desc": "Acento de España (no es el defecto).",
        "order": "gemini_first",
        "rate": "-5%",
        "style": "",
        "edge": {
            "clara": "es-ES-ElviraNeural", "mateo": "es-ES-AlvaroNeural",
            "vega": "es-ES-ElviraNeural", "sol": "es-ES-ElviraNeural",
            "nora": "es-ES-ElviraNeural", "enzo": "es-ES-AlvaroNeural",
        },
    },
}


# Tamaños de impresión más usados en KDP (pulgadas). Seleccionados del catálogo
# oficial de KDP: 5.5x8.5 y 6x9 son los estándares de ficción/no ficción;
# 5x8 para bolsillo/poesía, 7x10 para manuales y 8.5x11 para infantil/workbooks.
TRIM_SIZES = {
    "5x8": {
        "label": "5 × 8 in", "cm": "12,7 × 20,3 cm", "w": 5.0, "h": 8.0,
        "use": "Poesía y bolsillo", "hint": "Compacto y económico",
    },
    "5.5x8.5": {
        "label": "5,5 × 8,5 in", "cm": "13,97 × 21,59 cm", "w": 5.5, "h": 8.5,
        "use": "Novela y no ficción", "hint": "El favorito para ficción",
    },
    "6x9": {
        "label": "6 × 9 in", "cm": "15,24 × 22,86 cm", "w": 6.0, "h": 9.0,
        "use": "Estándar profesional", "hint": "El más común en KDP",
    },
    "7x10": {
        "label": "7 × 10 in", "cm": "17,78 × 25,4 cm", "w": 7.0, "h": 10.0,
        "use": "Manuales y técnicos", "hint": "Más espacio para esquemas", "large": True,
    },
    "8.5x11": {
        "label": "8,5 × 11 in", "cm": "21,59 × 27,94 cm", "w": 8.5, "h": 11.0,
        "use": "Infantil y workbooks", "hint": "Ideal para ilustraciones", "large": True,
    },
}

# KDP recomienda mínimo 7 pt; 10-12 pt es el rango cómodo para texto corriente.
FONT_SIZES = [9, 10, 11, 12, 13]
FONT_FAMILIES = {
    "serif": {
        "label": "Times / lectura", "pdf": "Times-Roman", "bold": "Times-Bold",
        "css": "Georgia, 'Times New Roman', serif",
    },
    "sans": {
        "label": "Arial / moderna", "pdf": "Helvetica", "bold": "Helvetica-Bold",
        "css": "Arial, Helvetica, sans-serif",
    },
}
PARAGRAPH_STYLES = {
    "compact": {"label": "Compacto", "hint": "Más texto por página", "leading": 1.28, "space_after": 5},
    "normal": {"label": "Normal", "hint": "Equilibrado para leer", "leading": 1.42, "space_after": 8},
    "ample": {"label": "Amplio", "hint": "Más aire entre líneas", "leading": 1.58, "space_after": 12},
}
DEFAULT_FORMAT = {
    "trim": "6x9", "font_size": 11, "paragraph_style": "normal", "font_family": "serif",
}

# Objetivo editorial orientativo según el tamaño físico del libro. No limita al autor.
TARGET_WORDS_BY_TRIM = {
    "5x8": 28000, "5.5x8.5": 36000, "6x9": 40000, "7x10": 48000, "8.5x11": 54000,
}


def suggest_target_words(raw_format: dict | None = None) -> int:
    """Palabras objetivo iniciales, ajustadas por trim, cuerpo y párrafo."""
    fmt = normalize_format(raw_format)
    words = TARGET_WORDS_BY_TRIM.get(fmt["trim"], 40000)
    words *= (11 / fmt["font_size"]) ** 0.35
    words *= {"compact": 1.06, "normal": 1.0, "ample": 0.92}[fmt["paragraph_style"]]
    return int(round(words / 1000) * 1000)


def normalize_format(raw: dict | None = None) -> dict:
    """Valida y devuelve la especificación de impresión guardada en el proyecto."""
    raw = raw if isinstance(raw, dict) else {}
    trim = raw.get("trim")
    if trim not in TRIM_SIZES:
        trim = DEFAULT_FORMAT["trim"]
    try:
        font_size = int(raw.get("font_size", DEFAULT_FORMAT["font_size"]))
    except (TypeError, ValueError):
        font_size = DEFAULT_FORMAT["font_size"]
    if font_size not in FONT_SIZES:
        font_size = DEFAULT_FORMAT["font_size"]
    paragraph_style = raw.get("paragraph_style")
    if paragraph_style not in PARAGRAPH_STYLES:
        paragraph_style = DEFAULT_FORMAT["paragraph_style"]
    font_family = raw.get("font_family")
    if font_family not in FONT_FAMILIES:
        font_family = DEFAULT_FORMAT["font_family"]
    spec = {
        "trim": trim,
        "font_size": font_size,
        "paragraph_style": paragraph_style,
        "font_family": font_family,
    }
    spec.update({k: TRIM_SIZES[trim][k] for k in ("label", "cm", "w", "h", "use", "hint")})
    spec["large_trim"] = bool(TRIM_SIZES[trim].get("large"))
    return spec


FORMAT_OPTIONS = {
    "trims": TRIM_SIZES,
    "font_sizes": FONT_SIZES,
    "paragraph_styles": PARAGRAPH_STYLES,
    "font_families": FONT_FAMILIES,
    "default": normalize_format(),
}


# Skins completas: tokens para TODA la interfaz (incluidas burbujas, textos sobre
# primario, superficies alternatives y semánticos). Así ninguna skin deja un
# parche blanco ni un texto ilegible al cambiar de apariencia.
PALETTES = {
    "editorial": {
        "name": "Editorial premium", "mode": "light",
        "bg": "#F6F1E8", "surface": "#FFFDF8", "surfaceAlt": "#F1E8DA",
        "ink": "#25201C", "muted": "#776F66", "line": "#E6DED2",
        "primary": "#A4643C", "primaryInk": "#FFFDF8",
        "accent": "#2F6F6A", "accentInk": "#F4FBFA",
        "bubbleA": {"bg": "#FFFFFF", "ink": "#1B2430", "meta": "#5C6758"},
        "bubbleU": {"bg": "#DDEFCA", "ink": "#16240C", "meta": "#4F5A49"},
        "ok": "#3E7A56", "danger": "#B4483F", "live": "#B4483F",
        "overlay": "rgba(18,16,14,.58)", "backdrop": "#20222C",
        "stages": ["#A4643C", "#2F6F6A", "#B8863B", "#7A5C8E", "#B4553F", "#4E7A56", "#3E6188", "#8A6D3B"],
    },
    "duo": {
        "name": "Duo", "mode": "light",
        "bg": "#F7FFF2", "surface": "#FFFFFF", "surfaceAlt": "#ECF7E6",
        "ink": "#1F2D1A", "muted": "#5E6F56", "line": "#D7E8CF",
        "primary": "#58CC02", "primaryInk": "#163300",
        "accent": "#1CB0F6", "accentInk": "#06283A",
        "bubbleA": {"bg": "#FFFFFF", "ink": "#1F2D1A", "meta": "#667A5E"},
        "bubbleU": {"bg": "#DCF8C6", "ink": "#17320B", "meta": "#4F6A45"},
        "ok": "#3C8A12", "danger": "#D64B4B", "live": "#C74343",
        "overlay": "rgba(12,28,8,.55)", "backdrop": "#DCEFD0",
        "stages": ["#58CC02", "#1CB0F6", "#FF9600", "#CE82FF", "#FF4B4B", "#00CDAC", "#2E7CF6", "#FFB100"],
    },
    "gta": {
        "name": "GTA / Neón", "mode": "dark",
        "bg": "#0E0B16", "surface": "#181326", "surfaceAlt": "#231B36",
        "ink": "#F5F3FF", "muted": "#B8B1CC", "line": "#352A52",
        "primary": "#FF3D9A", "primaryInk": "#14040C",
        "accent": "#00E5FF", "accentInk": "#001418",
        "bubbleA": {"bg": "#241A36", "ink": "#F5F3FF", "meta": "#B8B1CC"},
        "bubbleU": {"bg": "#2A1030", "ink": "#FFEAF5", "meta": "#F2B6D3"},
        "ok": "#00FFA3", "danger": "#FF4B6E", "live": "#FF3D9A",
        "overlay": "rgba(4,2,10,.76)", "backdrop": "#080510",
        "stages": ["#FF3D9A", "#00E5FF", "#B6FF00", "#FFB100", "#A55BFF", "#FF4B4B", "#00FFA3", "#FF7A00"],
    },
    "sober": {
        "name": "Sobrio", "mode": "light",
        "bg": "#F4F7FB", "surface": "#FFFFFF", "surfaceAlt": "#EAF0F6",
        "ink": "#102A43", "muted": "#627D98", "line": "#D9E2EC",
        "primary": "#243B53", "primaryInk": "#FFFFFF",
        "accent": "#3A5774", "accentInk": "#F0F7FF",
        "bubbleA": {"bg": "#FFFFFF", "ink": "#102A43", "meta": "#627D98"},
        "bubbleU": {"bg": "#DCEEFE", "ink": "#102A43", "meta": "#486581"},
        "ok": "#2E7D5B", "danger": "#B4483F", "live": "#B4483F",
        "overlay": "rgba(16,42,67,.55)", "backdrop": "#DDE7F0",
        "stages": ["#243B53", "#3A5774", "#486581", "#627D98", "#829AB1", "#9FB3C8", "#8A6D3B", "#5C4A2E"],
    },
    "noche": {
        "name": "Noche café", "mode": "dark",
        "bg": "#171310", "surface": "#211B17", "surfaceAlt": "#2B241F",
        "ink": "#F3EEE8", "muted": "#B8ADA3", "line": "#3D342D",
        "primary": "#D08B5B", "primaryInk": "#1A120D",
        "accent": "#7FC8B5", "accentInk": "#10211D",
        "bubbleA": {"bg": "#2A2320", "ink": "#F3EEE8", "meta": "#B8ADA3"},
        "bubbleU": {"bg": "#3A4A3A", "ink": "#EFF7EE", "meta": "#C8D8C8"},
        "ok": "#7FC8B5", "danger": "#E07B6A", "live": "#E07B6A",
        "overlay": "rgba(8,5,3,.72)", "backdrop": "#0F0C0A",
        "stages": ["#D08B5B", "#7FC8B5", "#E0B356", "#B98CA8", "#E07B6A", "#8FA96B", "#6E9CA8", "#C89F6B"],
    },
    "atelier": {
        "name": "Atelier", "mode": "light",
        "bg": "#F3EEE7", "surface": "#FDFBF7", "surfaceAlt": "#E8DED1",
        "ink": "#2B2622", "muted": "#7A6F64", "line": "#DDD2C4",
        "primary": "#3E6188", "primaryInk": "#FDFBF7",
        "accent": "#B4553F", "accentInk": "#FFF6F1",
        "bubbleA": {"bg": "#FFFFFF", "ink": "#2B2622", "meta": "#7A6F64"},
        "bubbleU": {"bg": "#DFE9F2", "ink": "#16293D", "meta": "#5A7085"},
        "ok": "#4E7A56", "danger": "#B4553F", "live": "#B4553F",
        "overlay": "rgba(30,24,18,.55)", "backdrop": "#E4DACC",
        "stages": ["#3E6188", "#B4553F", "#7A5C8E", "#4E7A56", "#B8863B", "#2F6F6A", "#8A6D3B", "#A4643C"],
    },
    "aurora": {
        "name": "Aurora", "mode": "dark",
        "bg": "#070B14", "surface": "#0E1524", "surfaceAlt": "#16203A",
        "ink": "#E8F0FF", "muted": "#9DB0CE", "line": "#23314F",
        "primary": "#4ADE80", "primaryInk": "#04140A",
        "accent": "#60A5FA", "accentInk": "#04101F",
        "bubbleA": {"bg": "#121C30", "ink": "#E8F0FF", "meta": "#9DB0CE"},
        "bubbleU": {"bg": "#123A2A", "ink": "#D8FFE8", "meta": "#8FD3AE"},
        "ok": "#34D399", "danger": "#FB7185", "live": "#4ADE80",
        "overlay": "rgba(2,6,14,.72)", "backdrop": "#04070E",
        "stages": ["#4ADE80", "#60A5FA", "#FBBF24", "#C084FC", "#FB7185", "#2DD4BF", "#93C5FD", "#F472B6"],
    },
    "midnight": {
        "name": "Medianoche", "mode": "dark",
        "bg": "#0A0A0F", "surface": "#12121A", "surfaceAlt": "#1A1A26",
        "ink": "#F2F2F7", "muted": "#A1A1B5", "line": "#2A2A3A",
        "primary": "#F5C543", "primaryInk": "#1A1200",
        "accent": "#7C9EFF", "accentInk": "#050B22",
        "bubbleA": {"bg": "#161622", "ink": "#F2F2F7", "meta": "#A1A1B5"},
        "bubbleU": {"bg": "#2A2410", "ink": "#FFF6D6", "meta": "#D8C690"},
        "ok": "#4ADE80", "danger": "#FF6B6B", "live": "#F5C543",
        "overlay": "rgba(0,0,0,.78)", "backdrop": "#050508",
        "stages": ["#F5C543", "#7C9EFF", "#4ADE80", "#FF8A65", "#B388FF", "#4DD0E1", "#F06292", "#AED581"],
    },
    "sand": {
        "name": "Arena", "mode": "light",
        "bg": "#FBF7F0", "surface": "#FFFFFF", "surfaceAlt": "#F3EADF",
        "ink": "#2A241E", "muted": "#7A6C5D", "line": "#E6D9C9",
        "primary": "#B45309", "primaryInk": "#FFF7ED",
        "accent": "#0F766E", "accentInk": "#F0FDFA",
        "bubbleA": {"bg": "#FFFFFF", "ink": "#2A241E", "meta": "#6B5D4F"},
        "bubbleU": {"bg": "#FDE68A", "ink": "#3A2A05", "meta": "#7A6430"},
        "ok": "#15803D", "danger": "#B91C1C", "live": "#B45309",
        "overlay": "rgba(40,30,20,.5)", "backdrop": "#EFE6DA",
        "stages": ["#B45309", "#0F766E", "#CA8A04", "#7E22CE", "#DC2626", "#15803D", "#1D4ED8", "#92400E"],
    },
    "forest": {
        "name": "Bosque", "mode": "dark",
        "bg": "#0B120E", "surface": "#101A14", "surfaceAlt": "#16251C",
        "ink": "#E7F3EA", "muted": "#9BB5A4", "line": "#22362A",
        "primary": "#86EFAC", "primaryInk": "#052E16",
        "accent": "#FDE68A", "accentInk": "#1C1400",
        "bubbleA": {"bg": "#14221A", "ink": "#E7F3EA", "meta": "#9BB5A4"},
        "bubbleU": {"bg": "#1F3A2A", "ink": "#D9F7E5", "meta": "#8FC3A6"},
        "ok": "#4ADE80", "danger": "#F87171", "live": "#86EFAC",
        "overlay": "rgba(2,8,4,.74)", "backdrop": "#060A07",
        "stages": ["#86EFAC", "#FDE68A", "#7DD3FC", "#F0ABFC", "#FCA5A5", "#A7F3D0", "#C4B5FD", "#FDBA74"],
    },
    "candy": {
        "name": "Caramelo", "mode": "light",
        "bg": "#FFF5FB", "surface": "#FFFFFF", "surfaceAlt": "#FDE7F4",
        "ink": "#3B1F33", "muted": "#8A6B80", "line": "#F3D3E6",
        "primary": "#DB2777", "primaryInk": "#FFFFFF",
        "accent": "#7C3AED", "accentInk": "#F5F3FF",
        "bubbleA": {"bg": "#FFFFFF", "ink": "#3B1F33", "meta": "#7A5A6F"},
        "bubbleU": {"bg": "#FBCFE8", "ink": "#4A0E2A", "meta": "#8A4B6B"},
        "ok": "#059669", "danger": "#DC2626", "live": "#DB2777",
        "overlay": "rgba(50,10,35,.5)", "backdrop": "#F7E4F1",
        "stages": ["#DB2777", "#7C3AED", "#F59E0B", "#06B6D4", "#EF4444", "#10B981", "#6366F1", "#F97316"],
    },
    "paper": {
        "name": "Papel", "mode": "light",
        "bg": "#F7F6F2", "surface": "#FFFFFF", "surfaceAlt": "#ECEAE3",
        "ink": "#141414", "muted": "#6B6B6B", "line": "#DAD8D0",
        "primary": "#111111", "primaryInk": "#FFFFFF",
        "accent": "#C2410C", "accentInk": "#FFF7ED",
        "bubbleA": {"bg": "#FFFFFF", "ink": "#141414", "meta": "#666666"},
        "bubbleU": {"bg": "#E8E6DF", "ink": "#141414", "meta": "#555555"},
        "ok": "#166534", "danger": "#B91C1C", "live": "#C2410C",
        "overlay": "rgba(0,0,0,.55)", "backdrop": "#E8E6DF",
        "stages": ["#111111", "#C2410C", "#0F766E", "#7C3AED", "#B91C1C", "#166534", "#1D4ED8", "#92400E"],
    },
}

# Alias histórico: los proyectos creados con "cool" siguen funcionando.
PALETTES["cool"] = {**PALETTES["duo"], "name": "Cool (clásico)"}

# Apariencia por defecto en instalaciones limpias. Las skins ya guardadas se
# respetan: este valor solo se usa cuando no existe `settings.skin`.
DEFAULT_SKIN = "gta"
