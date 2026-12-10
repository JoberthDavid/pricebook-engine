"""
Validação das composições: pedido na fila, cálculo pelo composition-engine
(via manifold-api), comparação com o preço do SI, admin e leitura pela API.
"""

from __future__ import annotations

import json
import threading
from datetime import date, timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import pytest
from types import SimpleNamespace
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from sicro.models import Composition, GenericItem, MonetaryValue, SourceFile, Unit
from validations import jobs
from validations.manifold import CalculationContext, CalculationError, ManifoldClient, ManifoldUnavailable
from validations.models import CompositionValidation, ValidationRequest

URL = "/validacoes-composicoes/"
JULY = date(2023, 7, 1)
CODES = ("0307731", "0307732", "0307733")


def source_file(type_file, uf="DF", type_system="ON", data_base=JULY):
    return SourceFile.objects.create(
        methodology="SC", uf=uf, type_system=type_system, type_file=type_file, data_base=data_base,
    )  # fmt: skip


@pytest.fixture
def si(db):
    """SI de DF onerado, com o analítico do mês e três composições; a terceira sem preço no SI."""
    an = source_file("AN")
    prices = source_file("SI")
    unit = Unit.objects.create(unit="m³")
    for code, price in zip(CODES, ("10.00", "20.00", None)):
        item = GenericItem.objects.create(code=code)
        composition = Composition.objects.create(
            generic_item=item, unit=unit, production=Decimal("1"), composition_group="03"
        )
        composition.source_files.add(an)
        if price:
            MonetaryValue.objects.create(
                generic_item=item, source_file=prices, monetary_value=Decimal(price), unit=unit,
                classification="PC", group="CO", type_system="ON",
            )  # fmt: skip
    return prices


class FakeClient:
    """composition-engine falso: custo por código, ou exceção."""

    def __init__(self, costs):
        self.costs = costs
        self.calls = []

    def calculate(self, code, context):
        self.calls.append((code, context))
        cost = self.costs[code]
        if isinstance(cost, Exception):
            raise cost
        return Decimal(cost)


def run(si, costs, **kwargs):
    jobs.enqueue(si)
    request = jobs.claim_next()
    client = FakeClient(costs)
    jobs.run_request(request, client=client, **kwargs)
    request.refresh_from_db()
    return request, client


def results():
    return {
        v.composition.generic_item.code: (v.status, v.computed_cost, v.reference_cost, v.difference)
        for v in CompositionValidation.objects.select_related("composition__generic_item")
    }


# ----------------------------------------------------------------------
# Pedido e processamento
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_validates_with_tolerance_and_records_progress(si):
    request, client = run(si, {"0307731": "10.02", "0307732": "20.03", "0307733": "5"})

    assert (request.status, request.total, request.processed) == ("OK", 3, 3)
    assert (request.validated, request.divergent, request.failed) == (1, 1, 1)
    assert results() == {
        "0307731": ("VA", Decimal("10.02000"), Decimal("10.00000"), Decimal("0.02000")),  # no limite: validada
        "0307732": ("DI", Decimal("20.03000"), Decimal("20.00000"), Decimal("0.03000")),
        "0307733": ("ER", Decimal("5.00000"), None, None),  # sem preço no SI
    }
    context = client.calls[0][1]
    assert context == CalculationContext("DF", "ON", "SC", JULY, JULY)
    assert "1 validadas, 1 divergentes, 1 com erro" in request.summary


@pytest.mark.django_db
def test_calculation_error_marks_only_that_composition(si):
    request, _ = run(si, {"0307731": CalculationError("HTTP 404"), "0307732": "20", "0307733": "1"})

    assert request.status == "OK"
    assert results()["0307731"][0] == "ER"
    assert CompositionValidation.objects.get(composition__generic_item__code="0307731").message == "HTTP 404"
    assert results()["0307732"][0] == "VA"


