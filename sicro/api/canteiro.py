from rest_framework import serializers
from rest_framework.permissions import BasePermission, SAFE_METHODS
from rest_framework.viewsets import ReadOnlyModelViewSet

from security.permissions import read_scope
from sicro.models import CanteiroContainerType, CanteiroInstallationReference


class SicroRead(read_scope("sicro")):
    pass


class CanteiroContainerTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = CanteiroContainerType
        fields = ("id", "code", "description", "length_m", "width_m", "unit_area_m2", "reference")


class CanteiroInstallationReferenceSerializer(serializers.ModelSerializer):
    container_code = serializers.CharField(source="container_type.code", read_only=True)
    container_description = serializers.CharField(source="container_type.description", read_only=True)
    unit_area_m2 = serializers.DecimalField(
        source="container_type.unit_area_m2", max_digits=8, decimal_places=3, read_only=True,
    )

    class Meta:
        model = CanteiroInstallationReference
        fields = (
            "id", "nature", "code", "name", "container_code",
            "container_description", "unit_area_m2", "position", "reference",
        )


class CanteiroContainerTypeViewSet(ReadOnlyModelViewSet):
    serializer_class = CanteiroContainerTypeSerializer
    permission_classes = [SicroRead]
    queryset = CanteiroContainerType.objects.all()


class CanteiroInstallationReferenceViewSet(ReadOnlyModelViewSet):
    serializer_class = CanteiroInstallationReferenceSerializer
    permission_classes = [SicroRead]
    queryset = CanteiroInstallationReference.objects.select_related("container_type").filter(active=True)
    filterset_fields = ("nature",)
