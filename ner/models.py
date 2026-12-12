from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

DNIT_182_2018 = "DNIT 182/2018 - PRO"


class PluviometricStation(models.Model):
    """Estação pluviométrica da DNIT 182/2018-PRO, usada no cálculo do NER.

    nere: número de roçadas por ano da estação; nd: índice de dias de
    chuva. O cálculo (no budget-engine) pondera o NERE das estações mais
    próximas do trecho.
    """

    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    municipality = models.CharField(max_length=150)
    state = models.CharField(max_length=2)
    operator = models.CharField(max_length=100, blank=True, default="")
    latitude = models.DecimalField(
        max_digits=9, decimal_places=6, validators=[MinValueValidator(-90), MaxValueValidator(90)]
    )
    longitude = models.DecimalField(
        max_digits=9, decimal_places=6, validators=[MinValueValidator(-180), MaxValueValidator(180)]
    )
    nd = models.DecimalField(max_digits=10, decimal_places=6, null=True, blank=True)
    nere = models.DecimalField(
        max_digits=4, decimal_places=2, validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    norm_reference = models.CharField(max_length=100, default=DNIT_182_2018)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "pluviometric_stations"
        ordering = ["code"]
        verbose_name = "estação pluviométrica"
        verbose_name_plural = "estações pluviométricas"

    def __str__(self):
        return f"{self.code} - {self.name}"
