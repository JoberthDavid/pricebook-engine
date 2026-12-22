"""UC18: origens asfálticas por shapefile (.zip) no admin."""

import io
import zipfile

import pytest
import shapefile
from django.urls import reverse

from anp.models import AsphaltOrigin, AsphaltProduct
from anp.shapefile_import import ShapefileError, import_origins, proper_case, read_zip, suggest_kind, suggest_mapping

SIRGAS = (
    'GEOGCS["SIRGAS 2000", DATUM["Sistema de Referencia Geocentrico para las AmericaS 2000", '
    'SPHEROID["GRS 1980", 6378137.0, 298.257222101]], PRIMEM["Greenwich", 0.0], UNIT["degree", 0.0174532925199433]]'
)
UTM = 'PROJCS["SIRGAS 2000 / UTM zone 23S", GEOGCS["SIRGAS 2000"]]'

REFINARIAS = [
    # SIGLA, NOME, MUNICIPIO, UF, EMPRESA, (lon, lat)
    ('REPAR', 'REFINARIA PRESIDENTE GETÚLIO VARGAS', 'ARAUCÁRIA', 'PR', 'PETROBRAS', (-49.3687, -25.5651)),
    ('REGAP', 'REFINARIA GABRIEL PASSOS', 'BETIM', 'MG', 'PETROBRAS', (-44.0957, -19.9771)),
    ('3R POTIGUAR', 'REFINARIA POTIGUAR CLARA CAMARÃO', 'GUAMARÉ', 'RN', '3R POTIGUAR S.A.', (-36.3842, -5.1365)),
]


def make_zip(rows=REFINARIAS, *, prj=SIRGAS, encoding='latin-1', cpg='ISO-8859-1', cpg_ext='cst',
             shape='point', skip=(), extra=None, stem='refinariasPoint'):
    shp, shx, dbf = io.BytesIO(), io.BytesIO(), io.BytesIO()
    writer = shapefile.Writer(shp=shp, shx=shx, dbf=dbf, encoding=encoding,
                              shapeType=shapefile.POINT if shape == 'point' else shapefile.POLYGON)
    for name in ('SIGLA', 'NOME', 'MUNICIPIO', 'UF', 'EMPRESA'):
        writer.field(name, 'C', size=254)
    for sigla, nome, municipio, uf, empresa, (lon, lat) in rows:
        if shape == 'point':
            writer.point(lon, lat)
        else:
            writer.poly([[[lon, lat], [lon + 0.1, lat], [lon, lat + 0.1], [lon, lat]]])
        writer.record(sigla, nome, municipio, uf, empresa)
    writer.close()
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        parts = {'shp': shp.getvalue(), 'shx': shx.getvalue(), 'dbf': dbf.getvalue()}
        if prj is not None:
            parts['prj'] = prj.encode()
        if cpg is not None:
            parts[cpg_ext] = cpg.encode()
        for ext, content in parts.items():
            if ext not in skip:
                archive.writestr(f'{stem}.{ext}', content)
        for name, content in (extra or {}).items():
            archive.writestr(name, content)
    return out.getvalue()


MAPPING = {'name': 'NOME', 'municipality': 'MUNICIPIO', 'uf': 'UF', 'code': 'SIGLA', 'company': 'EMPRESA'}


def test_le_o_zip_e_sugere_colunas_e_tipo():
    data = read_zip(make_zip(), filename='Refinarias.zip')
    assert data.fields == ['SIGLA', 'NOME', 'MUNICIPIO', 'UF', 'EMPRESA']
    assert data.encoding == 'iso8859-1'
    assert data.crs == 'SIRGAS 2000'
    assert data.warnings == []
    assert data.rows[0]['attrs']['NOME'] == 'REFINARIA PRESIDENTE GETÚLIO VARGAS'
    assert (data.rows[0]['lat'], data.rows[0]['lon']) == (-25.5651, -49.3687)
    assert suggest_mapping(data.fields) == MAPPING
    assert suggest_kind('Refinarias.zip') == AsphaltOrigin.REFINARIA
    assert suggest_kind('bases_distribuicao.zip') == AsphaltOrigin.DISTRIBUIDORA


def test_utf8_pelo_cpg_e_avisos_sem_prj_nem_codificacao():
    data = read_zip(make_zip(encoding='utf-8', cpg='UTF-8', cpg_ext='cpg'))
    assert data.rows[2]['attrs']['NOME'] == 'REFINARIA POTIGUAR CLARA CAMARÃO'
    bare = read_zip(make_zip(prj=None, cpg=None))
    assert len(bare.warnings) == 2


@pytest.mark.parametrize(
    ('kwargs', 'message'),
    [
        ({'prj': UTM}, 'projetadas'),
        ({'skip': ('dbf',)}, '.dbf'),
        ({'shape': 'polygon'}, 'camada de pontos'),
        ({'extra': {'../fora.txt': 'x'}}, 'Caminho não aceito'),
        ({'extra': {'outra.shp': b'x'}}, 'mais de um .shp'),
    ],
)
def test_arquivos_recusados(kwargs, message):
    with pytest.raises(ShapefileError, match=message):
        read_zip(make_zip(**kwargs))


def test_nao_zip():
    with pytest.raises(ShapefileError, match='não é um .zip'):
        read_zip(b'nada')


def test_nome_proprio():
    assert proper_case('REFINARIA DE MANAUS') == 'Refinaria de Manaus'
    assert proper_case('SÃO MATEUS DO SUL') == 'São Mateus do Sul'
    assert proper_case('3R POTIGUAR') == '3R Potiguar'
    assert proper_case('Já Misto') == 'Já Misto'


