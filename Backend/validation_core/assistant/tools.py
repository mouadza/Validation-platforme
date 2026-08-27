import re
import unicodedata
from collections import Counter
from datetime import timedelta
from difflib import SequenceMatcher

from django.utils import timezone

from validation_core.models import Gamme
from validation_core.models.results import StepValidation
from validation_core.services.access_control import (
    can_read_gamme,
    filter_gammes_for_user,
)
from validation_core.services.gamme_validation_dates import (
    get_gamme_ev_results,
    get_gamme_ev_validation_completion,
)


FINAL_COTATIONS = {"OK", "NOK", "NOK_mineur", "Non_cote"}


class AssistantToolError(Exception):
    def __init__(self, detail, code="TOOL_ERROR"):
        super().__init__(detail)
        self.detail = detail
        self.code = code


def normalize_text(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r"[^a-zA-Z0-9]+", " ", text.lower())
    return " ".join(text.split())


def gamme_display_name(gamme):
    return gamme.nom_gamme or gamme.nom or f"Gamme {gamme.id}"


def serialize_gamme_match(gamme):
    return {
        "id": gamme.id,
        "name": gamme_display_name(gamme),
        "project_id": gamme.projet_id,
        "project_name": gamme.projet.nom_projet,
        "status": gamme.status,
    }


def accessible_gammes(user):
    queryset = Gamme.objects.select_related(
        "projet",
        "vehicule",
        "type_procedure",
        "fonction_gamme",
    )
    return filter_gammes_for_user(queryset, user)


def list_accessible_gammes(*, user, project_id=None, message=None):
    queryset = accessible_gammes(user)
    if project_id:
        queryset = queryset.filter(projet_id=project_id)
    elif message:
        normalized_message = normalize_text(message)
        project_matches = [
            item["projet_id"]
            for item in queryset.values(
                "projet_id",
                "projet__nom_projet",
            ).distinct()
            if normalize_text(item["projet__nom_projet"])
            and normalize_text(item["projet__nom_projet"])
            in normalized_message
        ]
        if len(project_matches) == 1:
            queryset = queryset.filter(projet_id=project_matches[0])
    return [
        {
            **serialize_gamme_match(gamme),
            "function": (
                str(gamme.fonction_gamme)
                if gamme.fonction_gamme
                else None
            ),
            "procedure_type": (
                str(gamme.type_procedure)
                if gamme.type_procedure
                else None
            ),
        }
        for gamme in queryset.order_by("projet__nom_projet", "ordre", "id")
    ]


def find_gamme_for_message(*, user, message, gamme_id=None):
    queryset = accessible_gammes(user)

    if gamme_id:
        gamme = queryset.filter(id=gamme_id).first()
        if gamme:
            return gamme, []

        if Gamme.objects.filter(id=gamme_id).exists():
            raise AssistantToolError(
                "Vous n'avez pas acces a cette gamme.",
                code="FORBIDDEN",
            )
        raise AssistantToolError("Gamme introuvable.", code="NOT_FOUND")

    normalized_message = normalize_text(message)
    candidates = list(queryset.order_by("-created_at", "-id")[:300])

    if not candidates:
        raise AssistantToolError(
            "Aucune gamme accessible n'a ete trouvee.",
            code="NO_ACCESSIBLE_GAMME",
        )

    direct_matches = []
    for gamme in candidates:
        name = normalize_text(gamme_display_name(gamme))
        technical_name = normalize_text(gamme.nom)
        project_name = normalize_text(gamme.projet.nom_projet)

        if (
            name
            and name in normalized_message
            or technical_name
            and technical_name in normalized_message
        ):
            score = max(len(name), len(technical_name))
            if project_name and project_name in normalized_message:
                score += 1000
            direct_matches.append((score, gamme))

    if direct_matches:
        direct_matches.sort(key=lambda item: item[0], reverse=True)
        best_score = direct_matches[0][0]
        best_matches = [
            gamme for score, gamme in direct_matches if score == best_score
        ]
        if len(best_matches) == 1:
            return best_matches[0], []
        return None, [serialize_gamme_match(item) for item in best_matches[:5]]

    scored = []
    for gamme in candidates:
        name = normalize_text(gamme_display_name(gamme))
        if not name:
            continue
        score = SequenceMatcher(None, name, normalized_message).ratio()
        if score >= 0.46:
            scored.append((score, gamme))

    scored.sort(key=lambda item: item[0], reverse=True)
    if scored:
        best_score = scored[0][0]
        close_matches = [
            gamme for score, gamme in scored if best_score - score <= 0.08
        ][:5]
        if len(close_matches) == 1 and best_score >= 0.60:
            return close_matches[0], []
        return None, [serialize_gamme_match(item) for item in close_matches]

    recent = [serialize_gamme_match(item) for item in candidates[:5]]
    return None, recent


