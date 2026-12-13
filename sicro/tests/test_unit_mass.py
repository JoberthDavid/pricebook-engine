"""Massa por unidade dos materiais tirada dos analíticos (GET /massas-unitarias/)."""

from datetime import date
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from sicro.models import (
    Composition,
    GenericDescription,
    GenericItem,
    MaterialItem,
    SourceFile,
    TransportItem,
    Unit,
)
from sicro.unit_mass import analytic_groups, lookup, unit_masses
from sicro.usefuls.choices import (
    ANALITICO,
    COMPOSICAO,
    DISTRITO_FEDERAL,
    GOIAS,
    LEITO_NATURAL,
    MATERIAL,
    ONERADO,
    PAVIMENTADO,
    SICRO,
    SINTETICO,
)


class UnitMassTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.m3 = Unit.objects.create(unit="m³")
        self.kg = Unit.objects.create(unit="kg")
        self.tkm = Unit.objects.create(unit="tkm")
        self.analytic = self.source(DISTRITO_FEDERAL, date(2023, 7, 1))
        # Uma composição de transporte por tipo de via.
        self.transports = [
            self.item("5914359", "Transporte em leito natural", COMPOSICAO),
            self.item("5914374", "Transporte em rodovia pavimentada", COMPOSICAO),
        ]
        self.sand, self.sand_description = self.item("M0028", "Areia média", MATERIAL)
        self.cement, self.cement_description = self.item("M0084", "Cimento", MATERIAL)
        self.odd, self.odd_description = self.item("M0786", "Material sem densidade", MATERIAL)
        self.counter = 0

    # ------------------------------------------------------------------

    def source(self, uf, data_base, type_file=ANALITICO):
        return SourceFile.objects.create(
            methodology=SICRO, uf=uf, data_base=data_base, type_system=ONERADO, type_file=type_file, status=True
        )

    def item(self, code, description, group):
        item = GenericItem.objects.create(code=code)
        text = GenericDescription.objects.create(description=description, group=group)
        text.generic_items.add(item)
        return item, text

    def composition(self, source=None):
        self.counter += 1
        item, text = self.item(f"99{self.counter:05d}", f"Composição {self.counter}", COMPOSICAO)
        composition = Composition.objects.create(
            generic_item=item, generic_description=text, unit=self.m3,
            fic=Decimal("0"), production=Decimal("1"), composition_group="11",
        )
        composition.source_files.add(source or self.analytic)
        return composition

    def uses(self, composition, material, description, unit, quantity, masses, source=None):
        """O material consumido e transportado (uma linha por tipo de via)."""
        consumed = MaterialItem.objects.create(
            composition=composition, generic_item=material, generic_description=description,
            unit=unit, input_quantity=Decimal(quantity), input_group=MATERIAL,
        )
        consumed.source_files.add(source or self.analytic)
        for kind, (item, text), mass in zip((LEITO_NATURAL, PAVIMENTADO), self.transports, masses):
            transport = TransportItem.objects.create(
                composition=composition, generic_item=item,
                generic_description=text, unit=self.tkm,
                input_quantity=Decimal(mass), input_group=kind, proprietary_item=material,
            )
            transport.source_files.add(source or self.analytic)

    def sand_in(self, quantity, mass, source=None):
        self.uses(self.composition(source), self.sand, self.sand_description, self.m3, quantity,
                  [mass, mass], source)

    # ------------------------------------------------------------------

    def test_razao_entre_transporte_e_consumo(self):
        self.sand_in("0.40000", "0.60000")
        self.sand_in("0.12345", "0.18518")  # 1,50004: ruído de arredondamento
        self.sand_in("1.00000", "1.50000")
        result = unit_masses(["M0028"], [self.analytic])["M0028"]
        self.assertEqual(result.mass_per_unit, Decimal("1.5"))
        self.assertEqual(result.unit, "m³")
        # Cada composição vota uma vez, apesar das duas linhas de transporte.
        self.assertEqual((result.compositions, result.precise, result.agreeing), (3, 3, 3))
        self.assertTrue(result.consistent)

    def test_razoes_dispersas_nao_sao_consistentes(self):
        for quantity, mass in (("1", "0.010"), ("1", "0.020"), ("1", "0.030"), ("1", "0.040"), ("1", "0.050")):
            self.uses(self.composition(), self.odd, self.odd_description, self.m3, quantity, [mass])
        result = unit_masses(["M0786"], [self.analytic])["M0786"]
        self.assertEqual(result.compositions, 5)
        self.assertFalse(result.consistent)

    def test_quantidades_pequenas_nao_votam(self):
        # Isopor: 0,00001 t para 0,00072 m³ dá 0,0139 só pelo arredondamento.
        self.uses(self.composition(), self.odd, self.odd_description, self.m3, "0.00072", ["0.00001"])
        self.uses(self.composition(), self.odd, self.odd_description, self.m3, "0.00627", ["0.00007"])
        result = unit_masses(["M0786"], [self.analytic])["M0786"]
        self.assertEqual((result.compositions, result.precise), (2, 0))
        self.assertFalse(result.consistent)
        # Estimativa: 0,00008 / 0,00699.
        self.assertEqual(result.mass_per_unit, Decimal("0.011445"))

    def test_voto_impreciso_nao_derruba_a_consistencia(self):
        self.sand_in("1", "1.5")
        self.sand_in("0.00010", "0.00016")  # 1,6 só pelo arredondamento
        result = unit_masses(["M0028"], [self.analytic])["M0028"]
        self.assertEqual((result.compositions, result.precise, result.agreeing), (2, 1, 1))
        self.assertTrue(result.consistent)

    def test_massa_por_unidade_em_outras_unidades(self):
        self.uses(self.composition(), self.cement, self.cement_description, self.kg, "250", ["0.25000"])
        self.assertEqual(unit_masses(["M0084"], [self.analytic])["M0084"].mass_per_unit, Decimal("0.001"))

    def test_material_sem_transporte_nao_vem(self):
        MaterialItem.objects.create(
            composition=self.composition(), generic_item=self.sand, generic_description=self.sand_description,
            unit=self.m3, input_quantity=Decimal("1"), input_group=MATERIAL,
        ).source_files.add(self.analytic)
        self.assertEqual(unit_masses(["M0028"], [self.analytic]), {})

    def test_usa_so_os_analiticos_da_data_base(self):
        older = self.source(DISTRITO_FEDERAL, date(2017, 1, 1))
        self.sand_in("1", "1.5")
        self.sand_in("1", "1.4", source=older)
        self.assertEqual(unit_masses(["M0028"], [older])["M0028"].mass_per_unit, Decimal("1.4"))

    def test_ordem_dos_analiticos(self):
        older = self.source(DISTRITO_FEDERAL, date(2017, 1, 1))
        newer = self.source(GOIAS, date(2024, 1, 1))
        self.source(DISTRITO_FEDERAL, date(2025, 1, 1), type_file=SINTETICO)

        self.assertEqual(analytic_groups(data_base=date(2017, 1, 1)), [
            ([older], False), ([newer], True), ([self.analytic], True),
        ])
        # Sem data-base: do mais recente para o mais antigo.
        self.assertEqual(analytic_groups(data_base=None), [
            ([newer], False), ([self.analytic], False), ([older], False),
        ])

    def test_material_ausente_vem_do_analitico_mais_proximo(self):
        sample = self.source(DISTRITO_FEDERAL, date(2017, 1, 1))
        self.sand_in("1", "1.5")  # só no analítico de 07/2023
        self.uses(self.composition(sample), self.cement, self.cement_description, self.kg, "250", ["0.25000"],
                  source=sample)

        found = lookup(["M0028", "M0084"], data_base=date(2017, 1, 1))
        self.assertEqual((found["M0084"].data_base, found["M0084"].substituted), (date(2017, 1, 1), False))
        self.assertEqual((found["M0028"].data_base, found["M0028"].substituted), (date(2023, 7, 1), True))
        self.assertEqual(found["M0028"].mass_per_unit, Decimal("1.5"))

    # ------------------------------------------------------------------

    def test_endpoint(self):
        self.sand_in("1", "1.5")
        response = self.client.get("/massas-unitarias/", {"code__in": "m0028, M9999", "data_base": "2023-07-01"})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), {
            "mass_unit": "t",
            "results": [{
                "code": "M0028", "unit": "m³", "mass_per_unit": "1.5",
                "compositions": 1, "precise": 1, "agreeing": 1, "consistent": True,
                "data_base": "2023-07-01", "substituted": False,
                "transports": [
                    {"via": "LN", "code": "5914359", "description": "Transporte em leito natural",
                     "unit": "tkm", "compositions": 1},
                    {"via": "PV", "code": "5914374", "description": "Transporte em rodovia pavimentada",
                     "unit": "tkm", "compositions": 1},
                ],
            }],
        })

    def test_composicao_de_transporte_mais_usada_por_via(self):
        self.sand_in("1", "1.5")
        self.sand_in("2", "3")
        # Uma terceira composição leva a areia por outro transporte pavimentado.
        other, other_text = self.item("5914389", "Transporte pavimentado (outro)", COMPOSICAO)
        composition = self.composition()
        consumed = MaterialItem.objects.create(
            composition=composition, generic_item=self.sand, generic_description=self.sand_description,
            unit=self.m3, input_quantity=Decimal("1"), input_group=MATERIAL,
        )
        consumed.source_files.add(self.analytic)
        transport = TransportItem.objects.create(
            composition=composition, generic_item=other, generic_description=other_text,
            unit=self.tkm, input_quantity=Decimal("1.5"), input_group=PAVIMENTADO, proprietary_item=self.sand,
        )
        transport.source_files.add(self.analytic)

        sand = lookup(["M0028"], data_base=date(2023, 7, 1))["M0028"]
        self.assertEqual(
            [(option.via, option.code, option.compositions) for option in sand.transports],
            [("LN", "5914359", 2), ("PV", "5914374", 2)],
        )

    def test_endpoint_valida_os_parametros(self):
        self.assertEqual(self.client.get("/massas-unitarias/").status_code, 400)
        self.assertEqual(
            self.client.get("/massas-unitarias/", {"code__in": "M0028", "data_base": "07/2023"}).status_code, 400
        )

    def test_sem_analitico_carregado(self):
        SourceFile.objects.all().delete()
        body = self.client.get("/massas-unitarias/", {"code__in": "M0028"}).json()
        self.assertEqual(body["results"], [])
