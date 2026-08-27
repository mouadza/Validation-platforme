import json
import logging

from django.conf import settings


logger = logging.getLogger(__name__)


INTENTS = [
    "GET_GAMME_STATUS",
    "GET_GAMME_NOK",
    "GET_INCOMPLETE_STEPS",
    "EXPLAIN_GAMME",
    "GET_RECOMMENDATIONS",
    "GET_DATES",
    "GET_VEHICLE",
    "GET_ACTIVITY",
    "GET_EV_STATUS",
    "GET_GAMME_DETAILS",
    "GET_PRIORITY_GAMMES",
    "GET_PORTFOLIO_OVERVIEW",
    "LIST_GAMMES",
    "COMPARE_GAMMES",
    "UNKNOWN",
]


INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {
            "type": "string",
            "enum": INTENTS,
        },
        "gamme_name": {
            "type": ["string", "null"],
        },
        "gamme_names": {
            "type": "array",
            "items": {"type": "string"},
        },
        "ev_code": {
            "type": ["string", "null"],
        },
    },
    "required": [
        "intent",
        "gamme_name",
        "gamme_names",
        "ev_code",
    ],
}

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {
            "type": "string",
        },
        "follow_up_questions": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["answer", "follow_up_questions"],
}


SYSTEM_PROMPT = """
Tu analyses des questions en francais concernant des gammes PIV ADAS.

Retourne uniquement les informations demandees par le schema JSON.

Intentions :
- GET_GAMME_STATUS : etat ou avancement d'une gamme
- GET_GAMME_NOK : NOK ou problemes d'une gamme
- GET_INCOMPLETE_STEPS : steps restants ou non termines
- EXPLAIN_GAMME : pourquoi une gamme n'est pas terminee ou que verifier
- GET_RECOMMENDATIONS : priorites, actions, risques ou recommandations
- GET_DATES : dates, duree ou planning
- GET_VEHICLE : vehicule, VIN, CMQ ou motorisation
- GET_ACTIVITY : derniere validation, activite ou validateur
- GET_EV_STATUS : etat, resultat ou details d'un EV precis
- GET_GAMME_DETAILS : procedure, fonction, pistes, boitiers ou configuration
- GET_PRIORITY_GAMMES : gammes les plus critiques, prioritaires ou a surveiller
- GET_PORTFOLIO_OVERVIEW : synthese de toutes les gammes accessibles
- LIST_GAMMES : noms ou liste des gammes d'un projet
- COMPARE_GAMMES : comparaison explicite entre au moins deux gammes
- UNKNOWN : demande hors perimetre

N'invente jamais un nom de gamme.
Pour une comparaison, place tous les noms dans gamme_names.
Extrais ev_code uniquement si un EV precis est cite.
"""

ANSWER_SYSTEM_PROMPT = """
Tu es le copilote analytique d'une plateforme de validation PIV ADAS.
Reponds en francais a la question en utilisant EXCLUSIVEMENT les donnees
JSON fournies. N'invente aucun chiffre, nom, commentaire, date ou cause.

Regles :
- commence directement par la reponse utile ;
- donne les details concrets disponibles (EV, step, cotation, commentaire) ;
- limite la reponse a 90 mots ;
- si des donnees manquent, dis-le clairement ;
- distingue les faits des recommandations ;
- ne declare jamais qu'une gamme doit etre validee ou cloturee ;
- l'indicateur de vigilance est une aide technique, pas une decision metier ;
- reponds comme un assistant conversationnel naturel, pas comme un rapport ;
- tiens compte de l'historique sans reprendre un ancien chiffre comme un fait ;
- propose exactement 2 questions de suivi courtes dans follow_up_questions ;
- reste strictement dans le perimetre de l'application PIV ADAS ;
- n'utilise pas de Markdown complexe.
"""


class AssistantLLMError(Exception):
    pass


def _get_client():
    # Import tardif : une dependance Ollama absente ou un serveur Ollama
    # arrete ne doit jamais empecher Django de demarrer.
    from ollama import Client

    return Client(
        host=settings.ASSISTANT_LLM_HOST,
        timeout=settings.ASSISTANT_LLM_TIMEOUT,
    )


def _chat_json(*, messages, schema, num_predict):
    try:
        client = _get_client()
        response = client.chat(
            model=settings.ASSISTANT_LLM_MODEL,
            messages=messages,
            format=schema,
            stream=False,
            think=False,
            keep_alive="30m",
            options={
                "temperature": 0,
                "num_ctx": 2048,
                "num_predict": num_predict,
            },
        )
        return json.loads(response.message.content)
    except Exception as exc:
        logger.warning(
            "Assistant LLM indisponible, moteur de secours utilise: %s",
            exc,
        )
        raise AssistantLLMError(
            "Le modele de langage est indisponible."
        ) from exc


def understand_question(message, history=None):
    if not settings.ASSISTANT_LLM_ENABLED:
        return None

    conversation = [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            }
    ]
    for item in (history or [])[-6:]:
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            conversation.append({"role": role, "content": content})
    conversation.append({"role": "user", "content": message})

    return _chat_json(
        messages=conversation,
        schema=INTENT_SCHEMA,
        num_predict=100,
    )


def generate_grounded_answer(
    *,
    question,
    intent,
    facts,
    suggestions,
    ev_code=None,
    history=None,
):
    if not settings.ASSISTANT_LLM_ENABLED:
        return None

    payload = {
        "question": question,
        "intent": intent,
        "ev_code_demande": ev_code,
        "faits": facts,
        "suggestions_calculees": suggestions,
    }
    conversation = [
            {
                "role": "system",
                "content": ANSWER_SYSTEM_PROMPT,
            }
    ]
    for item in (history or [])[-6:]:
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            conversation.append({"role": role, "content": content})
    conversation.append(
        {
            "role": "user",
            "content": (
                "Reponds a la question actuelle avec ces donnees "
                "applicatives verifiees : "
                + json.dumps(
                    payload,
                    ensure_ascii=False,
                    default=str,
                )
            ),
        }
    )
    result = _chat_json(
        messages=conversation,
        schema=ANSWER_SCHEMA,
        num_predict=180,
    )
    answer = str(result.get("answer") or "").strip()
    if not answer:
        return None
    return {
        "answer": answer,
        "follow_up_questions": [
            str(item).strip()
            for item in result.get("follow_up_questions", [])[:3]
            if str(item).strip()
        ],
    }