@pytest.mark.django_db
def test_manifold_unavailable_stops_the_request(si):
    request, client = run(si, {"0307731": "10", "0307732": ManifoldUnavailable("sem rede"), "0307733": "1"})

    assert request.status == "FA" and "sem rede" in request.summary and "parou em 1/3" in request.summary
    assert list(results()) == ["0307731"]  # o que já tinha sido calculado fica gravado
    assert len(client.calls) == 2


@pytest.mark.django_db
def test_many_consecutive_failures_stop_the_request(si, monkeypatch):
    monkeypatch.setattr(jobs, "MAX_CONSECUTIVE_FAILURES", 2)
    request, _ = run(si, {code: CalculationError("fora do ar") for code in CODES})

    assert request.status == "FA" and "2 cálculos seguidos falharam" in request.summary
    assert request.processed == 2


@pytest.mark.django_db
def test_stop_returns_to_the_queue_and_resumes_where_it_stopped(si):
    calls = []
    request, client = run(si, {c: "10" for c in CODES}, should_stop=lambda: calls.append(1) or len(calls) > 1)

    assert (request.status, request.processed) == ("NF", 1)
    assert list(results()) == ["0307731"]

    resumed = jobs.claim_next()
    second = FakeClient({c: "10" for c in CODES})
    jobs.run_request(resumed, client=second)
    resumed.refresh_from_db()
    assert resumed.pk == request.pk and resumed.status == "OK" and resumed.processed == 3
    assert [code for code, _ in second.calls] == ["0307732", "0307733"]


@pytest.mark.django_db
def test_validating_again_replaces_the_result_of_the_same_si(si):
    run(si, {"0307731": "11", "0307732": "20", "0307733": "1"})
    run(si, {"0307731": "10", "0307732": "20", "0307733": "1"})

    assert results()["0307731"][0] == "VA"
    assert CompositionValidation.objects.count() == 3


@pytest.mark.django_db
def test_each_uf_has_its_own_validation(si):
    goias = source_file("SI", uf="GO")
    run(si, {c: "10" for c in CODES})
    run(goias, {c: "10" for c in CODES})

    assert CompositionValidation.objects.filter(source_file=si).count() == 3
    assert CompositionValidation.objects.filter(source_file=goias, status="ER").count() == 3  # sem preços em GO


@pytest.mark.django_db
def test_enqueue_rules(si, django_capture_on_commit_callbacks):
    with mock.patch("workers.notify") as notify, django_capture_on_commit_callbacks(execute=True):
        first = jobs.enqueue(si)
    notify.assert_called_once_with()
    assert first.tolerance == Decimal("0.02")
    assert jobs.enqueue(si) is None  # já na fila
    with pytest.raises(jobs.NotASynthetic):
        jobs.enqueue(SourceFile.objects.get(type_file="AN"))


@pytest.mark.django_db
def test_without_analytic_the_request_fails(db):
    alone = source_file("SI", data_base=date(2023, 8, 1))
    request, _ = run(alone, {})
    assert request.status == "FA" and "ingira o analítico" in request.summary


@pytest.mark.django_db
def test_without_manifold_configuration_the_request_fails(si, settings):
    settings.MANIFOLD_API_BASE_URL = ""
    jobs.enqueue(si)
    request = jobs.claim_next()
    jobs.run_request(request)
    request.refresh_from_db()
    assert request.status == "FA" and "MANIFOLD_API_BASE_URL" in request.summary


@pytest.mark.django_db
def test_stale_request_is_marked_as_failure(si):
    jobs.enqueue(si)
    jobs.claim_next()
    assert jobs.claim_next(now=timezone.now() + jobs.STALE_AFTER + timedelta(minutes=1)) is None
    assert ValidationRequest.objects.get().status == "FA"


@pytest.mark.django_db
def test_drain_is_registered_in_workers_and_processes_the_queue(si):
    import workers

    assert workers.registered()["validations"] is jobs.drain
    jobs.enqueue(si)
    with mock.patch.object(ManifoldClient, "from_settings", return_value=FakeClient({c: "10" for c in CODES})):
        assert jobs.drain() == 1
    assert ValidationRequest.objects.get().status == "OK"


