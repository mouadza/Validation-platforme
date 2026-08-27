import re

from django.conf import settings

from .llm_client import (
    AssistantLLMError,
    INTENTS,
    generate_grounded_answer,
    understand_question,
)
from .suggestions import build_gamme_suggestions
from .tools import (
    analyze_gamme,
    analyze_portfolio,
    compact_gamme_analysis,
    find_gamme_for_message,
    find_gammes_mentioned,
    list_accessible_gammes,
    normalize_text,
)


DEFAULT_QUESTION_SUGGESTIONS = [
    "Donne-moi une synthese de la gamme",
    "Quels sont les NOK avec leurs commentaires ?",
    "Quels EV et steps restent a traiter ?",
    "Quelles actions faut-il verifier en priorite ?",
]


def _extract_ev_code(message):
    match = re.search(
        r"\bEV[\s_-]*[A-Z0-9][A-Z0-9._/-]*\b",
        str(message or ""),
        flags=re.IGNORECASE,
    )
    return match.group(0).strip() if match else None


def understand_message(message, *, prefer_local=False, history=None):
    local_intent, is_confident = route_message_locally(message)
    if is_confident and (
        prefer_local or local_intent in {"UNKNOWN", "SMALL_TALK"}
    ):
        return {
            "intent": local_intent,
            "gamme_name": None,
            "gamme_names": [],
            "ev_code": _extract_ev_code(message),
            "source": "LOCAL",
        }

    try:
        llm_result = understand_question(message, history=history)
        if llm_result:
            intent = llm_result.get("intent")
            return {
                "intent": (
                    intent
                    if intent in INTENTS
                    else detect_intent(message)
                ),
                "gamme_name": llm_result.get("gamme_name"),
                "gamme_names": llm_result.get("gamme_names") or [],
                "ev_code": (
                    llm_result.get("ev_code")
                    or _extract_ev_code(message)
                ),
                "source": "LLM",
            }
    except AssistantLLMError:
        pass

    return {
        "intent": local_intent,
        "gamme_name": None,
        "gamme_names": [],
        "ev_code": _extract_ev_code(message),
        "source": "FALLBACK",
    }


def route_message_locally(message):
    text = normalize_text(message)
    if any(word in text for word in ("bonjour", "salut", "merci")) and len(
        text.split()
    ) <= 4:
        return "SMALL_TALK", True
    if (
        any(word in text for word in ("gamme", "gammes"))
        and any(
            word in text
            for word in (
                "nom",
                "noms",
                "liste",
                "lister",
                "quelles",
                "existe",
                "disponible",
            )
        )
        and not any(
            word in text
            for word in ("priorite", "prioritaire", "critique", "compare")
        )
    ):
        return "LIST_GAMMES", True
    if any(word in text for word in ("compare", "comparaison", "difference")):
        return "COMPARE_GAMMES", True
    if (
        any(word in text for word in ("gammes", "portefeuille", "ensemble"))
        and any(
            word in text
            for word in (
                "prioritaire",
                "priorite",
                "critique",
                "risque",
                "surveiller",
                "attention",
            )
        )
    ):
        return "GET_PRIORITY_GAMMES", True
    if any(
        phrase in text
        for phrase in (
            "toutes les gammes",
            "vue portefeuille",
            "synthese portefeuille",
            "resume portefeuille",
            "ensemble des gammes",
            "vue globale des gammes",
        )
    ):
        return "GET_PORTFOLIO_OVERVIEW", True
    if re.search(r"\bev[\s_-]*[a-z0-9]", text):
        return "GET_EV_STATUS", True
    if any(
        word in text
        for word in (
            "nok",
            "anomalie",
            "defaut",
            "probleme",
            "echec",
            "souci",
        )
    ):
        return "GET_GAMME_NOK", True
    if any(
        word in text
        for word in (
            "step",
            "reste",
            "restant",
            "incomplet",
            "manquant",
            "non traite",
        )
    ):
        return "GET_INCOMPLETE_STEPS", True
    if any(
        word in text
        for word in (
            "recommand",
            "priorite",
            "action",
            "risque",
            "vigilance",
            "faire",
        )
    ):
        return "GET_RECOMMENDATIONS", True
    if any(
        word in text
        for word in ("date", "planning", "duree", "jour", "calendrier")
    ):
        return "GET_DATES", True
    if any(
        word in text
        for word in ("vehicule", "vin", "cmq", "motorisation")
    ):
        return "GET_VEHICLE", True
    if any(
        word in text
        for word in (
            "activite",
            "derniere validation",
            "dernier changement",
            "validateur",
        )
    ):
        return "GET_ACTIVITY", True
    if any(
        word in text
        for word in (
            "procedure",
            "fonction",
            "piste",
            "boitier",
            "configuration",
            "detail",
        )
    ):
        return "GET_GAMME_DETAILS", True
    if any(
        word in text
        for word in (
            "pourquoi",
            "suggest",
            "verif",
            "aide",
            "terminee",
            "termine",
            "bloque",
        )
    ):
        return "EXPLAIN_GAMME", True
    if any(
        phrase in text
        for phrase in (
            "etat",
            "statut",
            "avancement",
            "progression",
            "ou en est",
            "synthese",
            "resume",
            "vue globale",
        )
    ):
        return "GET_GAMME_STATUS", True
    return "GET_GAMME_STATUS", False


