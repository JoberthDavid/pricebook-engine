"""Carga das origens asfálticas (refinarias e distribuidoras) por shapefile (UC18).

O admin recebe um .zip com o shapefile de pontos (.shp, .shx, .dbf e, de
preferência, .prj e .cpg/.cst), mostra as colunas para a pessoa dizer qual
é nome, município, UF, código e empresa, e grava numa transação.

- Leitura com pyshp, em memória, sem extrair o zip para o disco.
- Coordenadas: só sistemas geográficos (graus), como o SIRGAS 2000 dos
  arquivos da ANP. Projeção (UTM etc.) é recusada com a explicação.
- Uma origem já cadastrada é reconhecida pelo tipo + código (sigla) ou,
  sem código, por nome + município + UF (sem acento e sem caixa). A
  origem digitada no admin ganha código e coordenadas e mantém os
  materiais marcados.
"""

from __future__ import annotations

import codecs
import io
import posixpath
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal

import shapefile
from django.db import transaction

from structures.choices import UF

from .models import AsphaltOrigin

MAX_ZIP_BYTES = 20 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 60 * 1024 * 1024
MAX_ROWS = 3000
DEFAULT_ENCODING = 'latin-1'
UFS = {code for code, _ in UF}
POINT_TYPES = {shapefile.POINT, shapefile.POINTZ, shapefile.POINTM}
MULTIPOINT_TYPES = {shapefile.MULTIPOINT, shapefile.MULTIPOINTZ, shapefile.MULTIPOINTM}
# Brasil com folga (graus): fora disso a coordenada está trocada ou em outro sistema.
LAT_RANGE = (-35.0, 7.0)
LON_RANGE = (-75.0, -27.0)

TARGETS = {
    'name': ('Nome', ['NOME', 'NAME', 'NOME_INST', 'RAZAO_SOCIAL', 'RAZAO', 'INSTALACAO']),
    'municipality': ('Município', ['MUNICIPIO', 'MUNIC', 'CIDADE', 'NM_MUN', 'MUN']),
    'uf': ('UF', ['UF', 'SIGLA_UF', 'ESTADO', 'SG_UF']),
    'code': ('Código (sigla)', ['SIGLA', 'CODIGO', 'COD', 'ID', 'CODIGO_ANP', 'COD_INST']),
    'company': ('Empresa', ['EMPRESA', 'OPERADOR', 'RAZAO_SOCIAL', 'RAZAO']),
}
REQUIRED = ('name', 'municipality', 'uf')
LOWER_WORDS = {'de', 'da', 'do', 'das', 'dos', 'e', 'em', 'na', 'no', 'nas', 'nos'}


class ShapefileError(Exception):
    """Arquivo recusado; a mensagem é mostrada como está."""


@dataclass
class ShapefileData:
    filename: str
    fields: list[str]
    rows: list[dict]  # {"attrs": {coluna: texto}, "lat": float, "lon": float}
    encoding: str
    crs: str
    warnings: list[str] = field(default_factory=list)

    def to_session(self) -> dict:
        return {
            'filename': self.filename,
            'fields': self.fields,
            'rows': self.rows,
            'encoding': self.encoding,
            'crs': self.crs,
            'warnings': self.warnings,
        }

    @classmethod
    def from_session(cls, data: dict) -> ShapefileData:
        return cls(**data)


@dataclass
class ImportSummary:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    deactivated: list[str] = field(default_factory=list)


# ----------------------------------------------------------------------
# Leitura do zip
# ----------------------------------------------------------------------


