from django.contrib import admin
from django.contrib.auth.models import Group

from .models import Course, Trainer

# Accounts, events and certificates have their own pages with their own checks,
# so only the public site's content is edited here.


admin.site.unregister(Group)


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ["name", "department", "duration"]


@admin.register(Trainer)
class TrainerAdmin(admin.ModelAdmin):
    list_display = ["name", "subject", "department"]