def detect_intent(message):
    return route_message_locally(message)[0]


def _issue_text(issue):
    comment = issue.get("comment") or "aucun commentaire"
    return (
        f"{issue['ev_code']} / {issue['step_code']} : "
        f"{issue['cotation']} ({comment})"
    )


def _format_answer(analysis, suggestions, intent, ev_code=None):
    name = analysis["gamme_name"]
    progress = analysis["progress"]
    status = analysis["status_label"]
    data_warning = (
        " Attention : le fichier Excel source est indisponible ; "
        "l'analyse porte uniquement sur les cotations enregistrees."
        if not analysis.get("plan_available", True)
        else ""
    )

    if intent == "GET_GAMME_NOK":
        issues = analysis["active_issues"]
        if not issues:
            return (
                f"Aucun NOK actif n'est enregistre pour {name}. "
                f"La progression actuelle est de {progress} %."
            )
        details = " ; ".join(_issue_text(item) for item in issues[:5])
        suffix = (
            f" {len(issues) - 5} autre(s) anomalie(s) sont visibles "
            "dans le rapport."
            if len(issues) > 5
            else ""
        )
        return (
            f"{name} contient {analysis['nok_count']} NOK et "
            f"{analysis['nok_minor_count']} NOK mineur. "
            f"Details : {details}.{suffix}"
        ) + data_warning

    if intent == "GET_INCOMPLETE_STEPS":
        incomplete = analysis["incomplete_by_ev"]
        if not incomplete:
            return (
                f"Aucun step incomplet n'a ete detecte pour {name}. "
                f"{analysis['completed_steps']} step(s) disposent d'une "
                "cotation finale."
            ) + data_warning
        details = []
        for current_ev, steps in list(incomplete.items())[:6]:
            visible = ", ".join(str(step) for step in steps[:8])
            if len(steps) > 8:
                visible += f", +{len(steps) - 8} autre(s)"
            details.append(f"{current_ev} : {visible}")
        return (
            f"Il reste {analysis['incomplete_steps']} step(s) dans "
            f"{len(incomplete)} EV pour {name}. "
            + " ; ".join(details)
            + "."
        )

    if intent == "GET_RECOMMENDATIONS":
        actions = " ".join(
            f"{index}. {item['message']}"
            for index, item in enumerate(suggestions[:4], start=1)
        )
        vigilance = analysis["vigilance"]
        return (
            f"Vigilance technique {vigilance['level'].lower()} "
            f"({vigilance['score']}/100). {actions} "
            "Ces pistes doivent etre confirmees par l'equipe metier."
        )

    if intent == "GET_DATES":
        start = analysis["date_start"] or "non renseignee"
        end = analysis["date_end"] or "non renseignee"
        duration = analysis["planned_days"] or "non renseignee"
        return (
            f"Planning de {name} : debut {start}, fin {end}, "
            f"duree prevue {duration} jour(s)."
        )

    if intent == "GET_VEHICLE":
        vehicle = analysis["vehicle"]
        if not vehicle:
            return f"Aucun vehicule n'est associe a la gamme {name}."
        return (
            f"Vehicule de {name} : VIN {vehicle['vin']}, "
            f"CMQ {vehicle['cmq']}, motorisation "
            f"{vehicle['motorization']}."
        )

    if intent == "GET_ACTIVITY":
        details = analysis["validation_details"]
        if not details:
            return f"Aucune validation n'est encore enregistree pour {name}."
        latest = details[0]
        return (
            f"La derniere validation de {name} date du "
            f"{latest['validated_at']} : {latest['ev_code']} / "
            f"{latest['step_code']} cote {latest['cotation']} par "
            f"{latest['validator']}. "
            f"{analysis['recent_validations_7d']} validation(s) active(s) "
            "ont ete relevees sur les 7 derniers jours."
        )

    if intent == "GET_EV_STATUS":
        requested = normalize_text(ev_code)
        matching_results = [
            (code, result)
            for code, result in analysis["ev_results"].items()
            if not requested or requested in normalize_text(code)
        ]
        matching_steps = [
            item
            for item in analysis["validation_details"]
            if not requested
            or requested in normalize_text(item["ev_code"])
        ]
        if not matching_results and not matching_steps:
            return (
                f"L'EV {ev_code or 'demande'} n'a pas ete trouve "
                f"dans la gamme {name}."
            )
        result_text = ", ".join(
            f"{code} : {result}" for code, result in matching_results[:5]
        )
        step_text = " ; ".join(
            _issue_text(item) for item in matching_steps[:6]
        )
        return (
            f"Etat EV pour {name} : {result_text or 'resultat en cours'}. "
            f"Steps recents : {step_text or 'aucune cotation disponible'}."
        )

    if intent == "GET_GAMME_DETAILS":
        return (
            f"Configuration de {name} : procedure "
            f"{analysis['procedure_type'] or 'non renseignee'}, fonction "
            f"{analysis['function'] or 'non renseignee'}, pistes "
            f"{analysis['tracks'] or 'non renseignees'}, boitiers "
            f"{analysis['boxes'] or 'non renseignes'}."
        )

    if intent == "EXPLAIN_GAMME":
        if analysis["all_validated"]:
            return (
                f"Tous les EV detectes pour {name} disposent de cotations "
                "finales. Cela ne remplace pas la revue et la decision metier."
            )
        reasons = " ".join(item["message"] for item in suggestions[:4])
        return (
            f"{name} n'est pas encore complete : progression {progress} %. "
            f"{reasons}"
        )

    counts = analysis["ev_result_counts"]
    return (
            f"{name} est au statut « {status} » avec {progress} % de "
        f"progression. {analysis['completed_steps']} step(s) sont termines "
        f"et {analysis['incomplete_steps']} restent a traiter. "
        f"Resultats EV : {counts.get('OK', 0)} OK, "
        f"{counts.get('NOK', 0)} NOK, "
        f"{counts.get('NOK_mineur', 0)} NOK mineur et "
        f"{counts.get('IN_PROGRESS', 0)} en cours."
    ) + data_warning