# ----------------------------------------------------------------------
# Cliente do manifold-api (servidor HTTP local)
# ----------------------------------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    reply = (200, {"composition_id": "0307731", "reference_base_date": "2023-07-01", "unit_cost": "15.12345"})
    received: list = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).received.append((self.path, self.headers["Authorization"], body))
        code, payload = type(self).reply
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def manifold():
    _Handler.received = []
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server, ManifoldClient(f"http://127.0.0.1:{server.server_port}", "token-teste", "/api/integrations/composition-engine/calcular-composicao/", 5)
    server.shutdown()


CONTEXT = CalculationContext("DF", "ON", "SC", JULY, JULY)


def test_client_sends_the_contract_and_reads_the_cost(manifold):
    _, client = manifold
    assert client.calculate("0307731", CONTEXT) == Decimal("15.12345")
    path, authorization, body = _Handler.received[0]
    assert path == "/api/integrations/composition-engine/calcular-composicao/"
    assert authorization == "Bearer token-teste"
    assert body == {
        "composition_code": "0307731", "source_file_uf": "DF", "type_system": "ON", "methodology": "SC",
        "monetary_base_date": "2023-07-01", "reference_base_date": "2023-07-01",
    }  # fmt: skip


@pytest.mark.parametrize(
    "reply, error, text",
    [
        ((502, {"detail": "A integração retornou HTTP 404."}), CalculationError, "HTTP 404"),
        ((200, {"composition_id": "x"}), CalculationError, "sem custo unitário"),
        ((401, {"detail": "Credenciais inválidas."}), ManifoldUnavailable, "recusou a credencial"),
        ((404, {"detail": "Endpoint não encontrado."}), ManifoldUnavailable, "rota de cálculo não cadastrada"),
        ((500, {"detail": "erro"}), ManifoldUnavailable, "HTTP 500"),
    ],
)
def test_client_errors(manifold, reply, error, text):
    _, client = manifold
    _Handler.reply = reply
    try:
        with pytest.raises(error, match=text):
            client.calculate("0307731", CONTEXT)
    finally:
        _Handler.reply = (200, {"unit_cost": "1"})


def test_client_without_network_or_configuration():
    with pytest.raises(ManifoldUnavailable, match="MANIFOLD_API_BASE_URL"):
        ManifoldClient("", "", "/x/", 1)
    with pytest.raises(ManifoldUnavailable, match="não foi possível falar"):
        ManifoldClient("http://127.0.0.1:9", "t", "/x/", 1).calculate("0307731", CONTEXT)


# ----------------------------------------------------------------------
# Admin e leitura pela API
# ----------------------------------------------------------------------


@pytest.fixture
def admin(admin_client, settings):
    from ingestion.tests.test_upload import TEST_STORAGES

    settings.STORAGES = TEST_STORAGES
    return admin_client


@pytest.mark.django_db
def test_admin_action_enqueues_only_synthetics(admin, si):
    an = SourceFile.objects.get(type_file="AN")
    response = admin.post(
        reverse("admin:sicro_sourcefile_changelist"),
        {"action": "validate_compositions", "_selected_action": [si.pk, an.pk]},
        follow=True,
    )

    assert [r.source_file for r in ValidationRequest.objects.all()] == [si]
    text = response.content.decode()
    assert "1 pedido(s) de validação na fila." in text and "1 arquivo(s) ignorado(s)" in text


@pytest.mark.django_db
def test_admin_pages_and_filter(admin, si):
    run(si, {"0307731": "10", "0307732": "25", "0307733": "1"})
    request = ValidationRequest.objects.get()

    def codes(value):
        response = admin.get(reverse("admin:sicro_composition_changelist"), {"validacao": value})
        assert response.status_code == 200
        return sorted(c.generic_item.code for c in response.context["cl"].result_list)

    assert codes("DI") == ["0307732"]
    assert codes("VA") == ["0307731"]
    assert codes("nenhuma") == []
    requests_page = admin.get(reverse("admin:validations_validationrequest_changelist"))
    assert requests_page.status_code == 200 and "3/3 (100%)" in requests_page.content.decode()
    by_request = admin.get(reverse("admin:validations_compositionvalidation_changelist"), {"request__id__exact": request.pk})
    assert len(by_request.context["cl"].result_list) == 3
    composition = Composition.objects.get(generic_item__code="0307732")
    page = admin.get(reverse("admin:sicro_composition_change", args=[composition.pk]))
    assert "Validações pelo composition-engine" in page.content.decode()


