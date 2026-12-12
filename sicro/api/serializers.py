from rest_framework import serializers
from sicro.models import SourceFile, Composition, EquipmentItem, WorkmanItem, MaterialItem, AuxiliaryActivityItem, TransportItem, GenericItem, GenericDescription, Unit, MonetaryValue


class SourceFileFullyDetailedSerializer(serializers.ModelSerializer):

    # O arquivo fica no core (core.File); os campos continuam os mesmos na API.
    source_file = serializers.SerializerMethodField()
    original_name = serializers.CharField(read_only=True)
    sha256 = serializers.CharField(read_only=True)
    file_format = serializers.CharField(read_only=True)
    uploaded_at = serializers.DateTimeField(read_only=True, allow_null=True)

    class Meta:
        model = SourceFile
        fields = ['id', 'methodology',  'uf', 'data_base', 'source_file','type_system', 'type_file', 'status',
                  'original_name', 'sha256', 'file_format', 'uploaded_at']


    def get_source_file(self, obj):
        if not obj.upload_id:
            return None
        url = obj.upload.file.url
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class SourceFilePartiallyDetailedSerializer(serializers.ModelSerializer):

    class Meta:
        model = SourceFile
        fields = ['id', 'uf', 'data_base']


class GenericDescriptionSerializer(serializers.ModelSerializer):

    source_files = serializers.SlugRelatedField(many=True, read_only=True, slug_field='data_base')
    generic_item = serializers.SlugRelatedField(read_only=True, slug_field='code')

    class Meta:
        model = GenericDescription
        fields = ['id', 'source_files', 'generic_item', 'group', 'description']       


class GenericItemSerializer(serializers.ModelSerializer):

    source_files = serializers.SlugRelatedField(many=True, read_only=True, slug_field='data_base')
    descriptions = GenericDescriptionSerializer(many=True, read_only=True)

    class Meta:
        model = GenericItem
        fields = ['id', 'code', 'source_files', 'descriptions']


class UnitSerializer(serializers.ModelSerializer):

    class Meta:
        model = Unit
        fields = ['id', 'unit', 'dimensional']


class MonetaryValueSerializer(serializers.ModelSerializer):

    source_file = SourceFilePartiallyDetailedSerializer(read_only=True)
    generic_item = serializers.SlugRelatedField(read_only=True, slug_field='code')
    unit = serializers.SlugRelatedField(read_only=True, slug_field='unit')

    description = serializers.SerializerMethodField()

    class Meta:
        model = MonetaryValue
        fields = ['source_file', 'type_system', 'id', 'generic_item', 'description', 'monetary_value', 'unit',
                  'classification', 'group']

    def get_description(self, value):
        """Descrição do item na data-base do preço.

        Um código pode ter descrições diferentes ao longo dos meses (cada
        texto é uma GenericDescription ligada aos arquivos em que aparece).
        Usa a da mesma data-base; sem ela, a mais recente conhecida.
        """
        item = value.generic_item

        if item is None:
            return ''

        descriptions = list(item.descriptions.all())

        if not descriptions:
            return ''

        data_base = value.source_file.data_base if value.source_file else None

        def latest(description):
            dates = [source.data_base for source in description.source_files.all()]
            return max(dates) if dates else None

        for description in descriptions:
            if any(source.data_base == data_base for source in description.source_files.all()):
                return description.description

        dated = [(latest(description), description) for description in descriptions]
        dated.sort(key=lambda pair: (pair[0] is not None, pair[0] or 0), reverse=True)

        return dated[0][1].description


class EquipmentItemSerializer(serializers.ModelSerializer):

    generic_item = serializers.SlugRelatedField(read_only=True, slug_field='code')
    generic_description = serializers.StringRelatedField(read_only=True)
    unit = serializers.SlugRelatedField(read_only=True, slug_field='unit')

    class Meta:
        model = EquipmentItem
        fields = ['id', 'input_group', 'generic_item', 'generic_description', 'unit', 'input_quantity', 'input_use']


class WorkmanItemSerializer(serializers.ModelSerializer):

    generic_item = serializers.SlugRelatedField(read_only=True, slug_field='code')
    generic_description = serializers.StringRelatedField(read_only=True)
    unit = serializers.SlugRelatedField(read_only=True, slug_field='unit')

    class Meta:
        model = WorkmanItem
        fields = ['id', 'input_group', 'generic_item', 'generic_description', 'unit', 'input_quantity']


class MaterialItemSerializer(serializers.ModelSerializer):

    generic_item = serializers.SlugRelatedField(read_only=True, slug_field='code')
    generic_description = serializers.StringRelatedField(read_only=True)
    unit = serializers.SlugRelatedField(read_only=True, slug_field='unit')

    class Meta:
        model = MaterialItem
        fields = ['id', 'input_group', 'generic_item', 'generic_description', 'unit', 'input_quantity']


class AuxiliaryActivityItemSerializer(serializers.ModelSerializer):

    generic_item = serializers.SlugRelatedField(read_only=True, slug_field='code')
    generic_description = serializers.StringRelatedField(read_only=True)
    unit = serializers.SlugRelatedField(read_only=True, slug_field='unit')

    class Meta:
        model = AuxiliaryActivityItem
        fields = ['id', 'input_group', 'generic_item', 'generic_description', 'unit', 'input_quantity']


class TransportItemSerializer(serializers.ModelSerializer):

    generic_item = serializers.SlugRelatedField(read_only=True, slug_field='code')
    generic_description = serializers.StringRelatedField(read_only=True)
    unit = serializers.SlugRelatedField(read_only=True, slug_field='unit')
    proprietary_item = serializers.StringRelatedField(read_only=True)

    class Meta:
        model = TransportItem
        fields = ['id', 'input_group', 'generic_item', 'generic_description', 'unit', 'input_quantity', 'proprietary_item']


class CompositionSerializer(serializers.ModelSerializer):

    generic_item = serializers.SlugRelatedField(read_only=True, slug_field='code')
    generic_description = serializers.StringRelatedField(read_only=True)
    unit = serializers.SlugRelatedField(read_only=True, slug_field='unit')
    equipments = EquipmentItemSerializer(many=True, read_only=True)
    workmen = WorkmanItemSerializer(many=True, read_only=True)
    materials = MaterialItemSerializer(many=True, read_only=True)
    activities = AuxiliaryActivityItemSerializer(many=True, read_only=True)
    transports = TransportItemSerializer(many=True, read_only=True)

    class Meta:
        model = Composition
        fields = [ 'id', 'composition_group', 'generic_item', 'generic_description', 'unit', 'fic', 'production', 'equipments', 'workmen', 'materials', 'activities', 'transports']