def _grounding_facts(analysis, intent, ev_code=None):
    facts = {
        key: analysis[key]
        for key in (
            "gamme_name",
            "project_name",
            "status_label",
            "progress",
            "total_steps",
            "completed_steps",
            "incomplete_steps",
            "ok_count",
            "nok_count",
            "nok_minor_count",
            "all_validated",
            "plan_available",
            "data_warnings",
            "vigilance",
        )
    }
    if intent == "GET_GAMME_NOK":
        facts["anomalies_actives"] = analysis["active_issues"][:12]
    elif intent == "GET_INCOMPLETE_STEPS":
        facts["steps_incomplets_par_ev"] = analysis["incomplete_by_ev"]
    elif intent == "GET_DATES":
        facts.update(
            {
                "date_debut": analysis["date_start"],
                "date_fin": analysis["date_end"],
                "nombre_jours": analysis["planned_days"],
            }
        )
    elif intent == "GET_VEHICLE":
        facts["vehicule"] = analysis["vehicle"]
    elif intent == "GET_ACTIVITY":
        facts["derniere_activite"] = analysis["validation_details"][:10]
        facts["validations_7_derniers_jours"] = analysis[
            "recent_validations_7d"
        ]
    elif intent == "GET_EV_STATUS":
        requested = normalize_text(ev_code)
        facts["ev_demande"] = ev_code
        facts["resultats_ev"] = {
            code: result
            for code, result in analysis["ev_results"].items()
            if not requested or requested in normalize_text(code)
        }
        facts["steps_ev"] = [
            item
            for item in analysis["validation_details"]
            if not requested
            or requested in normalize_text(item["ev_code"])
        ][:15]
    elif intent == "GET_GAMME_DETAILS":
        facts.update(
            {
                "type_procedure": analysis["procedure_type"],
                "fonction": analysis["function"],
                "pistes": analysis["tracks"],
                "boitiers": analysis["boxes"],
                "vehicule": analysis["vehicle"],
            }
        )
    elif intent in {"EXPLAIN_GAMME", "GET_RECOMMENDATIONS"}:
        facts["anomalies_actives"] = analysis["active_issues"][:8]
        facts["steps_incomplets_par_ev"] = analysis["incomplete_by_ev"]
        facts["derniere_validation"] = analysis["last_validation_at"]
    elif intent == "ASK_GAMME":
        facts.update(
            {
                "resultats_ev": analysis["ev_results"],
                "anomalies_actives": analysis["active_issues"][:12],
                "steps_incomplets_par_ev": analysis["incomplete_by_ev"],
                "derniere_activite": analysis["validation_details"][:10],
                "vehicule": analysis["vehicle"],
                "date_debut": analysis["date_start"],
                "date_fin": analysis["date_end"],
                "type_procedure": analysis["procedure_type"],
                "fonction": analysis["function"],
                "pistes": analysis["tracks"],
                "boitiers": analysis["boxes"],
            }
        )
    else:
        facts["resultats_ev"] = analysis["ev_results"]
        facts["derniere_validation"] = analysis["last_validation_at"]
    return facts