@pytest.mark.django_db
def test_admin_cancel_only_queued(admin, si):
    queued = jobs.enqueue(si)
    admin.post(
        reverse("admin:validations_validationrequest_changelist"),
        {"action": "cancel_queued", "_selected_action": [queued.pk]},
    )
    queued.refresh_from_db()
    assert queued.status == "CA"


@pytest.mark.django_db
def test_api_is_read_only_and_filterable(si):
    run(si, {"0307731": "10", "0307732": "25", "0307733": "1"})
    client = APIClient()

    divergent = client.get(URL, {"status": "DI", "uf": "DF", "type_system": "ON", "data_base": "2023-07-01"}).json()
    (row,) = divergent["results"]
    assert (row["code"], row["source_file"], row["difference"]) == ("0307732", si.pk, "5.00000")
    assert client.post(URL, {}, format="json").status_code == 405


# ----------------------------------------------------------------------
# Validar data-base, validar composições escolhidas e a fila no painel
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_request_for_some_compositions_validates_only_them(si):
    jobs.enqueue(si, ["0307732"])
    request = jobs.claim_next()
    client = FakeClient({"0307732": "20"})
    jobs.run_request(request, client=client)
    request.refresh_from_db()

    assert (request.status, request.total, request.codes) == ("OK", 1, ["0307732"])
    assert [code for code, _ in client.calls] == ["0307732"]


@pytest.mark.django_db
def test_enqueue_with_codes_respects_active_requests(si):
    assert jobs.enqueue(si, ["0307731", "0307732"]) is not None
    assert jobs.enqueue(si, ["0307731"]) is None  # já coberta pelo pedido ativo
    assert jobs.enqueue(si, ["0307733"]) is not None  # outra composição
    assert jobs.enqueue(si) is not None  # o mês inteiro ainda não estava pedido
    assert jobs.enqueue(si, ["0307733"]) is None  # o pedido do mês inteiro cobre


@pytest.mark.django_db
def test_enqueue_data_base_creates_one_request_per_si(si):
    goias = source_file("SI", uf="GO")
    relieved = source_file("SI", type_system="DS")
    source_file("SI", data_base=date(2023, 8, 1))  # outro mês

    created, active = jobs.enqueue_data_base("SC", JULY)
    assert (sorted(r.source_file_id for r in created), active) == (sorted([si.pk, goias.pk, relieved.pk]), 0)
    assert jobs.enqueue_data_base("SC", JULY) == ([], 3)

    ValidationRequest.objects.all().delete()
    created, _ = jobs.enqueue_data_base("SC", JULY, uf="DF", type_system="ON")
    assert [r.source_file for r in created] == [si]


@pytest.mark.django_db
def test_enqueue_compositions_uses_each_month_and_si(si):
    goias = source_file("SI", uf="GO")
    selected = Composition.objects.filter(generic_item__code__in=["0307731", "0307732"])

    created, skipped = jobs.enqueue_compositions(selected)

    assert skipped == 0
    assert sorted((r.source_file.uf, tuple(r.codes)) for r in created) == [
        ("DF", ("0307731", "0307732")),
        ("GO", ("0307731", "0307732")),
    ]
    assert goias.validation_requests.count() == 1


