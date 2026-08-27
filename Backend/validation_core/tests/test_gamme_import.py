import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from validation_core.models import CustomUser, Gamme, Projet


class GammeImportTests(APITestCase):
    def setUp(self):
        self.media_directory = tempfile.TemporaryDirectory()
        self.media_override = override_settings(
            MEDIA_ROOT=self.media_directory.name
        )
        self.media_override.enable()

        self.admin = CustomUser.objects.create_superuser(
            username="Gamme Import Admin",
            email="gamme.import@stellantis.com",
            password="admin123456789",
        )
        self.project = Projet.objects.create(
            nom_projet="Projet import",
            nombre_vehicules=1,
        )
        self.client.force_authenticate(user=self.admin)

    def tearDown(self):
        self.media_override.disable()
        self.media_directory.cleanup()
        super().tearDown()

    def test_import_without_optional_associated_file(self):
        gamme_file = SimpleUploadedFile(
            "gamme_test.xlsm",
            b"not-a-real-workbook",
            content_type="application/vnd.ms-excel.sheet.macroEnabled.12",
        )

        response = self.client.post(
            "/admin_config/gammes/import/",
            {
                "projet": self.project.id,
                "fichierGamme": gamme_file,
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        gamme = Gamme.objects.get()
        self.assertEqual(gamme.original_associe_filename, "")
        self.assertEqual(gamme.nom_gamme, "")