def _question_suggestions(analysis):
    suggestions = [
        "Explique-moi les causes de vigilance",
        "Liste les NOK avec EV, step et commentaire",
        "Que reste-t-il a traiter par EV ?",
        "Quelles actions verifier en priorite ?",
        "Quelle est la derniere activite ?",
    ]
    if analysis["vehicle"]:
        suggestions.append("Quel vehicule est associe a cette gamme ?")
    return suggestions


def _portfolio_answer(portfolio, intent):
    summary = portfolio["summary"]
    ranked = portfolio["priority_gammes"]
    scope = (
        f"{portfolio['analyzed_count']} gamme(s) analysee(s)"
        f" sur {portfolio['total_accessible']} accessible(s)"
    )
    if not ranked:
        return "Aucune gamme accessible ne peut etre analysee."

    if intent == "GET_PRIORITY_GAMMES":
        details = " ; ".join(
            (
                f"{index}. {item['gamme_name']} "
                f"({item['project_name']}) : vigilance "
                f"{item['vigilance']['level'].lower()} "
                f"{item['vigilance']['score']}/100, "
                f"{item['nok_count']} NOK, "
                f"{item['incomplete_steps']} step(s) restant(s)"
            )
            for index, item in enumerate(ranked, start=1)
        )
        return (
            f"Classement technique sur {scope} : {details}. "
            "Ce classement sert a orienter la revue et ne remplace pas "
            "la priorisation de l'equipe metier."
        )

    return (
        f"Synthese de {scope} : progression moyenne "
        f"{summary['average_progress']} %, {summary['total_nok']} NOK, "
        f"{summary['total_nok_minor']} NOK mineur et "
        f"{summary['total_incomplete_steps']} step(s) incomplet(s). "
        f"{summary['high_vigilance_count']} gamme(s) ont une vigilance "
        "technique elevee."
    )