@pytest.mark.django_db
def test_validate_data_base_page(admin, si):
    url = reverse("admin:validations_validationrequest_validate_data_base")

    assert admin.get(url).status_code == 200
    missing = admin.post(url, {"methodology": "SC", "data_base": "08/2023"})
    assert missing.status_code == 200 and "Não há sintético de composições (SI) de 08/2023" in missing.content.decode()
    invalid = admin.post(url, {"methodology": "SC", "data_base": "julho"})
    assert "formato MM/AAAA" in invalid.content.decode()

    done = admin.post(url, {"methodology": "SC", "data_base": "07/2023"}, follow=True)
    assert "Data-base 07/2023: 1 pedido(s) de validação na fila." in done.content.decode()
    assert [r.source_file for r in ValidationRequest.objects.all()] == [si]


@pytest.mark.django_db
def test_validate_buttons_and_composition_action(admin, si):
    tool = reverse("admin:validations_validationrequest_validate_data_base")
    for list_url in ("admin:sicro_sourcefile_changelist", "admin:sicro_composition_changelist",
                     "admin:validations_validationrequest_changelist"):  # fmt: skip
        assert tool in admin.get(reverse(list_url)).content.decode(), list_url

    composition = Composition.objects.get(generic_item__code="0307731")
    response = admin.post(
        reverse("admin:sicro_composition_changelist"),
        {"action": "validate_selected_compositions", "_selected_action": [composition.pk]},
        follow=True,
    )

    assert "1 pedido(s) de validação na fila, um por mês, UF e sistema." in response.content.decode()
    assert ValidationRequest.objects.get().codes == ["0307731"]
    page = admin.get(reverse("admin:validations_validationrequest_changelist")).content.decode()
    assert "0307731" in page  # coluna Escopo


@pytest.mark.django_db
def test_queue_status_for_the_dashboard(si):
    from validations import queue_status

    jobs.enqueue(si)
    jobs.enqueue(source_file("SI", uf="GO"))
    running = jobs.claim_next()
    running.total, running.processed = 4, 1
    running.save()

    status = queue_status.describe()

    assert (status.queued, len(status.running)) == (1, 1)
    assert status.running[0].detail == "todas as composições do mês: 1/4 (25%)"
    assert status.next_up[0].state == "Na fila"
    assert status.url == reverse("admin:validations_validationrequest_changelist")


# ----------------------------------------------------------------------
# Medição: tempo por composição e previsão de término
# ----------------------------------------------------------------------


@pytest.mark.django_db
def test_time_is_measured_per_composition_and_in_the_request(si, monkeypatch):
    ticks = iter([0.0, 2.0, 10.0, 13.0, 20.0, 21.0])  # 2 s, 3 s e 1 s por composição
    monkeypatch.setattr(jobs, "time", SimpleNamespace(monotonic=lambda: next(ticks)))

    request, _ = run(si, {"0307731": "10", "0307732": "20", "0307733": "5"})

    durations = sorted(CompositionValidation.objects.values_list("duration", flat=True))
    assert durations == [1.0, 2.0, 3.0]
    assert request.elapsed_seconds == 6.0
    assert "2,0 s por composição" in request.summary


def test_timing_texts():
    from datetime import datetime, timedelta

    from django.utils import timezone

    from validations import timing

    now = timezone.make_aware(datetime(2026, 12, 10, 16, 0, 0))
    request = ValidationRequest(
        status=ValidationRequest.EM_ANDAMENTO, total=6022, processed=1230, elapsed_seconds=1230 * 2.1,
        started_at=now - timedelta(minutes=43),
    )  # fmt: skip
    text = timing.progress(request, now=now)
    assert text.startswith("1.230/6.022 (20%) · 2,1 s por composição · faltam 2 h 47 min")
    assert "término por volta de 18:47" in text
    assert timing.duration(42) == "42 s"
    assert timing.duration(192) == "3 min 12 s"
    assert timing.duration(4020) == "1 h 07 min"
    assert timing.average(ValidationRequest(processed=0)) is None
    done = ValidationRequest(status=ValidationRequest.CONCLUIDO, total=90, processed=90, elapsed_seconds=180)
    assert timing.progress(done) == "90/90 (100%) · 2,0 s por composição"
    assert timing.moment(now).endswith("16:00:00")
