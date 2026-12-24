from django.contrib import admin

from .models import SourceDocument, SourceReference

admin.site.register(SourceDocument)
admin.site.register(SourceReference)