def _portfolio_payload(portfolio, intent, understanding_source):
    return {
        "status": "SUCCESS",
        "intent": intent,
        "understanding_source": understanding_source,
        "processing_mode": (
            "FAST_LOCAL"
            if understanding_source == "LOCAL"
            else "LLM_ROUTING"
        ),
        "answer_source": "ANALYTICS",
        "answer": _portfolio_answer(portfolio, intent),
        "matches": [],
        "data": {
            "kind": "PORTFOLIO",
            **portfolio,
        },
        "suggestions": [],
        "question_suggestions": [
            "Quelles sont les 5 gammes a surveiller ?",
            "Compare deux gammes",
            "Combien de NOK sont encore actifs ?",
            "Quelle gamme a le plus de steps restants ?",
        ],
        "links": [],
    }


def _comparison_payload(analyses, understanding_source):
    first, second = analyses[0], analyses[1]
    progress_gap = round(first["progress"] - second["progress"], 1)
    details = " ; ".join(
        (
            f"{item['gamme_name']} : {item['progress']} %, "
            f"{item['nok_count']} NOK, "
            f"{item['incomplete_steps']} step(s) restant(s), vigilance "
            f"{item['vigilance']['level'].lower()} "
            f"{item['vigilance']['score']}/100"
        )
        for item in analyses
    )
    answer = (
        f"Comparaison factuelle : {details}. Ecart de progression entre "
        f"{first['gamme_name']} et {second['gamme_name']} : "
        f"{abs(progress_gap)} point(s). La decision de priorite reste "
        "a confirmer par l'equipe metier."
    )
    return {
        "status": "SUCCESS",
        "intent": "COMPARE_GAMMES",
        "understanding_source": understanding_source,
        "processing_mode": (
            "FAST_LOCAL"
            if understanding_source == "LOCAL"
            else "LLM_ROUTING"
        ),
        "answer_source": "ANALYTICS",
        "answer": answer,
        "matches": [],
        "data": {
            "kind": "COMPARISON",
            "gammes": analyses,
        },
        "suggestions": [],
        "question_suggestions": [
            "Laquelle contient le plus de NOK ?",
            "Compare leurs steps restants",
            "Donne-moi les actions a verifier pour la premiere",
        ],
        "links": [
            {
                "label": f"Ouvrir {item['gamme_name']}",
                "url": f"/validation/{item['gamme_id']}",
            }
            for item in analyses
        ],
    }


def _gamme_list_payload(items, understanding_source):
    projects = {}
    for item in items:
        project = projects.setdefault(
            item["project_id"],
            {
                "project_id": item["project_id"],
                "project_name": item["project_name"],
                "gammes": [],
            },
        )
        project["gammes"].append(item)

    grouped = list(projects.values())
    if not items:
        answer = "Aucune gamme accessible n'a ete trouvee."
    else:
        project_texts = []
        for project in grouped:
            names = ", ".join(
                gamme["name"] for gamme in project["gammes"]
            )
            project_texts.append(
                f"{project['project_name']} ({len(project['gammes'])}) : "
                f"{names}"
            )
        answer = (
            f"Vous avez acces a {len(items)} gamme(s) dans "
            f"{len(grouped)} projet(s). "
            + " ; ".join(project_texts)
            + "."
        )

    return {
        "status": "SUCCESS",
        "intent": "LIST_GAMMES",
        "understanding_source": understanding_source,
        "processing_mode": "FAST_LOCAL",
        "answer_source": "DATABASE",
        "answer": answer,
        "matches": [],
        "data": {
            "kind": "GAMME_LIST",
            "total": len(items),
            "projects": grouped,
        },
        "suggestions": [],
        "question_suggestions": [
            "Donne-moi l'etat d'une de ces gammes",
            "Quelles gammes sont prioritaires ?",
            "Compare deux gammes de la liste",
        ],
        "links": [],
    }


