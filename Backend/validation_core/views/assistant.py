from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from validation_core.assistant.orchestrator import process_message
from validation_core.assistant.serializers import AssistantMessageSerializer
from validation_core.assistant.tools import AssistantToolError


@extend_schema(
    tags=["Assistant"],
    summary="Interroger le copilote PIV ADAS",
    description=(
        "Analyse une question en francais, recherche une gamme accessible "
        "et retourne des faits ainsi que des suggestions explicables."
    ),
    request=AssistantMessageSerializer,
)
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def assistant_message(request):
    serializer = AssistantMessageSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    try:
        payload = process_message(
            user=request.user,
            message=serializer.validated_data["message"],
            gamme_id=serializer.validated_data.get("gamme_id"),
            project_id=serializer.validated_data.get("project_id"),
            history=serializer.validated_data.get("history", []),
        )
    except AssistantToolError as exc:
        response_status = {
            "NOT_FOUND": status.HTTP_404_NOT_FOUND,
            "FORBIDDEN": status.HTTP_403_FORBIDDEN,
        }.get(exc.code, status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "status": exc.code,
                "answer": exc.detail,
                "data": None,
                "suggestions": [],
                "matches": [],
            },
            status=response_status,
        )

    return Response(payload, status=status.HTTP_200_OK)
