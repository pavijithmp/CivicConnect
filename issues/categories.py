from django.db import models


class IssueCategory(models.TextChoices):
    WATER_SUPPLY = "water_supply", "Water Supply"
    ROAD_MAINTENANCE = "road_maintenance", "Road Maintenance"
    ELECTRICITY = "electricity", "Electricity"
    DRAINAGE = "drainage", "Drainage"
    WASTE_MANAGEMENT = "waste_management", "Waste Management"
    PUBLIC_SANITATION = "public_sanitation", "Public Sanitation"
    PUBLIC_INFRASTRUCTURE = "public_infrastructure", "Public Infrastructure"
    OTHER = "other", "Other"