@pytest.mark.django_db
def test_importa_reimporta_sem_duplicar_e_reaproveita_a_digitada():
    product = AsphaltProduct.objects.create(name='Cimento asfáltico CAP 50/70')
    manual = AsphaltOrigin.objects.create(name='Refinaria Gabriel Passos', municipality='Betim', uf='MG')
    manual.products.add(product)

    data = read_zip(make_zip())
    summary = import_origins(data, MAPPING, kind=AsphaltOrigin.REFINARIA)
    assert len(summary.created) == 2 and len(summary.updated) == 1 and summary.skipped == []

    repar = AsphaltOrigin.objects.get(code='REPAR')
    assert (repar.name, repar.municipality, repar.uf) == ('Refinaria Presidente Getúlio Vargas', 'Araucária', 'PR')
    assert (str(repar.latitude), str(repar.longitude)) == ('-25.565100', '-49.368700')
    assert (repar.kind, repar.source, repar.company) == ('refinaria', 'shapefile', 'PETROBRAS')

    manual.refresh_from_db()
    assert (manual.code, manual.source, str(manual.latitude)) == ('REGAP', 'shapefile', '-19.977100')
    assert list(manual.products.values_list('pk', flat=True)) == [product.pk]

    # Reimportação com a refinaria mudando de nome: atualiza pelo código.
    renamed = [('REPAR', 'REFINARIA REPAR', 'ARAUCÁRIA', 'PR', 'PETROBRAS', (-49.37, -25.56)), *REFINARIAS[1:]]
    again = import_origins(read_zip(make_zip(renamed)), MAPPING, kind=AsphaltOrigin.REFINARIA)
    assert len(again.created) == 0 and len(again.updated) == 3
    assert AsphaltOrigin.objects.count() == 3
    assert AsphaltOrigin.objects.get(code='REPAR').name == 'Refinaria Repar'


@pytest.mark.django_db
def test_linhas_ignoradas_e_desativacao_das_ausentes():
    import_origins(read_zip(make_zip()), MAPPING, kind=AsphaltOrigin.REFINARIA)
    rows = [
        REFINARIAS[0],
        ('XX', 'SEM UF', 'LUGAR', 'ZZ', '', (-40.0, -10.0)),
        ('FORA', 'FORA DO BRASIL', 'LISBOA', 'SP', '', (-9.1, 38.7)),
        ('REPAR', 'REPETIDA', 'ARAUCÁRIA', 'PR', '', (-49.0, -25.0)),
    ]
    summary = import_origins(read_zip(make_zip(rows)), MAPPING, kind=AsphaltOrigin.REFINARIA, deactivate_missing=True)
    assert len(summary.updated) == 1
    assert [reason.split(':')[0] for reason in summary.skipped] == [
        'linha 2 (XX)', 'linha 3 (FORA)', 'linha 4 (REPAR)'
    ]
    assert len(summary.deactivated) == 2
    assert set(AsphaltOrigin.objects.filter(active=False).values_list('code', flat=True)) == {'REGAP', '3R POTIGUAR'}


@pytest.mark.django_db
def test_sem_coluna_obrigatoria():
    with pytest.raises(ShapefileError, match='Município'):
        import_origins(read_zip(make_zip()), {**MAPPING, 'municipality': ''}, kind=AsphaltOrigin.REFINARIA)


@pytest.fixture
def admin_page(admin_client, settings):
    """Admin sem o manifesto de estáticos (mesmo jeito dos outros testes de tela)."""
    from ingestion.tests.test_upload import TEST_STORAGES

    settings.STORAGES = TEST_STORAGES
    return admin_client


@pytest.mark.django_db
def test_admin_envia_mostra_previa_e_importa(admin_page):
    admin_client = admin_page
    changelist = admin_client.get(reverse('admin:anp_asphaltorigin_changelist')).content.decode()
    assert 'Importar shapefile' in changelist
    url = reverse('admin:anp_asphaltorigin_import_shapefile')

    upload = io.BytesIO(make_zip())
    upload.name = 'Refinarias.zip'
    page = admin_client.post(url, {'step': 'upload', 'file': upload}).content.decode()
    assert '3 ponto(s)' in page and 'REFINARIA GABRIEL PASSOS' in page
    assert 'value="refinaria" selected' in page

    response = admin_client.post(url, {
        'step': 'import', 'kind': 'refinaria', 'title_case': 'on',
        'col_name': 'NOME', 'col_municipality': 'MUNICIPIO', 'col_uf': 'UF', 'col_code': 'SIGLA', 'col_company': 'EMPRESA',
    })
    assert response.status_code == 302
    assert AsphaltOrigin.objects.filter(source='shapefile').count() == 3
    assert 'anp_shapefile_import' not in admin_client.session

    api = admin_client.get('/origens-asfalticas/', {'kind': 'refinaria'})
    row = next(item for item in api.json() if item['code'] == 'REGAP')
    assert (row['latitude'], row['longitude'], row['kind']) == ('-19.977100', '-44.095700', 'refinaria')


@pytest.mark.django_db
def test_admin_erro_no_zip(admin_page):
    admin_client = admin_page
    upload = io.BytesIO(make_zip(prj=UTM))
    upload.name = 'utm.zip'
    page = admin_client.post(reverse('admin:anp_asphaltorigin_import_shapefile'), {'step': 'upload', 'file': upload})
    assert 'projetadas' in page.content.decode()
    assert AsphaltOrigin.objects.count() == 0