def find_gammes_mentioned(*, user, message, names=None):
    """Retourne les gammes accessibles explicitement citees."""
    normalized_message = normalize_text(
        " ".join([str(message or ""), *(names or [])])
    )
    matches = []
    for gamme in accessible_gammes(user).order_by("-created_at", "-id")[:300]:
        labels = {
            normalize_text(gamme_display_name(gamme)),
            normalize_text(gamme.nom),
        }
        if any(
            label and len(label) >= 3 and label in normalized_message
            for label in labels
        ):
            matches.append(gamme)
    return matches


def _latest_validations(gamme):
    latest = {}
    validations = (
        StepValidation.objects.filter(gamme=gamme)
        .select_related("user")
        .order_by("-created_at", "-id")
    )
    for validation in validations:
        key = (validation.ev_code or "UNKNOWN_EV", validation.step_code)
        latest.setdefault(key, validation)
    return latest


def _normalize_cotation(value):
    normalized = normalize_text(value).replace(" ", "_")
    if normalized == "ok":
        return "OK"
    if normalized == "nok":
        return "NOK"
    if normalized in {"nok_mineur", "nok_minor"}:
        return "NOK_mineur"
    if normalized.startswith("non_cot"):
        return "Non_cote"
    if normalized in {"a_coter", "acoter"}:
        return "A_coter"
    return str(value or "").strip()


def analyze_gamme(*, user, gamme):
    if not can_read_gamme(user, gamme):
        raise AssistantToolError(
            "Vous n'avez pas acces a cette gamme.",
            code="FORBIDDEN",
        )

    latest = _latest_validations(gamme)
    plan_available = True
    data_warnings = []
    try:
        completion = get_gamme_ev_validation_completion(gamme)
        ev_results = get_gamme_ev_results(gamme)
    except (FileNotFoundError, OSError):
        # Une restauration de base sans le volume media correspondant ne
        # doit pas rendre le copilote inutilisable. Dans ce cas, on analyse
        # uniquement les dernieres cotations connues sans inventer le plan.
        plan_available = False
        data_warnings.append(
            "Le fichier Excel de la gamme est indisponible. Les steps "
            "manquants et la progression globale ne peuvent pas etre "
            "confirmes."
        )
        completion = {
            "all_validated": False,
            "ev_order": [],
            "incomplete": {},
        }
        cotations_by_ev = {}
        for (ev_code, _step_code), validation in latest.items():
            cotations_by_ev.setdefault(ev_code, []).append(
                _normalize_cotation(validation.cotation)
            )
        ev_results = {}
        for ev_code, current_cotations in cotations_by_ev.items():
            if "NOK" in current_cotations:
                ev_results[ev_code] = "NOK"
            elif "NOK_mineur" in current_cotations:
                ev_results[ev_code] = "NOK_mineur"
            elif current_cotations and all(
                cotation in FINAL_COTATIONS
                for cotation in current_cotations
            ):
                ev_results[ev_code] = "OK"
            else:
                ev_results[ev_code] = "IN_PROGRESS"

    cotations = [
        _normalize_cotation(validation.cotation)
        for validation in latest.values()
    ]
    completed_steps = sum(
        cotation in FINAL_COTATIONS for cotation in cotations
    )
    incomplete_steps = sum(
        len(steps) for steps in completion["incomplete"].values()
    )
    total_steps = max(
        completed_steps + incomplete_steps,
        len(latest),
    )
    progress = (
        round((completed_steps / total_steps) * 100, 1)
        if total_steps
        else 0
    )
    last_validation = max(
        (validation.created_at for validation in latest.values()),
        default=None,
    )
    now = timezone.now()
    validation_details = []
    for validation in sorted(
        latest.values(),
        key=lambda item: (item.created_at, item.id),
        reverse=True,
    ):
        validation_details.append(
            {
                "ev_code": validation.ev_code or "UNKNOWN_EV",
                "step_code": validation.step_code,
                "cotation": _normalize_cotation(validation.cotation),
                "comment": validation.commentaire or "",
                "validator": (
                    validation.user.get_full_name()
                    or validation.user.username
                    or validation.user.email
                ),
                "validated_at": validation.created_at,
            }
        )

    active_issues = [
        item
        for item in validation_details
        if item["cotation"] in {"NOK", "NOK_mineur"}
    ]
    recent_activity = sum(
        item["validated_at"] >= now - timedelta(days=7)
        for item in validation_details
    )
    ev_result_counts = dict(Counter(ev_results.values()))

    vigilance_score = min(
        100,
        min(cotations.count("NOK") * 12, 48)
        + min(cotations.count("NOK_mineur") * 5, 20)
        + min(round((100 - progress) * 0.2), 20)
        + (
            12
            if last_validation
            and not completion["all_validated"]
            and last_validation < now - timedelta(days=7)
            else 0
        ),
    )
    if vigilance_score >= 60:
        vigilance_level = "ELEVEE"
    elif vigilance_score >= 30:
        vigilance_level = "MODEREE"
    else:
        vigilance_level = "FAIBLE"

    return {
        "gamme_id": gamme.id,
        "gamme_name": gamme_display_name(gamme),
        "project_id": gamme.projet_id,
        "project_name": gamme.projet.nom_projet,
        "status": gamme.status,
        "status_label": gamme.get_status_display(),
        "date_start": gamme.date_debut,
        "date_end": gamme.date_fin,
        "has_file": bool(gamme.fichier_gamme),
        "vehicle": (
            {
                "id": gamme.vehicule_id,
                "vin": gamme.vehicule.vin,
                "cmq": gamme.vehicule.cmq,
                "motorization": str(gamme.vehicule.motorisation),
            }
            if gamme.vehicule
            else None
        ),
        "procedure_type": (
            str(gamme.type_procedure) if gamme.type_procedure else None
        ),
        "function": (
            str(gamme.fonction_gamme) if gamme.fonction_gamme else None
        ),
        "tracks": gamme.pistes or None,
        "boxes": gamme.boitiers or None,
        "planned_days": gamme.nombre_jours,
        "plan_available": plan_available,
        "data_warnings": data_warnings,
        "all_validated": completion["all_validated"],
        "total_steps": total_steps,
        "completed_steps": completed_steps,
        "incomplete_steps": incomplete_steps,
        "progress": progress,
        "nok_count": cotations.count("NOK"),
        "nok_minor_count": cotations.count("NOK_mineur"),
        "ok_count": cotations.count("OK"),
        "ev_results": ev_results,
        "ev_result_counts": ev_result_counts,
        "incomplete_by_ev": completion["incomplete"],
        "last_validation_at": last_validation,
        "recent_validations_7d": recent_activity,
        "validation_details": validation_details[:100],
        "active_issues": active_issues[:50],
        "vigilance": {
            "score": vigilance_score,
            "level": vigilance_level,
            "note": (
                "Indicateur technique explicable, sans remplacement "
                "de la decision metier."
            ),
        },
    }


