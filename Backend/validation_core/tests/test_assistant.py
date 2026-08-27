from unittest.mock import patch

from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from validation_core.models import (
    Affectation,
    CustomUser,
    Gamme,
    Projet,
    Role,
    StepValidation,
)


@override_settings(ASSISTANT_LLM_ENABLED=False)
class AssistantMessageTests(APITestCase):
    def setUp(self):
        self.role = Role.objects.create(
            code="VALIDEUR",
            label="Valideur",
            access_level="VALIDEUR",
        )
        self.user = CustomUser.objects.create_user(
            username="Assistant Valideur",
            email="assistant.valideur@stellantis.com",
        )
        self.other_user = CustomUser.objects.create_user(
            username="Assistant Sans Acces",
            email="assistant.sans.acces@stellantis.com",
        )
        self.project = Projet.objects.create(
            nom_projet="Projet Atlas",
            nombre_vehicules=1,
        )
        self.gamme = Gamme.objects.create(
            projet=self.project,
            nom="Gamme freinage technique",
            nom_gamme="Freinage V2",
        )
        Affectation.objects.create(
            projet=self.project,
            role=self.role,
            user=self.user,
        )
        StepValidation.objects.create(
            gamme=self.gamme,
            ev_code="EV-001",
            step_code="STEP-001",
            user=self.user,
            cotation="NOK",
            commentaire="Valeur hors tolerance.",
        )

    def test_assistant_returns_grounded_gamme_analysis(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {"message": "Quel est l'etat de la gamme Freinage V2 ?"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "SUCCESS")
        self.assertEqual(response.data["data"]["gamme_id"], self.gamme.id)
        self.assertEqual(response.data["data"]["nok_count"], 1)
        self.assertTrue(response.data["suggestions"])

    def test_assistant_rejects_unassigned_gamme_id(self):
        self.client.force_authenticate(user=self.other_user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": "Quel est son etat ?",
                "gamme_id": self.gamme.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_assistant_requires_authentication(self):
        response = self.client.post(
            "/admin_config/assistant/message/",
            {"message": "Quel est l'etat de Freinage V2 ?"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_assistant_requests_clarification_without_gamme(self):
        second_gamme = Gamme.objects.create(
            projet=self.project,
            nom="Gamme reseau technique",
            nom_gamme="Reseau V1",
        )
        self.assertIsNotNone(second_gamme.id)
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {"message": "Quel est l'etat de la gamme ?"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "NEEDS_CLARIFICATION")
        self.assertGreaterEqual(len(response.data["matches"]), 2)

    def test_assistant_understands_accented_incomplete_question(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": (
                    "Pourquoi la gamme Freinage V2 "
                    "n'est-elle pas terminée ?"
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "EXPLAIN_GAMME")

    @patch(
        "validation_core.assistant.orchestrator.understand_question",
        return_value={
            "intent": "GET_INCOMPLETE_STEPS",
            "gamme_name": "Freinage V2",
        },
    )
    def test_assistant_uses_llm_intent_and_extracted_gamme(self, _mock_llm):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {"message": "Tu peux me dire ce qu'il reste dessus ?"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "SUCCESS")
        self.assertEqual(response.data["intent"], "GET_INCOMPLETE_STEPS")
        self.assertEqual(response.data["understanding_source"], "LLM")
        self.assertEqual(response.data["data"]["gamme_id"], self.gamme.id)

    def test_nok_answer_contains_grounded_step_and_comment(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": (
                    "Montre les anomalies de Freinage V2 "
                    "avec leurs commentaires"
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "GET_GAMME_NOK")
        self.assertIn("EV-001", response.data["answer"])
        self.assertIn("STEP-001", response.data["answer"])
        self.assertIn("Valeur hors tolerance", response.data["answer"])

    def test_recommendation_answer_exposes_explainable_vigilance(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": (
                    "Que dois-je verifier en priorite pour Freinage V2 ?"
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data["intent"],
            "GET_RECOMMENDATIONS",
        )
        self.assertIn("vigilance", response.data["data"])
        self.assertIn("score", response.data["data"]["vigilance"])
        self.assertIn("confirmees par l'equipe metier", response.data["answer"])

    def test_ev_question_returns_matching_validation_details(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": (
                    "Que se passe-t-il sur EV-001 de Freinage V2 ?"
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "GET_EV_STATUS")
        self.assertIn("EV-001", response.data["answer"])
        self.assertIn("STEP-001", response.data["answer"])

    @patch(
        "validation_core.assistant.orchestrator.generate_grounded_answer",
        return_value=(
            "La gamme contient un NOK confirme sur EV-001 / STEP-001."
        ),
    )
    @override_settings(
        ASSISTANT_LLM_ENABLED=True,
        ASSISTANT_LLM_GENERATE_ANSWERS=True,
    )
    def test_llm_answer_is_grounded_with_backend_facts(
        self,
        mock_answer,
    ):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": (
                    "Quels sont les soucis de la gamme Freinage V2 ?"
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["answer_source"], "LLM_GROUNDED")
        self.assertIn("EV-001", response.data["answer"])
        facts = mock_answer.call_args.kwargs["facts"]
        self.assertEqual(facts["nok_count"], 1)
        self.assertEqual(
            facts["anomalies_actives"][0]["step_code"],
            "STEP-001",
        )

    @patch(
        "validation_core.assistant.orchestrator.generate_grounded_answer"
    )
    @patch(
        "validation_core.assistant.orchestrator.understand_question"
    )
    def test_explicit_question_uses_fast_path_without_llm(
        self,
        mock_understanding,
        mock_answer,
    ):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": (
                    "Quels sont les NOK de la gamme Freinage V2 ?"
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["processing_mode"], "FAST_LOCAL")
        mock_understanding.assert_not_called()
        mock_answer.assert_not_called()

    @patch(
        "validation_core.assistant.orchestrator.generate_grounded_answer"
    )
    @patch(
        "validation_core.assistant.orchestrator.understand_question",
        return_value={
            "intent": "GET_GAMME_STATUS",
            "gamme_name": "Freinage V2",
            "ev_code": None,
        },
    )
    def test_ambiguous_question_uses_only_one_llm_call(
        self,
        mock_understanding,
        mock_answer,
    ):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {"message": "Tu peux me raconter ce qui se passe dessus ?"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["processing_mode"], "LLM_ROUTING")
        mock_understanding.assert_called_once()
        mock_answer.assert_not_called()

    def test_portfolio_question_ranks_accessible_gammes(self):
        second_gamme = Gamme.objects.create(
            projet=self.project,
            nom="Gamme reseau technique",
            nom_gamme="Reseau V1",
        )
        for index in range(2, 6):
            StepValidation.objects.create(
                gamme=self.gamme,
                ev_code=f"EV-00{index}",
                step_code=f"STEP-00{index}",
                user=self.user,
                cotation="NOK",
                commentaire=f"Defaut numero {index}.",
            )
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {"message": "Quelles gammes sont prioritaires a surveiller ?"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "GET_PRIORITY_GAMMES")
        self.assertEqual(response.data["data"]["kind"], "PORTFOLIO")
        self.assertEqual(response.data["data"]["analyzed_count"], 2)
        self.assertEqual(
            response.data["data"]["priority_gammes"][0]["gamme_id"],
            self.gamme.id,
        )
        self.assertNotEqual(second_gamme.id, self.gamme.id)

    def test_assistant_compares_two_named_gammes(self):
        second_gamme = Gamme.objects.create(
            projet=self.project,
            nom="Gamme reseau technique",
            nom_gamme="Reseau V1",
        )
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": (
                    "Compare la gamme Freinage V2 et la gamme Reseau V1"
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "COMPARE_GAMMES")
        self.assertEqual(response.data["data"]["kind"], "COMPARISON")
        ids = {
            item["gamme_id"] for item in response.data["data"]["gammes"]
        }
        self.assertEqual(ids, {self.gamme.id, second_gamme.id})

    @patch(
        "validation_core.assistant.orchestrator.understand_question",
        return_value={
            "intent": "GET_GAMME_STATUS",
            "gamme_name": "Freinage V2",
            "gamme_names": [],
            "ev_code": None,
        },
    )
    def test_conversation_history_is_sent_for_ambiguous_follow_up(
        self,
        mock_understanding,
    ):
        self.client.force_authenticate(user=self.user)
        history = [
            {
                "role": "user",
                "content": "Analyse la gamme Freinage V2",
            },
            {
                "role": "assistant",
                "content": "La gamme contient un NOK.",
            },
        ]

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": "Et maintenant, tu en penses quoi ?",
                "history": history,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "SUCCESS")
        self.assertEqual(
            mock_understanding.call_args.kwargs["history"],
            history,
        )

    @patch(
        "validation_core.assistant.orchestrator.understand_question"
    )
    def test_list_gammes_question_is_fast_and_does_not_fail(
        self,
        mock_understanding,
    ):
        second_gamme = Gamme.objects.create(
            projet=self.project,
            nom="Gamme reseau technique",
            nom_gamme="Reseau V1",
        )
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": (
                    "donne moi les noms des gammes dans le projets"
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "LIST_GAMMES")
        self.assertEqual(response.data["processing_mode"], "FAST_LOCAL")
        self.assertEqual(response.data["data"]["kind"], "GAMME_LIST")
        self.assertEqual(response.data["data"]["total"], 2)
        names = {
            item["name"]
            for project in response.data["data"]["projects"]
            for item in project["gammes"]
        }
        self.assertEqual(names, {"Freinage V2", "Reseau V1"})
        self.assertIsNotNone(second_gamme.id)
        mock_understanding.assert_not_called()

    def test_list_gammes_can_filter_an_explicit_project(self):
        other_project = Projet.objects.create(
            nom_projet="Projet Boreal",
            nombre_vehicules=1,
        )
        Affectation.objects.create(
            projet=other_project,
            role=self.role,
            user=self.user,
        )
        Gamme.objects.create(
            projet=other_project,
            nom="Gamme camera technique",
            nom_gamme="Camera Boreal",
        )
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": (
                    "Liste les gammes disponibles dans Projet Atlas"
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["data"]["total"], 1)
        self.assertEqual(
            response.data["data"]["projects"][0]["project_name"],
            "Projet Atlas",
        )

    def test_list_gammes_uses_project_context_without_project_name(self):
        other_project = Projet.objects.create(
            nom_projet="Projet Boreal",
            nombre_vehicules=1,
        )
        Affectation.objects.create(
            projet=other_project,
            role=self.role,
            user=self.user,
        )
        Gamme.objects.create(
            projet=other_project,
            nom="Gamme camera technique",
            nom_gamme="Camera Boreal",
        )
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": "Donne-moi les noms des gammes",
                "project_id": other_project.id,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["data"]["total"], 1)
        self.assertEqual(
            response.data["data"]["projects"][0]["project_name"],
            "Projet Boreal",
        )

    def test_small_talk_returns_a_natural_domain_welcome(self):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {"message": "Bonjour"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "SMALL_TALK")
        self.assertIn("PIV ADAS", response.data["answer"])
        self.assertTrue(response.data["question_suggestions"])

    @override_settings(
        ASSISTANT_LLM_ENABLED=True,
        ASSISTANT_LLM_GENERATE_ANSWERS=True,
    )
    @patch(
        "validation_core.assistant.orchestrator.generate_grounded_answer",
        return_value={
            "answer": (
                "Le point principal est le NOK de STEP-001 sur EV-001."
            ),
            "follow_up_questions": [
                "Voulez-vous voir le commentaire du NOK ?",
                "Quels steps restent a traiter ?",
            ],
        },
    )
    @patch(
        "validation_core.assistant.orchestrator.understand_question"
    )
    def test_free_form_question_uses_one_grounded_conversational_call(
        self,
        mock_understanding,
        mock_answer,
    ):
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {
                "message": "A ton avis, quel est le point important ici ?",
                "gamme_id": self.gamme.id,
                "history": [
                    {
                        "role": "user",
                        "content": "Parlons de Freinage V2.",
                    }
                ],
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["intent"], "ASK_GAMME")
        self.assertEqual(
            response.data["processing_mode"],
            "CONVERSATIONAL_LLM",
        )
        self.assertEqual(
            response.data["question_suggestions"][0],
            "Voulez-vous voir le commentaire du NOK ?",
        )
        mock_understanding.assert_not_called()
        mock_answer.assert_called_once()
        facts = mock_answer.call_args.kwargs["facts"]
        self.assertEqual(facts["anomalies_actives"][0]["ev_code"], "EV-001")

    def test_missing_excel_file_returns_degraded_analysis_not_500(self):
        self.gamme.fichier_gamme.name = (
            "gammes/fichiers/fichier_definitivement_absent.xlsm"
        )
        self.gamme.save(update_fields=["fichier_gamme"])
        self.client.force_authenticate(user=self.user)

        response = self.client.post(
            "/admin_config/assistant/message/",
            {"message": "Quels sont les NOK de Freinage V2 ?"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(response.data["data"]["plan_available"])
        self.assertTrue(response.data["data"]["data_warnings"])
        self.assertIn("EV-001", response.data["answer"])
