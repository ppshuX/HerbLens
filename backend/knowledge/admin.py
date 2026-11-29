from django.contrib import admin
from knowledge.models import Document, KnowledgeEntry, KnowledgeSourceLink, Topic


class KnowledgeSourceLinkInline(admin.TabularInline):
    model = KnowledgeSourceLink
    extra = 0


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ("slug", "name", "updated_at")
    search_fields = ("slug", "name")


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = (
        "doc_id",
        "title",
        "doc_type",
        "publication_year",
        "verification_status",
        "license_status",
        "index_status",
    )
    list_filter = ("doc_type", "verification_status", "license_status", "index_status")
    search_fields = ("doc_id", "title", "standard_or_doi")
    filter_horizontal = ("topics",)


@admin.register(KnowledgeEntry)
class KnowledgeEntryAdmin(admin.ModelAdmin):
    list_display = (
        "entry_id",
        "title",
        "entry_type",
        "version",
        "review_status",
        "index_status",
        "updated_at",
    )
    list_filter = ("entry_type", "review_status", "index_status")
    search_fields = ("entry_id", "title", "markdown_path")
    filter_horizontal = ("topics",)
    inlines = [KnowledgeSourceLinkInline]