def read_zip(uploaded, filename: str = '') -> ShapefileData:
    """Lê o shapefile de pontos dentro do zip (arquivo enviado ou bytes)."""
    raw = uploaded if isinstance(uploaded, bytes) else uploaded.read()
    if len(raw) > MAX_ZIP_BYTES:
        raise ShapefileError(f'O zip passa de {MAX_ZIP_BYTES // (1024 * 1024)} MB.')
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ShapefileError('O arquivo não é um .zip válido.') from exc

    members = {}
    total = 0
    for info in archive.infolist():
        if info.is_dir():
            continue
        name = info.filename.replace('\\', '/')
        if name.startswith('/') or '..' in name.split('/'):
            raise ShapefileError(f'Caminho não aceito dentro do zip: {info.filename}')
        if name.startswith('__MACOSX/') or posixpath.basename(name).startswith('._'):
            continue
        total += info.file_size
        if total > MAX_UNCOMPRESSED_BYTES:
            raise ShapefileError('O conteúdo do zip é grande demais para um cadastro de origens.')
        members[name] = info

    shps = [name for name in members if name.lower().endswith('.shp')]
    if not shps:
        raise ShapefileError('O zip não tem arquivo .shp.')
    if len(shps) > 1:
        raise ShapefileError(f'O zip tem mais de um .shp ({", ".join(sorted(shps))}); envie uma camada por vez.')
    stem = shps[0][:-4]

    def part(extension: str) -> bytes | None:
        for name, info in members.items():
            if name.lower() == f'{stem.lower()}.{extension}':
                return archive.read(info)
        return None

    shp, shx, dbf = part('shp'), part('shx'), part('dbf')
    missing = [ext for ext, content in (('.shx', shx), ('.dbf', dbf)) if content is None]
    if missing:
        raise ShapefileError(f'Faltam no zip os arquivos {" e ".join(missing)} de {posixpath.basename(stem)}.')

    warnings = []
    encoding = _encoding(part('cpg') or part('cst'), warnings)
    crs = _crs(part('prj'), warnings)

    try:
        reader = shapefile.Reader(shp=io.BytesIO(shp), shx=io.BytesIO(shx), dbf=io.BytesIO(dbf), encoding=encoding)
    except Exception as exc:  # noqa: BLE001 - pyshp levanta vários tipos
        raise ShapefileError(f'Não foi possível ler o shapefile: {exc}') from exc

    if reader.shapeType not in POINT_TYPES | MULTIPOINT_TYPES:
        raise ShapefileError(
            f'A camada é de {reader.shapeTypeName.lower()}; as origens precisam de uma camada de pontos.'
        )
    if len(reader) > MAX_ROWS:
        raise ShapefileError(f'A camada tem {len(reader)} pontos; o limite é {MAX_ROWS}.')

    fields = [column[0] for column in reader.fields[1:]]
    rows = []
    try:
        for item in reader.iterShapeRecords():
            points = item.shape.points
            lon, lat = (points[0][0], points[0][1]) if points else (None, None)
            attrs = {name: _text(value) for name, value in item.record.as_dict().items()}
            rows.append({'attrs': attrs, 'lat': lat, 'lon': lon, 'points': len(points)})
    except UnicodeDecodeError as exc:
        raise ShapefileError(
            f'Os textos do .dbf não estão em {encoding}. Inclua o .cpg com a codificação certa.'
        ) from exc

    return ShapefileData(
        filename=filename or posixpath.basename(stem),
        fields=fields,
        rows=rows,
        encoding=encoding,
        crs=crs,
        warnings=warnings,
    )


def _encoding(content: bytes | None, warnings: list[str]) -> str:
    if not content:
        warnings.append(f'Sem .cpg/.cst: textos lidos como {DEFAULT_ENCODING}.')
        return DEFAULT_ENCODING
    name = content.decode('ascii', errors='ignore').strip()
    try:
        return codecs.lookup(name).name
    except LookupError:
        warnings.append(f'Codificação "{name}" desconhecida: textos lidos como {DEFAULT_ENCODING}.')
        return DEFAULT_ENCODING


def _crs(content: bytes | None, warnings: list[str]) -> str:
    if not content:
        warnings.append('Sem .prj: as coordenadas foram tomadas como graus (SIRGAS 2000).')
        return 'não informado (graus)'
    wkt = content.decode('latin-1').strip()
    if wkt.upper().startswith('PROJCS'):
        raise ShapefileError(
            'As coordenadas estão projetadas (UTM ou outra projeção). Exporte a camada em coordenadas geográficas '
            '(SIRGAS 2000, EPSG:4674) e envie de novo.'
        )
    match = re.match(r'GEOGCS\s*\[\s*"([^"]+)"', wkt, re.IGNORECASE)
    name = match.group(1) if match else 'geográfico'
    if not re.search(r'SIRGAS|WGS[ _]?(19)?84', wkt, re.IGNORECASE):
        warnings.append(f'Datum {name}: as coordenadas foram usadas sem conversão (diferença de algumas dezenas de metros).')
    return name


def _text(value) -> str:
    if value is None:
        return ''
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


# ----------------------------------------------------------------------
# Sugestões e normalização
# ----------------------------------------------------------------------


def suggest_mapping(fields: list[str]) -> dict[str, str]:
    """Coluna sugerida para cada campo, pelos nomes mais comuns (ou '')."""
    upper = {name.upper(): name for name in fields}
    mapping = {}
    used = set()
    for target, (_, candidates) in TARGETS.items():
        mapping[target] = ''
        for candidate in candidates:
            column = upper.get(candidate)
            if column and column not in used:
                mapping[target] = column
                used.add(column)
                break
    return mapping


def suggest_kind(filename: str) -> str:
    name = _plain(filename)
    if 'REFINAR' in name:
        return AsphaltOrigin.REFINARIA
    if 'DISTRIB' in name or 'BASE' in name:
        return AsphaltOrigin.DISTRIBUIDORA
    return AsphaltOrigin.OUTRA


