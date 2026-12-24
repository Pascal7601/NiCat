from django.contrib import admin

from .models import CurriculumUnit, CurriculumVersion, Programme, Topic, Unit, University

for model in (University, Programme, CurriculumVersion, Unit, CurriculumUnit, Topic):
    admin.site.register(model)
