from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from validation_core.models import Affectation, CustomUser, Projet
from validation_core.serializers.projet_serializers import ProjetSerializer


class ProjetSerializerTests(TestCase):
    def setUp(self):
        user = CustomUser.objects.create_user(
            username="Utilisateur historique",
            email="historique@external.stellantis.com",
        )
        self.project = Projet.objects.create(
            nom_projet="Projet historique",
            nombre_vehicules=0,
        )
        Affectation.objects.create(
            user=user,
            projet=self.project,
            role=None,
        )

    def test_serializes_legacy_affectation_without_role(self):
        data = ProjetSerializer(self.project).data

        self.assertEqual(
            data["affectations"],
            [{"user": "Utilisateur historique", "role": None}],
        )

    def test_project_list_endpoint_supports_affectation_without_role(self):
        admin = CustomUser.objects.create_superuser(
            username="Admin projets",
            email="admin.projets@stellantis.com",
            password="StrongPassword123!",
        )
        client = APIClient()
        client.force_authenticate(user=admin)

        response = client.get(reverse("ListeProjet"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]["id"], self.project.id)
        self.assertIsNone(response.data[0]["affectations"][0]["role"])