def proper_case(text: str) -> str:
    """'REFINARIA DE MANAUS' -> 'Refinaria de Manaus'; texto já misto fica como está."""
    if not text or text != text.upper():
        return text
    words = []
    for index, word in enumerate(text.lower().split()):
        if index and word in LOWER_WORDS:
            words.append(word)
        elif any(ch.isdigit() for ch in word):
            words.append(word.upper())
        else:
            words.append('-'.join(piece[:1].upper() + piece[1:] for piece in word.split('-')))
    return ' '.join(words)


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize('NFKD', text or '')
    return ' '.join(''.join(ch for ch in decomposed if not unicodedata.combining(ch)).upper().split())


def _key(name: str, municipality: str, uf: str) -> tuple[str, str, str]:
    return _plain(name), _plain(municipality), uf.upper()


def _coordinate(value: float, low: float, high: float) -> Decimal | None:
    if value is None or not (low <= value <= high):
        return None
    return Decimal(str(round(value, 6)))


# ----------------------------------------------------------------------
# Gravação
# ----------------------------------------------------------------------


def mapped_rows(data: ShapefileData, mapping: dict[str, str], *, title_case: bool = True) -> list[dict]:
    """Linhas com os campos escolhidos (para a prévia e para a gravação)."""
    result = []
    for row in data.rows:
        attrs = row['attrs']
        value = {target: attrs.get(column, '') if column else '' for target, column in mapping.items()}
        value['uf'] = value.get('uf', '').upper()
        if title_case:
            value['name'] = proper_case(value.get('name', ''))
            value['municipality'] = proper_case(value.get('municipality', ''))
        value['lat'] = row['lat']
        value['lon'] = row['lon']
        result.append(value)
    return result


@transaction.atomic
def import_origins(
    data: ShapefileData,
    mapping: dict[str, str],
    *,
    kind: str,
    title_case: bool = True,
    deactivate_missing: bool = False,
) -> ImportSummary:
    missing = [TARGETS[target][0] for target in REQUIRED if not mapping.get(target)]
    if missing:
        raise ShapefileError(f'Escolha a coluna de: {", ".join(missing)}.')

    summary = ImportSummary()
    existing = list(AsphaltOrigin.objects.select_for_update().all())
    by_code = {(origin.kind, origin.code): origin for origin in existing if origin.code}
    by_key = {}
    for origin in existing:
        by_key.setdefault(_key(origin.name, origin.municipality, origin.uf), origin)
    touched: set[int] = set()
    seen_codes: set[str] = set()

    for number, row in enumerate(mapped_rows(data, mapping, title_case=title_case), start=1):
        label = f'linha {number}'
        name, municipality, uf = row['name'][:200], row['municipality'][:120], row['uf']
        code = row.get('code', '')[:60]
        if code:
            label = f'{label} ({code})'
        if not name or not municipality:
            summary.skipped.append(f'{label}: sem nome ou município.')
            continue
        if uf not in UFS:
            summary.skipped.append(f'{label}: UF "{uf}" inválida.')
            continue
        if code and code in seen_codes:
            summary.skipped.append(f'{label}: código repetido no arquivo.')
            continue
        lat = _coordinate(row['lat'], *LAT_RANGE)
        lon = _coordinate(row['lon'], *LON_RANGE)
        if lat is None or lon is None:
            summary.skipped.append(f'{label}: coordenada fora do Brasil ou ausente ({row["lat"]}, {row["lon"]}).')
            continue
        if code:
            seen_codes.add(code)

        origin = by_code.get((kind, code)) if code else None
        if origin is None:
            candidate = by_key.get(_key(name, municipality, uf))
            if candidate is not None and (not candidate.code or candidate.code == code):
                origin = candidate
        if origin is not None and origin.pk in touched:
            summary.skipped.append(f'{label}: mesma origem de outra linha do arquivo.')
            continue

        company = row.get('company', '')[:200]
        if origin is None:
            origin = AsphaltOrigin.objects.create(
                name=name,
                municipality=municipality,
                uf=uf,
                kind=kind,
                code=code,
                company=company,
                latitude=lat,
                longitude=lon,
                source=AsphaltOrigin.SHAPEFILE,
            )
            summary.created.append(str(origin))
        else:
            if origin.source == AsphaltOrigin.SHAPEFILE:
                origin.name, origin.municipality, origin.uf = name, municipality, uf
            origin.kind = kind
            origin.code = code or origin.code
            origin.company = company or origin.company
            origin.latitude, origin.longitude = lat, lon
            origin.source = AsphaltOrigin.SHAPEFILE
            origin.save()
            summary.updated.append(str(origin))
        touched.add(origin.pk)
        if origin.code:
            by_code[(kind, origin.code)] = origin
        by_key[_key(origin.name, origin.municipality, origin.uf)] = origin

    if deactivate_missing:
        stale = AsphaltOrigin.objects.filter(source=AsphaltOrigin.SHAPEFILE, kind=kind, active=True).exclude(
            pk__in=touched
        )
        summary.deactivated = [str(origin) for origin in stale]
        stale.update(active=False)
    return summary
