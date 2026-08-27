from datetime import timedelta

from django.utils import timezone


def build_gamme_suggestions(analysis):
    """Retourne uniquement des pistes de verification explicables."""
    suggestions = []

    if not analysis.get("plan_available", True):
        suggestions.append(
            {
                "code": "RESTORE_GAMME_FILE",
                "title": "Restaurer le fichier de gamme",
                "message": (
                    "Le fichier Excel source est indisponible. Les cotations "
                    "connues restent consultables, mais la progression et "
                    "les steps manquants ne peuvent pas etre confirmes."
                ),
                "source": "gamme.fichier_gamme",
                "severity": "warning",
            }
        )

    if analysis["status"] == "CANCEL":
        suggestions.append(
            {
                "code": "CHECK_CANCELLATION",
                "title": "Verifier l'annulation",
                "message": (
                    "Cette gamme est annulee. Consultez son historique "
                    "pour connaitre le contexte."
                ),
                "source": "gamme.status",
                "severity": "info",
            }
        )
        return suggestions

    if analysis["incomplete_steps"] > 0:
        suggestions.append(
            {
                "code": "CHECK_INCOMPLETE_STEPS",
                "title": "Verifier les steps restants",
                "message": (
                    f"{analysis['incomplete_steps']} step(s) ne possedent "
                    "pas encore de cotation finale."
                ),
                "source": "validation.completion",
                "severity": "warning",
            }
        )

    if analysis["nok_count"] > 0:
        suggestions.append(
            {
                "code": "REVIEW_NOK",
                "title": "Examiner les NOK",
                "message": (
                    f"{analysis['nok_count']} cotation(s) NOK sont actives. "
                    "Verifiez leurs commentaires et les retests necessaires."
                ),
                "source": "validation.latest_cotations",
                "severity": "danger",
            }
        )

    if analysis["nok_minor_count"] > 0:
        suggestions.append(
            {
                "code": "REVIEW_MINOR_NOK",
                "title": "Examiner les NOK mineurs",
                "message": (
                    f"{analysis['nok_minor_count']} cotation(s) NOK mineur "
                    "sont actives. Verifiez leur justification."
                ),
                "source": "validation.latest_cotations",
                "severity": "warning",
            }
        )

    if not analysis["has_file"]:
        suggestions.append(
            {
                "code": "CHECK_GAMME_FILE",
                "title": "Verifier le fichier de gamme",
                "message": (
                    "Aucun fichier de gamme n'est actuellement associe "
                    "a cette gamme."
                ),
                "source": "gamme.fichier_gamme",
                "severity": "warning",
            }
        )

    last_activity = analysis.get("last_validation_at")
    if (
        last_activity
        and not analysis["all_validated"]
        and last_activity < timezone.now() - timedelta(days=7)
    ):
        suggestions.append(
            {
                "code": "CHECK_INACTIVITY",
                "title": "Verifier l'activite recente",
                "message": (
                    "Aucune nouvelle cotation n'a ete enregistree "
                    "depuis plus de 7 jours."
                ),
                "source": "validation.last_activity",
                "severity": "info",
            }
        )

    if analysis["all_validated"]:
        suggestions.append(
            {
                "code": "REVIEW_BEFORE_CLOSURE",
                "title": "Preparer la revue",
                "message": (
                    "Tous les EV detectes disposent de cotations finales. "
                    "Vous pouvez verifier le rapport et les commentaires "
                    "avant la revue metier."
                ),
                "source": "validation.completion",
                "severity": "success",
            }
        )
    elif not suggestions:
        suggestions.append(
            {
                "code": "CHECK_VALIDATION_DATA",
                "title": "Verifier les donnees de validation",
                "message": (
                    "Les informations disponibles ne permettent pas encore "
                    "de confirmer que la gamme est terminee."
                ),
                "source": "validation.completion",
                "severity": "info",
            }
        )

    return suggestions