def compact_gamme_analysis(analysis):
    return {
        "gamme_id": analysis["gamme_id"],
        "gamme_name": analysis["gamme_name"],
        "project_id": analysis["project_id"],
        "project_name": analysis["project_name"],
        "status": analysis["status"],
        "status_label": analysis["status_label"],
        "progress": analysis["progress"],
        "completed_steps": analysis["completed_steps"],
        "incomplete_steps": analysis["incomplete_steps"],
        "nok_count": analysis["nok_count"],
        "nok_minor_count": analysis["nok_minor_count"],
        "last_validation_at": analysis["last_validation_at"],
        "vigilance": analysis["vigilance"],
    }


def analyze_portfolio(*, user, limit=20, project_id=None):
    queryset = accessible_gammes(user).order_by("-created_at", "-id")
    if project_id:
        queryset = queryset.filter(projet_id=project_id)
    total_accessible = queryset.count()
    analyses = [
        compact_gamme_analysis(analyze_gamme(user=user, gamme=gamme))
        for gamme in queryset[:limit]
    ]
    ranked = sorted(
        analyses,
        key=lambda item: (
            item["vigilance"]["score"],
            item["nok_count"],
            item["incomplete_steps"],
        ),
        reverse=True,
    )
    return {
        "scope": "ACCESSIBLE_GAMMES",
        "total_accessible": total_accessible,
        "analyzed_count": len(analyses),
        "truncated": total_accessible > len(analyses),
        "summary": {
            "average_progress": (
                round(
                    sum(item["progress"] for item in analyses)
                    / len(analyses),
                    1,
                )
                if analyses
                else 0
            ),
            "total_nok": sum(item["nok_count"] for item in analyses),
            "total_nok_minor": sum(
                item["nok_minor_count"] for item in analyses
            ),
            "total_incomplete_steps": sum(
                item["incomplete_steps"] for item in analyses
            ),
            "high_vigilance_count": sum(
                item["vigilance"]["level"] == "ELEVEE"
                for item in analyses
            ),
        },
        "priority_gammes": ranked[:5],
        "gammes": analyses,
    }