def process_message(
    *,
    user,
    message,
    gamme_id=None,
    project_id=None,
    history=None,
):
    local_intent, local_is_confident = route_message_locally(message)
    prefetched_gamme = None
    prefetched_matches = None
    multi_gamme_intents = {
        "GET_PRIORITY_GAMMES",
        "GET_PORTFOLIO_OVERVIEW",
        "LIST_GAMMES",
        "COMPARE_GAMMES",
    }
    if (
        local_intent not in multi_gamme_intents
        and local_intent not in {"UNKNOWN", "SMALL_TALK"}
    ):
        prefetched_gamme, prefetched_matches = find_gamme_for_message(
            user=user,
            message=message,
            gamme_id=gamme_id,
        )

    if prefetched_gamme is not None and not local_is_confident:
        # Une gamme resolue fournit deja le contexte. Le meme et unique
        # appel LLM servira alors a produire la reponse libre.
        understanding = {
            "intent": "ASK_GAMME",
            "gamme_name": None,
            "gamme_names": [],
            "ev_code": _extract_ev_code(message),
            "source": "LOCAL",
        }
    else:
        understanding = understand_message(
            message,
            prefer_local=(
                prefetched_gamme is not None
                or local_intent in multi_gamme_intents
            ),
            history=history,
        )
    intent = understanding["intent"]
    gamme_name = understanding["gamme_name"]
    gamme_names = understanding["gamme_names"]
    ev_code = understanding["ev_code"]

    if intent == "SMALL_TALK":
        return {
            "status": "SUCCESS",
            "intent": intent,
            "understanding_source": "LOCAL",
            "processing_mode": "FAST_LOCAL",
            "answer_source": "CONVERSATION",
            "answer": (
                "Bonjour ! Je peux vous aider a explorer les projets et "
                "gammes PIV ADAS, expliquer les NOK, comparer les gammes "
                "ou identifier les points a verifier. Que souhaitez-vous "
                "analyser ?"
            ),
            "matches": [],
            "data": None,
            "suggestions": [],
            "question_suggestions": DEFAULT_QUESTION_SUGGESTIONS,
            "links": [],
        }

    if intent == "UNKNOWN":
        return {
            "status": "OUT_OF_SCOPE",
            "intent": intent,
            "understanding_source": understanding["source"],
            "answer": (
                "Je peux analyser les gammes PIV ADAS : progression, NOK, "
                "EV et steps restants, activité, véhicule, planning ou "
                "priorités de vérification."
            ),
            "matches": [],
            "data": None,
            "suggestions": [],
            "question_suggestions": DEFAULT_QUESTION_SUGGESTIONS,
        }

    if intent in {"GET_PRIORITY_GAMMES", "GET_PORTFOLIO_OVERVIEW"}:
        portfolio = analyze_portfolio(user=user, project_id=project_id)
        return _portfolio_payload(
            portfolio,
            intent,
            understanding["source"],
        )

    if intent == "LIST_GAMMES":
        context_project_id = None
        if gamme_id:
            context_gamme, _ = find_gamme_for_message(
                user=user,
                message=message,
                gamme_id=gamme_id,
            )
            context_project_id = context_gamme.projet_id
        items = list_accessible_gammes(
            user=user,
            project_id=context_project_id or project_id,
            message=message,
        )
        return _gamme_list_payload(
            items,
            understanding["source"],
        )

    if intent == "COMPARE_GAMMES":
        mentioned = find_gammes_mentioned(
            user=user,
            message=message,
            names=gamme_names,
        )
        if len(mentioned) < 2:
            portfolio = analyze_portfolio(user=user, limit=5)
            return {
                "status": "NEEDS_CLARIFICATION",
                "intent": intent,
                "understanding_source": understanding["source"],
                "answer": (
                    "Indiquez au moins deux gammes a comparer ou "
                    "selectionnez-les dans la liste."
                ),
                "matches": [
                    {
                        "id": item["gamme_id"],
                        "name": item["gamme_name"],
                        "project_id": item["project_id"],
                        "project_name": item["project_name"],
                        "status": item["status"],
                    }
                    for item in portfolio["gammes"][:5]
                ],
                "data": None,
                "suggestions": [],
                "question_suggestions": DEFAULT_QUESTION_SUGGESTIONS,
            }
        analyses = [
            compact_gamme_analysis(analyze_gamme(user=user, gamme=gamme))
            for gamme in mentioned[:4]
        ]
        return _comparison_payload(
            analyses,
            understanding["source"],
        )

    search_message = (
        f"{message} {gamme_name}" if gamme_name else message
    )
    if prefetched_gamme is not None:
        gamme, matches = prefetched_gamme, []
    elif (
        understanding["source"] == "LOCAL"
        and prefetched_matches is not None
    ):
        gamme, matches = None, prefetched_matches
    else:
        gamme, matches = find_gamme_for_message(
            user=user,
            message=search_message,
            gamme_id=gamme_id,
        )

    if gamme is None:
        return {
            "status": "NEEDS_CLARIFICATION",
            "intent": intent,
            "understanding_source": understanding["source"],
            "answer": (
                "Je n'ai pas pu identifier une gamme unique. "
                "Selectionnez la gamme concernee pour continuer."
            ),
            "matches": matches,
            "data": None,
            "suggestions": [],
            "question_suggestions": DEFAULT_QUESTION_SUGGESTIONS,
        }

    analysis = analyze_gamme(user=user, gamme=gamme)
    suggestions = build_gamme_suggestions(analysis)
    answer = _format_answer(analysis, suggestions, intent, ev_code)
    answer_source = "TEMPLATE"
    generated_follow_ups = []

    # Les faits simples restent instantanes. Les demandes d'explication
    # ou de recommandation beneficient d'une redaction LLM fondee sur les
    # preuves. Le routage local garantit au maximum une inference.
    analytical_intents = {"EXPLAIN_GAMME", "GET_RECOMMENDATIONS"}
    should_generate_answer = (
        settings.ASSISTANT_LLM_ENABLED
        and understanding["source"] == "LOCAL"
        and (
            settings.ASSISTANT_LLM_GENERATE_ANSWERS
            or intent in analytical_intents
        )
    )
    if should_generate_answer:
        try:
            generated_answer = generate_grounded_answer(
                question=message,
                intent=intent,
                facts=_grounding_facts(analysis, intent, ev_code),
                suggestions=suggestions,
                ev_code=ev_code,
                history=history,
            )
            if generated_answer:
                if isinstance(generated_answer, dict):
                    answer = generated_answer["answer"]
                    generated_follow_ups = generated_answer.get(
                        "follow_up_questions",
                        [],
                    )
                else:
                    # Compatibilite avec un client ou un mock plus ancien.
                    answer = generated_answer
                answer_source = "LLM_GROUNDED"
        except AssistantLLMError:
            pass

    return {
        "status": "SUCCESS",
        "intent": intent,
        "understanding_source": understanding["source"],
        "processing_mode": (
            "CONVERSATIONAL_LLM"
            if answer_source == "LLM_GROUNDED"
            else "FAST_LOCAL"
            if understanding["source"] == "LOCAL"
            else "LLM_ROUTING"
            if understanding["source"] == "LLM"
            else "FALLBACK"
        ),
        "answer_source": answer_source,
        "answer": answer,
        "matches": [],
        "data": analysis,
        "suggestions": suggestions,
        "question_suggestions": (
            generated_follow_ups or _question_suggestions(analysis)
        ),
        "links": [
            {
                "label": "Ouvrir la validation",
                "url": f"/validation/{gamme.id}",
            },
            {
                "label": "Voir le rapport",
                "url": f"/validation-report/{gamme.id}",
            },
        ],
    }
