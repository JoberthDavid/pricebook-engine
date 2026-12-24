"""Diagnóstico temporário: consultas SQL das rotas usadas pelo composition."""

from django.db import connection
from django.test.utils import CaptureQueriesContext

from sicro.tests.test_api_viewsets import ViewSetIntegrationTests


class DiagQueries(ViewSetIntegrationTests):
    __test__ = True
    def test_zz_dump(self):
        code_comp = self.composition_item.code
        code_mat = self.material_item.code
        routes = [
            ("/composicoes/", {"generic_item__code__in": code_comp, "data_base": "2023-07-01"}),
            ("/valores-monetarios/", {"generic_item__in": f"{self.material_item.id}", "source_file_uf": "GO"}),
            ("/valores-monetarios/", {"search": code_mat}),
            ("/compositions/activities/", {"composition_code__in": code_comp, "data_base": "2023-07-01"}),
            ("/compositions/transports/", {"composition_code__in": code_comp, "data_base": "2023-07-01"}),
        ]
        out = []
        for path, params in routes:
            with CaptureQueriesContext(connection) as ctx:
                response = self.client.get(path, params)
            out.append(f"\n===== {path} {params} -> {response.status_code}, {len(ctx.captured_queries)} consultas")
            for q in ctx.captured_queries:
                out.append("  " + q["sql"][:400])
        raise AssertionError("\n".join(out))
